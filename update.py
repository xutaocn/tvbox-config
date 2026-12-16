#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""每日更新 TVBox 配置：只发布 merged.json（摸鱼儿上游净化版）。

净化规则：type=3 且 api 为 csp_<类名> 的站点，若 spider 包内 classes.dex 找不到该类，剔除。
上游失败则保留 merged.json 旧版本并返回非零退出码。
"""
import hashlib
import io
import json
import os
import struct
import sys
import time
import urllib.request
import zipfile

UPSTREAM = {
    # 摸鱼儿：101 个 csp 站点里 37 个 4K 标签，单一完整 spider，替换官方拼盘上游
    "moyuer": "https://6800.kstore.vip/fish.json",
}
UA = "Mozilla/5.0 (Linux; Android 14; armv7l) AppleWebKit/537.36 TVBox"


def log(msg):
    print(time.strftime("%H:%M:%S"), msg, flush=True)


def fetch(url, timeout=90):
    last = None
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except Exception as e:
            last = e
            time.sleep(2 + attempt * 2)
    raise last


def parse_spider(spider):
    parts = str(spider).split(";")
    url = parts[0].strip()
    md5 = None
    for i, p in enumerate(parts):
        if p.strip().lower() == "md5" and i + 1 < len(parts):
            md5 = parts[i + 1].strip().lower()
    return url, md5


def dex_classes(data):
    string_ids_size, string_ids_off = struct.unpack_from("<II", data, 0x38)
    type_ids_size, type_ids_off = struct.unpack_from("<II", data, 0x40)
    class_defs_size, class_defs_off = struct.unpack_from("<II", data, 0x60)

    def uleb(p):
        v = s = 0
        while True:
            b = data[p]
            p += 1
            v |= (b & 0x7F) << s
            if not (b & 0x80):
                break
            s += 7
        return v, p

    def string_at(idx):
        if idx < 0 or idx >= string_ids_size:
            return ""
        off = struct.unpack_from("<I", data, string_ids_off + idx * 4)[0]
        p = off
        _, p = uleb(p)
        end = p
        while end < len(data) and data[end] != 0:
            end += 1
        return data[p:end].decode("utf-8", "ignore")

    names = set()
    prefix = "Lcom/github/catvod/spider/"
    for i in range(class_defs_size):
        cidx = struct.unpack_from("<I", data, class_defs_off + i * 32)[0]
        if cidx >= type_ids_size:
            continue
        tidx = struct.unpack_from("<I", data, type_ids_off + cidx * 4)[0]
        desc = string_at(tidx)
        if desc.startswith(prefix) and desc.endswith(";"):
            names.add(desc[len(prefix):-1])
    return names


def load_spider(spider):
    """下载 spider 包并解析类名，返回 (classes, md5, declared_md5)。失败抛异常。"""
    url, declared = parse_spider(spider)
    data = fetch(url, timeout=120)
    real = hashlib.md5(data).hexdigest()
    if declared and real != declared:
        raise ValueError("spider md5 不匹配 声明=%s 实际=%s" % (declared, real))
    zf = zipfile.ZipFile(io.BytesIO(data))
    cls = set()
    for n in [x for x in zf.namelist() if x.endswith(".dex")]:
        cls |= dex_classes(zf.read(n))
    return cls, real, declared


def load_blocklist():
    try:
        with open("blocklist.json", encoding="utf-8") as f:
            d = json.load(f)
        return (set(d.get("keys", [])), set(d.get("parse_keys", [])),
                set(d.get("live_keys", [])), set(d.get("doh_names", [])))
    except Exception:
        return set(), set(), set(), set()


def clean_lives(cfg, lblock):
    if not lblock:
        return cfg
    cfg = dict(cfg)
    cfg["lives"] = [l for l in cfg.get("lives", [])
                    if (str(l.get("name", "")) + "|" + str(l.get("url", ""))) not in lblock]
    return cfg


def clean_doh(cfg, dblock):
    if not dblock:
        return cfg
    cfg = dict(cfg)
    cfg["doh"] = [x for x in cfg.get("doh", []) if str(x.get("name", "")) not in dblock]
    return cfg


def clean_parses(cfg, pblock):
    if not pblock:
        return cfg
    cfg = dict(cfg)
    kept = []
    for p in cfg.get("parses", []):
        name = str(p.get("name", ""))
        url = str(p.get("url", ""))
        base = url.split("?")[0]
        if (name + "|" + url) in pblock or (name + "|" + base) in pblock:
            continue
        kept.append(p)
    cfg["parses"] = kept
    return cfg


def clean_local_endpoints(cfg):
    """去掉依赖摸鱼儿客户端本地 5266 服务的直播/弹幕；TVBox 自己的 9978 本地代理保留。"""
    out = dict(cfg)
    lives = []
    for l in out.get("lives", []):
        url = str(l.get("url", ""))
        if "127.0.0.1:5266" in url or "localhost:5266" in url:
            continue
        lives.append(l)
    if "lives" in out:
        out["lives"] = lives
    if "127.0.0.1:5266" in str(out.get("danmaku", "")):
        out.pop("danmaku", None)
    return out


def clean_sites(cfg, classes, block=None):
    block = block or set()
    kept, dropped = [], []
    for s in cfg.get("sites", []):
        key = s.get("key", "")
        api = str(s.get("api", ""))
        if key in block:
            dropped.append(key + "(blocklist)")
            continue
        if s.get("type") == 3 and api.startswith("csp_") and api[4:] not in classes:
            dropped.append(key)
            continue
        kept.append(s)
    out = dict(cfg)
    out["sites"] = kept
    return out, dropped


def ext_sig(s):
    """站点的后端标识：ext 归一化字符串。无 ext 可比较时返回 None，不参与判重。"""
    e = s.get("ext")
    if isinstance(e, str):
        e = e.strip()
        return e or None
    if isinstance(e, dict):
        vals = sorted(str(v).strip() for v in e.values() if isinstance(v, str))
        return "|".join(vals) or None
    return None


# 上游第一个站点“片单精选”硬编码 frodo.douban.com（返回 997 反爬），
# 改为同仓库托管的 JS Spider（用 m.douban.com rexxar 接口），保留原 key/名称和首页位置。
DOUBAN_JS = "https://raw.githubusercontent.com/xutaocn/tvbox-config/main/douban.js"
DROP_KEYS = set()
TAIL_KEYS = {"YGP", "FishConfig", "Local", "ALLLive", "bili", "FishPs", "HonHon"}


def fix_douban(sites):
    out, fixed = [], []
    for s in sites:
        if s.get("key") == "Douban":
            s = dict(s)
            s["api"] = DOUBAN_JS
            s.pop("ext", None)
            s.pop("jar", None)
            s["type"] = 3
            s["searchable"] = 1
            s["quickSearch"] = 1
            s["filterable"] = 0
            fixed.append(s["key"])
        out.append(s)
    return out, fixed


def arrange_sites(sites):
    main, tail, dropped = [], [], []
    for s in sites:
        key = s.get("key", "")
        if key in DROP_KEYS:
            dropped.append(key)
        elif key in TAIL_KEYS:
            tail.append(s)
        else:
            main.append(s)
    return main + tail, dropped


def dedup_sites(sites):
    """ext 完全相同的站点视为换皮重复，只保留先出现的一个。"""
    kept, dropped, seen = [], [], {}
    for s in sites:
        sig = ext_sig(s)
        if sig:
            if sig in seen:
                dropped.append("%s(dup:%s)" % (s.get("key", ""), seen[sig]))
                continue
            seen[sig] = s.get("key", "")
        kept.append(s)
    return kept, dropped


def write_json(path, obj):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)


# 小米电视的 IPv6 只有地址没有出口：raw.githubusercontent.com 被系统 DNS 解析到
# 2606:50c0:8003::154 后连接必然 10 秒超时，merged.json / cctv.m3u 都拉不下来。
# 用 TVBox 配置自带的 hosts 机制把该域名钉死到 IPv4，CustomDns.lookup 会直接返回这个 IP。
CDN_HOSTS = [
    "raw.githubusercontent.com=185.199.108.133",
]


def with_cdn_hosts(cfg):
    """合并上游 hosts 与固定 IPv4 映射，去掉重复的 raw.githubusercontent.com 条目"""
    hosts = [str(h) for h in cfg.get("hosts") or []
             if "raw.githubusercontent.com=" not in str(h)]
    out = dict(cfg)
    out["hosts"] = hosts + list(CDN_HOSTS)
    return out


def main():
    status = {"updated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "sources": {}}
    block, pblock, lblock, dblock = load_blocklist()
    status["blocklist_size"] = len(block)
    status["parse_blocklist_size"] = len(pblock)
    status["live_blocklist_size"] = len(lblock)
    status["doh_blocklist_size"] = len(dblock)

    ok = False
    try:
        raw = fetch(UPSTREAM["moyuer"])
        cfg = json.loads(raw.decode("utf-8-sig"))
        cls, smd5, _ = load_spider(cfg.get("spider", ""))
        cleaned, dropped = clean_sites(cfg, cls, block)
        cleaned = clean_parses(cleaned, pblock)
        cleaned = clean_lives(cleaned, lblock)
        cleaned = clean_doh(cleaned, dblock)
        cleaned = clean_local_endpoints(cleaned)
        sites, dup = dedup_sites(cleaned["sites"])
        sites, douban_fixed = fix_douban(sites)
        sites, bad = arrange_sites(sites)
        cleaned["sites"] = sites
        if dup:
            log("dedup: 去掉 %d 个换皮重复站点 %r" % (len(dup), dup))
        if douban_fixed:
            log("fix: 片单精选改用 rexxar JS Spider %r" % (douban_fixed,))
        if bad:
            log("drop: 去掉坏默认页 %r" % (bad,))
        write_json("merged.json", with_cdn_hosts(cleaned))
        status["sources"]["moyuer"] = {
            "url": UPSTREAM["moyuer"],
            "config_md5": hashlib.md5(raw).hexdigest(),
            "spider_md5": smd5,
            "classes": len(cls),
            "sites_total": len(cfg.get("sites", [])),
            "sites_kept": len(cleaned["sites"]),
            "dropped": len(dropped),
            "dedup_dropped": len(dup),
            "curated_dropped": bad,
            "curated_fixed": douban_fixed,
            "first_site": sites[0].get("name", "") if sites else "",
            "lives": len(cleaned.get("lives", [])),
            "parses": len(cleaned.get("parses", [])),
        }
        ok = True
        log("merged ok: %d/%d 保留, 剔缺类 %d, 去重 %d, 类 %d, spider %s" % (
            len(cleaned["sites"]), len(cfg.get("sites", [])), len(dropped), len(dup), len(cls), smd5[:8]))
    except Exception as e:
        log("upstream FAIL: %r（merged.json 保留旧文件）" % (e,))
        status["sources"]["moyuer"] = {"url": UPSTREAM["moyuer"], "error": repr(e)}

    write_json("status.json", status)
    log("done" if ok else "FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
