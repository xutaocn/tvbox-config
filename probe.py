#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""探测上游配置里的死源，保守判定，生成 blocklist.json。

判定（只删"确认死"）：
- 域名 NXDOMAIN / 解析到已知假 IP 段 -> dead
- TCP 端口不通 / 连接被拒          -> dead
- HTTP 404 / 410                   -> dead
- DoH：不能返回 DNS 响应            -> dead
- 超时 / 网络不可达                -> unknown（不动）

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


def http_probe(url, timeout=8):
    try:
        req = urllib.request.Request(fix_url(url), headers={"User-Agent": UA})
        r = OPENER.open(req, timeout=timeout)
        r.read(64)
        return "ok"
    except urllib.error.HTTPError as e:
        return "dead" if e.code in (404, 410) else "ok"
    except urllib.error.URLError as e:
        txt = str(getattr(e, "reason", e))
        if "Name or service not known" in txt or "No address" in txt:
            return "dead"
        if "refused" in txt:
            return "dead"
        return "unknown"
    except Exception:
        return "unknown"


def judge(url):
    if not url or not url.startswith("http"):
        return "unknown"
    p = urlparse(url)
    host = p.hostname or ""
    port = p.port or (443 if p.scheme == "https" else 80)
    if host in ("127.0.0.1", "localhost", "::1"):
        return "unknown"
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
        return "ok" if http_probe(url) != "dead" else "dead"
    return http_probe(url)


def judge_doh(item):
    url = str(item.get("url", ""))
    if not url.startswith("http"):
        return "unknown"
    st, _ = doh_lookup(urlparse(url).hostname or "")
    if st == 3:
        return "dead"
    return "ok" if http_probe(url + "?name=example.com&type=A", 8) == "ok" else "dead"


UPSTREAM = "https://6800.kstore.vip/fish.json"


def main():
    req = urllib.request.Request(UPSTREAM, headers={"User-Agent": UA})
    cfg = json.loads(OPENER.open(req, timeout=45).read().decode("utf-8"))

    direct = [(s.get("key"), str(s.get("api", ""))) for s in cfg["sites"]
              if not str(s.get("api", "")).startswith("csp_")]
    parses = [(p.get("name"), str(p.get("url", "")).split("?")[0]) for p in cfg.get("parses", [])]
    lives = [(l.get("name"), str(l.get("url", ""))) for l in cfg.get("lives", []) if l.get("url")]
    dohs = [(x.get("name"), x) for x in cfg.get("doh", [])]

    with ThreadPoolExecutor(max_workers=12) as ex:
        site_res = list(ex.map(lambda t: (t[0], judge(t[1])), direct))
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

    # 手工加入的 blacklist 条目不能被月度探活覆盖掉：与现有文件取并集
    try:
        _old = json.load(open("blocklist.json", encoding="utf-8"))
    except Exception:
        _old = {}
    _manual_keys = set(_old.get("keys", []))

    new = {
        "updated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "keys": sorted(set(site_dead) | _manual_keys),
        "parse_keys": sorted(set(parse_dead_keys)),
        "live_keys": sorted(set(live_keys)),
        "doh_names": sorted(set(doh_dead)),
        "note": "probe.py 自动生成：只删确认死的（NXDOMAIN / 端口不通 / 假 IP / 404 / DoH 不可达）。超时等不确定的不删。",
    }
    json.dump(new, open("blocklist.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print("blocklist.json 已写入")
    return 0


if __name__ == "__main__":
    sys.exit(main())
