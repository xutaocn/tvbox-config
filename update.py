#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""每日更新 TVBox 三份配置：official(净化) / merged(official+王二小) / fish(摸鱼儿)。

净化规则：type=3 且 api 为 csp_<类名> 的站点，若 spider 包内 classes.dex 找不到该类，剔除。
任一上游失败则保留该文件旧版本，其余照常更新。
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
    "official": "https://raw.githubusercontent.com/TVboxorg/TVbox/main/dist/official.json",
    "wangerxiao": "https://9280.kstore.vip/newwex.json",
    "fish": "https://6800.kstore.vip/fish.json",
}
UA = "Mozilla/5.0 (Linux; Android 14; armv7l) AppleWebKit/537.36 TVBox"

# 独立直播配置 live.json 的头部组：央视高清（cctv.m3u 与本脚本同目录，随仓库发布）
# playerType: 1 = IJK（LJK）硬解，直播默认走这个内核
CCTV_LIVE = {
    "name": "央视高清",
    "type": 0,
    "url": "https://raw.githubusercontent.com/xutaocn/tvbox-config/main/cctv.m3u",
    "playerType": 1,
    "epg": "http://epg.51zmt.top:8000/e.xml",
}

# 免登录地方台/景观高清（akiralereal/iptv 抓取，只保留 ffprobe 实测 1080p 以上且不卡的）
# 单独 cron 每 6 小时刷新 iptv_extra.m3u；无文件时不注入，避免空组
EXTRA_LIVE = {
    "name": "地方台高清",
    "type": 0,
    "url": "https://raw.githubusercontent.com/xutaocn/tvbox-config/main/iptv_extra.m3u",
    "playerType": 1,
    "epg": "http://epg.51zmt.top:8000/e.xml",
}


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


def write_live_json(cfg):
    """生成独立直播配置 live.json：央视高清置顶 + 上游清理后的直播组。

    点播配置（merged/official/fish）只保留点播内容，不再塞直播组；
    用户在 TVBox 的"直播源"里单独填 live.json 地址即可。
    """
    lives = [dict(CCTV_LIVE)]
    # 地方台高清：只有 iptv_extra.m3u 真实存在（有通过质量检测的频道）才挂上去
    extra_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "iptv_extra.m3u")
    if os.path.exists(extra_path) and os.path.getsize(extra_path) > 200:
        lives.append(dict(EXTRA_LIVE))
    seen = {CCTV_LIVE["name"]}
    for x in cfg.get("lives", []):
        name = str(x.get("name", ""))
        if name in seen:      # 同名组只保留第一个（上游有 Kimentanm 正反两个代理的重复项）
            continue
        seen.add(name)
        lives.append(dict(x))
    write_json("live.json", {"epg": "http://epg.51zmt.top:8000/e.xml", "lives": lives})
    return len(lives)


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


def write_json(path, obj):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)


def main():
    status = {"updated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "sources": {}}
    block, pblock, lblock, dblock = load_blocklist()
    status["blocklist_size"] = len(block)
    status["parse_blocklist_size"] = len(pblock)
    status["live_blocklist_size"] = len(lblock)
    status["doh_blocklist_size"] = len(dblock)

    # ---------- official ----------
    try:
        raw = fetch(UPSTREAM["official"])
        cfg = json.loads(raw.decode("utf-8"))
        cls, smd5, _ = load_spider(cfg.get("spider", ""))
        cleaned, dropped = clean_sites(cfg, cls, block)
        cleaned = clean_parses(cleaned, pblock)
        cleaned = clean_lives(cleaned, lblock)
        cleaned = clean_doh(cleaned, dblock)
        write_json("official.json", cleaned)
        live_count = write_live_json(cleaned)
        log("live.json ok: %d 组（央视高清置顶）" % live_count)
        status["sources"]["official"] = {
            "config_md5": hashlib.md5(raw).hexdigest(),
            "spider_md5": smd5,
            "classes": len(cls),
            "sites_total": len(cfg.get("sites", [])),
            "sites_kept": len(cleaned["sites"]),
            "dropped": len(dropped),
        }
        log("official ok: %d/%d 保留, 剔除 %d, 类 %d" % (
            len(cleaned["sites"]), len(cfg.get("sites", [])), len(dropped), len(cls)))
    except Exception as e:
        log("official FAIL: %r（保留旧文件）" % (e,))
        status["sources"]["official"] = {"error": repr(e)}
        cfg, cls, smd5 = None, None, None

    # ---------- merged ----------
    merged_ok = False
    if cfg is not None:
        try:
            w2 = json.loads(fetch(UPSTREAM["wangerxiao"]).decode("utf-8"))
            wcls, wmd5, _ = load_spider(w2.get("spider", ""))
            w2_clean, w2_drop = clean_sites(w2, wcls, block)
            w2_clean = clean_parses(w2_clean, pblock)
            w2_clean = clean_lives(w2_clean, lblock)
            w2_clean = clean_doh(w2_clean, dblock)
            spider_same = str(cfg.get("spider", "")) == str(w2.get("spider", ""))
            o_keys = set(s["key"] for s in cleaned["sites"])
            extra = [s for s in w2_clean["sites"] if s["key"] not in o_keys]
            if spider_same:
                m = dict(cleaned)
                m["sites"] = list(cleaned["sites"]) + extra
                write_json("merged.json", m)
                merged_ok = True
                log("merged ok: %d 站点 (+%d 来自王二小, spider 相同)" % (len(m["sites"]), len(extra)))
            else:
                write_json("merged.json", cleaned)
                log("merged: spider 已变化(%s vs %s)，不合并，等于 official" % (smd5[:8], wmd5[:8]))
            status["sources"]["wangerxiao"] = {
                "spider_md5": wmd5, "classes": len(wcls), "sites_total": len(w2.get("sites", [])),
                "sites_kept": len(w2_clean["sites"]), "dropped": len(w2_drop),
                "spider_same_as_official": spider_same, "merged_added": len(extra) if spider_same else 0,
            }
        except Exception as e:
            log("merged FAIL: %r（保留旧文件）" % (e,))
            status["sources"]["wangerxiao"] = {"error": repr(e)}

    # ---------- fish ----------
    try:
        fish = json.loads(fetch(UPSTREAM["fish"]).decode("utf-8"))
        fcls, fmd5, _ = load_spider(fish.get("spider", ""))
        fclean, fdrop = clean_sites(fish, fcls, block)
        fclean = clean_parses(fclean, pblock)
        fclean = clean_lives(fclean, lblock)
        fclean = clean_doh(fclean, dblock)
        write_json("fish.json", fclean)
        status["sources"]["fish"] = {
            "spider_md5": fmd5, "classes": len(fcls),
            "sites_total": len(fish.get("sites", [])),
            "sites_kept": len(fclean["sites"]), "dropped": len(fdrop),
        }
        log("fish ok: %d/%d 保留, 剔除 %d, 类 %d" % (
            len(fclean["sites"]), len(fish.get("sites", [])), len(fdrop), len(fcls)))
    except Exception as e:
        log("fish FAIL: %r（保留旧文件）" % (e,))
        status["sources"]["fish"] = {"error": repr(e)}

    write_json("status.json", status)
    log("done")
    return 0


if __name__ == "__main__":
    sys.exit(main())
