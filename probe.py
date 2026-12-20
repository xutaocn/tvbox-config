#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""探测上游配置里的死源，保守判定，生成 blocklist.json。

判定（只删"确认死"）：
- 域名 NXDOMAIN / 解析到已知假 IP 段 -> dead
- TCP 端口不通 / 连接被拒          -> dead
- HTTP 404 / 410                   -> dead
- HTTP 5xx 连续 3 次（间隔 1s）     -> dead（源站挂掉/CF 回源失败，单次抖动不算）
- DoH：不能返回 DNS 响应            -> dead
- 超时 / 网络不可达                -> unknown（不动）

keys 的维护语义（只增不减）：
- 本次探测判 dead 的站 -> 写进 keys
- 上次在 keys 里的站一律保留（含本次判活的：那是间歇性 5xx，放回去会让用户随机白屏）
- 本次判活的旧条目只在日志里提示"疑似复活"，要不要放回由人工决定
- blocklist.json 的 manual_keys 是人工钉死的站，同样永久保留

并发 12，单条超时收紧到 5-8 秒，整体控制在 2 分钟内。
"""
import json
import socket
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlparse, quote, urlsplit, urlunsplit

UA = "okhttp/3.15.0 TVBox"
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))
FAKE_IP_PREFIX = ("168.143.", "108.160.", "128.242.", "2a03:2880:", "127.0.0.1", "203.98.7.")
FAIL_5XX_TIMES = 3
FAIL_5XX_DELAY = 1
CACHE_DOH = {}


def doh_lookup(host):
    if host in CACHE_DOH:
        return CACHE_DOH[host]
    try:
        u = "https://dns.alidns.com/resolve?name=%s&type=A" % host
        d = json.loads(OPENER.open(u, timeout=5).read().decode())
        res = (d.get("Status"), [a["data"] for a in d.get("Answer", [])])
    except Exception:
        res = (-1, [])
    CACHE_DOH[host] = res
    return res


def tcp_ok(host, port, timeout=5):
    try:
        s = socket.create_connection((host, port), timeout)
        s.close()
        return True
    except Exception:
        return False


def fix_url(u):
    sp = urlsplit(u)
    host = sp.hostname or ""
    netloc = sp.netloc
    if host and any(ord(c) > 127 for c in host):
        netloc = netloc.replace(host, host.encode("idna").decode())
    return urlunsplit((sp.scheme, netloc, quote(sp.path, safe="/%"), quote(sp.query, safe="=&%?"), ""))


def with_ac_list(api):
    """type1 采集站的真实请求是 api + ac=list（取分类）。探测必须带这个参数，
    否则 base 可能 200 而带参数 503，把死源探成活的。"""
    if "ac=" in api:
        return api
    if api.endswith(("?", "&")):
        return api + "ac=list"
    return api + ("&" if "?" in api else "?") + "ac=list"


def _http_once(url, timeout, need_json=False):
    """单次请求，返回 ok / dead / unknown / '5xx:<code>'。"""
    try:
        req = urllib.request.Request(fix_url(url), headers={"User-Agent": UA})
        r = OPENER.open(req, timeout=timeout)
        body = r.read(4096 if need_json else 64)
        if need_json:
            txt = body.decode("utf-8", "ignore")
            # 200 却不是采集接口的响应（CF 拦截页 / 空壳），不能算活
            if not any(k in txt for k in ('"class"', '"list"', '"code"', '"pageindex"')):
                return "unknown"
        return "ok"
    except urllib.error.HTTPError as e:
        if e.code in (404, 410):
            return "dead"
        if 500 <= e.code < 600:
            return "5xx:%d" % e.code
        return "ok"
    except urllib.error.URLError as e:
        txt = str(getattr(e, "reason", e))
        if "Name or service not known" in txt or "No address" in txt:
            return "dead"
        if "refused" in txt:
            return "dead"
        return "unknown"
    except Exception:
        return "unknown"


def http_probe(url, timeout=8, need_json=False):
    """5xx 多数是源站挂了（CF 的 503 upstream connect error），但可能瞬时抖动，
    所以连续 3 次 5xx 才判死；中间只要出现一次正常响应就算活。"""
    for i in range(FAIL_5XX_TIMES):
        r = _http_once(url, timeout, need_json)
        if not r.startswith("5xx:"):
            return r
        if i + 1 < FAIL_5XX_TIMES:
            time.sleep(FAIL_5XX_DELAY)
    return "dead"


def judge(url, site=False):
    """site=True 时按 type1 采集站的真实请求探测（补 ac=list 并校验返回是接口数据）。"""
    if not url or not url.startswith("http"):
        return "unknown"
    p = urlparse(url)
    host = p.hostname or ""
    port = p.port or (443 if p.scheme == "https" else 80)
    target = with_ac_list(url) if site else url
    if host.replace(".", "").isdigit():
        return "ok" if tcp_ok(host, port) else "dead"
    st, ips = doh_lookup(host)
    if st == 3:
        return "dead"
    if st == 0 and ips:
        if any(ip.startswith(FAKE_IP_PREFIX) for ip in ips):
            return "dead"
        if not any(tcp_ok(ip, port) for ip in ips[:3]):
            return "dead"
        return http_probe(target, need_json=site)
    return http_probe(target, need_json=site)


def judge_doh(item):
    url = str(item.get("url", ""))
    if not url.startswith("http"):
        return "unknown"
    st, _ = doh_lookup(urlparse(url).hostname or "")
    if st == 3:
        return "dead"
    r = http_probe(url + "?name=example.com&type=A", 8)
    return r if r in ("ok", "dead") else "unknown"


UPSTREAM = "https://raw.githubusercontent.com/TVboxorg/TVbox/main/dist/official.json"


def main():
    req = urllib.request.Request(UPSTREAM, headers={"User-Agent": UA})
    cfg = json.loads(OPENER.open(req, timeout=45).read().decode("utf-8"))

    direct = [(s.get("key"), str(s.get("api", ""))) for s in cfg["sites"]
              if not str(s.get("api", "")).startswith("csp_")]
    parses = [(p.get("name"), str(p.get("url", "")).split("?")[0]) for p in cfg.get("parses", [])]
    lives = [(l.get("name"), str(l.get("url", ""))) for l in cfg.get("lives", []) if l.get("url")]
    dohs = [(x.get("name"), x) for x in cfg.get("doh", [])]

    with ThreadPoolExecutor(max_workers=12) as ex:
        site_res = list(ex.map(lambda t: (t[0], judge(t[1], site=True)), direct))
        parse_res = list(ex.map(lambda t: (t[0], judge(t[1])), parses))
        live_res = list(ex.map(lambda t: (t[0], judge(t[1])), lives))
        doh_res = list(ex.map(lambda t: (t[0], judge_doh(t[1])), dohs))

    site_dead = [k for k, v in site_res if v == "dead"]
    parse_dead_keys = []
    for (name, base), (_, v) in zip(parses, parse_res):
        if v == "dead":
            parse_dead_keys.append(name + "|" + base)
    parse_dead = [k.split("|")[0] for k in parse_dead_keys]
    doh_dead = [k for k, v in doh_res if v == "dead"]

    print("直连 %d 死=%d | 解析 %d 死=%d | 直播 %d 死=%d | DoH %d 死=%d" % (
        len(direct), len(site_dead), len(parses), len(parse_dead),
        len(lives), len([1 for _, v in live_res if v == "dead"]), len(dohs), len(doh_dead)))
    for k in site_dead:
        print("  site dead :", k)
    for k in parse_dead:
        print("  parse dead:", k)
    for (name, url), (_, v) in zip(lives, live_res):
        if v == "dead":
            print("  live dead :", (name + "|" + url)[:70])
    for k in doh_dead:
        print("  doh dead  :", k)

    live_keys = []
    for (name, url), (_, v) in zip(lives, live_res):
        if v == "dead":
            live_keys.append(name + "|" + url)

    # keys 只增不减：探测只能确认"死"，而"曾经死、这次通"的站多是间歇性 5xx
    # （CF 轮询多个后端，同一 URL 有时 200 有时 503）。自动放回 merged.json 会让用户
    # 随机白屏，所以一律保留在名单里，只在日志里提示人工复核。
    try:
        _old = json.load(open("blocklist.json", encoding="utf-8"))
    except Exception:
        _old = {}
    _old_keys = set(_old.get("keys", []))
    _manual_keys = set(_old.get("manual_keys", []))
    _res = dict(site_res)
    _suspect = sorted(k for k in _old_keys
                      if _res.get(k) == "ok" and k not in _manual_keys)
    if _suspect:
        print("  疑似复活（仍留名单，需人工复核）:", _suspect)

    new_keys = sorted(_manual_keys | set(site_dead) | _old_keys)

    new = {
        "updated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "keys": new_keys,
        "manual_keys": sorted(_manual_keys),
        "parse_keys": sorted(set(parse_dead_keys)),
        "live_keys": sorted(set(live_keys)),
        "doh_names": sorted(set(doh_dead)),
        "note": "probe.py 自动生成：只删确认死的（NXDOMAIN / 端口不通 / 假 IP / 404·410 / app 真实请求 5xx×3 / DoH 不可达）。超时不删；keys 只增不减，判活只在日志提示人工复核；manual_keys 为人工钉死，永久保留。",
    }
    if "--dry-run" in sys.argv:
        print("dry-run，不写文件。keys 将是 %d 条：%r" % (len(new_keys), new_keys))
        return 0
    json.dump(new, open("blocklist.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("blocklist.json 已写入")
    return 0


if __name__ == "__main__":
    sys.exit(main())
