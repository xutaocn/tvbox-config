#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""每日更新 TVBox 配置：只发布 merged.json，站点基于官方上游净化。

处理规则：
1. 按 blocklist.json 剔除确认死链/死解析/死 DoH（含人工钉死的 115-only 源）；
2. 直播字段统一置空（保留 lives 键，值为 []）；
3. 仅对没有站点级 jar 的 csp_ 站点校验本地修补版 spider 的类，缺类站点剔除；
   有站点级 jar 的站点按上游原样保留，不再误判；
4. 站点名去掉 emoji/图标和「王二小」字样，首页站点（key=豆瓣）显示名改为「豆瓣热门」；
5. 按品牌去重：王二小 Guard 站点与官方站点品牌相同时，只保留官方站点；
6. 排序：首页站点固定第一位，名称含 4K 的站点紧随其后优先，其余保持上游相对顺序；
   其中「双星」固定排在整个 4K 组的末尾（全部 4K 站之后、其余站点之前）。
上游拉取失败时保留旧 merged.json。
"""
import hashlib
import io
import json
import re
import struct
import sys
import time
import urllib.request
import zipfile

UPSTREAM = "https://raw.githubusercontent.com/TVboxorg/TVbox/main/dist/official.json"
UA = "Mozilla/5.0 (Linux; Android 14; armv7l) AppleWebKit/537.36 TVBox"

HOME_KEY = "豆瓣"
HOME_NAME = "豆瓣热门"
# 这些 4K 站点固定排在整个 4K 组的末尾（全部 4K 站之后、其余站点之前）
TAIL_4K_KEYS = {"双星"}
GUARD_KEY_PREFIX = "tv_pref-001_"
NAME_SPLIT_RE = re.compile(r"[┃｜•·\s]+")
ICON_RE = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF\u200D\uFE0F\uFE0E\u20E3]")

SPIDER_FILE = "spider.jpg"
# 修补版官方 spider（修复 FreeTip 字节码，删除顶部提示条，云盘 Cookie 双写应用私有目录兜底），固定到已推送的提交，
# 避免 jsDelivr 主分支缓存拿到旧文件导致 md5 不匹配。
PINNED_SPIDER = (
    "https://testingcf.jsdelivr.net/gh/xutaocn/tvbox-config@"
    "f6c3123d4f91dcbb165472e60da751ff94710e95/spider.jpg"
    ";md5;dbf6684b7a9086b866928127357a249e"
)
PINNED_SPIDER_MD5 = "dbf6684b7a9086b866928127357a249e"

# 上游王二小 Guard 站点自带的 jar（oss4liview.moji.com，地址会随日期变化）。
# 统一换成我们带 115 过滤、Android 14 修复和去提示的同一套 Guard 包（2026-12-31 负载），
# 独立存为 guard.jpg，避免覆盖全局 spider.jpg；固定提交地址防止 jsDelivr 缓存旧包。
PATCHED_GUARD_JAR = (
    "https://testingcf.jsdelivr.net/gh/xutaocn/tvbox-config@"
    "580ee16b89bcc974a8585ca9b18c1aca44d20b55/guard.jpg"
    ";md5;d0449f9857bf2961da4457e872d7eb93"
)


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


def load_pinned_spider():
    """读取仓库内修补版 spider.jpg，校验 md5 后返回 classes.dex 中的类名集合。"""
    with open(SPIDER_FILE, "rb") as f:
        data = f.read()
    real = hashlib.md5(data).hexdigest()
    if real != PINNED_SPIDER_MD5:
        raise ValueError("本地 spider.jpg md5=%s 与固定 spider 声明=%s 不一致" % (
            real, PINNED_SPIDER_MD5))
    zf = zipfile.ZipFile(io.BytesIO(data))
    classes = set()
    for n in zf.namelist():
        if n.endswith(".dex"):
            classes |= dex_classes(zf.read(n))
    if not classes:
        raise ValueError("本地 spider.jpg 未解析到任何类")
    return classes


def load_blocklist():
    try:
        with open("blocklist.json", encoding="utf-8") as f:
            d = json.load(f)
        return (set(d.get("keys", [])), set(d.get("parse_keys", [])),
                set(d.get("live_keys", [])), set(d.get("doh_names", [])))
    except Exception:
        return set(), set(), set(), set()


def drop_lives(cfg):
    """直播源全量撤下：保留 lives 键并置空数组，让客户端清掉本地缓存的直播组。"""
    cfg = dict(cfg)
    cfg["lives"] = []
    return cfg


def clean_doh(cfg, dblock):
    if not dblock or not cfg.get("doh"):
        return cfg
    cfg = dict(cfg)
    cfg["doh"] = [x for x in cfg.get("doh", [])
                  if str(x.get("name", "")) not in dblock]
    return cfg


def clean_parses(cfg, pblock):
    if not pblock:
        return cfg, []
    cfg = dict(cfg)
    kept, dropped = [], []
    for p in cfg.get("parses", []):
        name = str(p.get("name", ""))
        url = str(p.get("url", ""))
        base = url.split("?")[0]
        if (name + "|" + url) in pblock or (name + "|" + base) in pblock:
            dropped.append(name + "|" + base)
            continue
        kept.append(p)
    cfg["parses"] = kept
    return cfg, dropped


def clean_site_name(name):
    """去掉站点名里的 emoji/图标、「王二小」字样和首尾装饰分隔符，保留中文、英文和中间分隔。"""
    text = ICON_RE.sub("", str(name))
    text = text.replace("王二小", "")
    text = re.sub(r"\s+", " ", text).strip(" \t\u3000┃｜•·")
    return text or str(name).strip()


def site_brand(site):
    """取站点名的品牌词：去装饰后按分隔符取第一段，忽略大小写。"""
    name = clean_site_name(site.get("name", ""))
    return NAME_SPLIT_RE.split(name, 1)[0].strip().casefold()


def is_guard_site(site):
    """王二小 Guard 站点：优先按上游 key 前缀识别，名称带「王二小」也兜底识别。"""
    return (str(site.get("key", "")).startswith(GUARD_KEY_PREFIX)
            or "王二小" in str(site.get("name", "")))


def dedup_guard_sites(cfg):
    """同一品牌的官方站点与王二小 Guard 站点重复时，只保留官方站点。"""
    sites = cfg.get("sites", [])
    official_brands = {site_brand(s) for s in sites if not is_guard_site(s)}
    kept, dropped = [], []
    for s in sites:
        brand = site_brand(s)
        if is_guard_site(s) and brand and brand in official_brands:
            dropped.append(str(s.get("key", "")))
            continue
        kept.append(s)
    out = dict(cfg)
    out["sites"] = kept
    return out, dropped


def is_4k_site(site):
    """名称含 4K（不区分大小写）的站点。"""
    return "4k" in clean_site_name(site.get("name", "")).casefold()


def order_sites(cfg):
    """首页站点（key=豆瓣）固定第一位，名称带 4K 的站点紧随其后优先，其余保持上游相对顺序。
    TAIL_4K_KEYS 里的站点排在整个 4K 组的末尾（全部 4K 站之后、其余站点之前）。"""
    sites = cfg.get("sites", [])
    home = [s for s in sites if str(s.get("key", "")) == HOME_KEY]
    rest = [s for s in sites if str(s.get("key", "")) != HOME_KEY]
    four_k = [s for s in rest if is_4k_site(s)]
    four_k_main = [s for s in four_k if str(s.get("key", "")) not in TAIL_4K_KEYS]
    four_k_tail = [s for s in four_k if str(s.get("key", "")) in TAIL_4K_KEYS]
    others = [s for s in rest if not is_4k_site(s)]
    out = dict(cfg)
    out["sites"] = home + four_k_main + four_k_tail + others
    return out


def clean_sites(cfg, classes, block):
    """按 blocklist 和缺失类清理站点；尊重站点级 jar，不误删带独立 jar 的站点。"""
    kept, dropped_block, dropped_class = [], [], []
    for s in cfg.get("sites", []):
        key = str(s.get("key", ""))
        api = str(s.get("api", ""))
        if key in block or any(b and key.endswith("_" + b) for b in block):
            dropped_block.append(key)
            continue
        guard = is_guard_site(s)
        s = dict(s)
        s["name"] = HOME_NAME if key == HOME_KEY else clean_site_name(s.get("name", ""))
        jar = str(s.get("jar", "")).strip()
        if jar and guard:
            s["jar"] = PATCHED_GUARD_JAR
            jar = PATCHED_GUARD_JAR
        # 只有没有站点级 jar 的 csp_ 站点才依赖全局 spider；缺类才真是死源。
        if not jar and s.get("type") == 3 and api.startswith("csp_") \
                and api[4:] not in classes:
            dropped_class.append(key)
            continue
        kept.append(s)
    out = dict(cfg)
    out["sites"] = kept
    return out, dropped_block, dropped_class


def require_home(cfg, classes, stage):
    sites = cfg.get("sites") or []
    if not sites:
        raise ValueError("%s 站点为空" % stage)
    first = sites[0]
    api = str(first.get("api", ""))
    jar = str(first.get("jar", "")).strip()
    if first.get("type") == 3 and api.startswith("csp_") and not jar \
            and api[4:] not in classes:
        raise ValueError("%s 首页站点 %s 缺少 spider 类 %s，保留旧 merged.json" % (
            stage, first.get("key"), api))


def write_json(path, obj):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)


def main():
    status = {"updated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
              "sources": {}}
    block, pblock, lblock, dblock = load_blocklist()
    status["blocklist_size"] = len(block)
    status["parse_blocklist_size"] = len(pblock)
    status["live_blocklist_size"] = len(lblock)
    status["doh_blocklist_size"] = len(dblock)
    status["pinned_spider"] = PINNED_SPIDER
    try:
        classes = load_pinned_spider()
        raw = fetch(UPSTREAM)
        cfg = json.loads(raw.decode("utf-8"))
        upstream_spider = str(cfg.get("spider", ""))
        cleaned, dropped_block, dropped_class = clean_sites(cfg, classes, block)
        cleaned, dropped_duplicate = dedup_guard_sites(cleaned)
        cleaned, dropped_parses = clean_parses(cleaned, pblock)
        cleaned = clean_doh(cleaned, dblock)
        out = drop_lives(cleaned)
        out = order_sites(out)
        out["spider"] = PINNED_SPIDER
        require_home(out, classes, "merged")
        write_json("merged.json", out)
        status["sources"]["official_upstream"] = {
            "config_md5": hashlib.md5(raw).hexdigest(),
            "upstream_spider": upstream_spider,
            "spider_md5": PINNED_SPIDER_MD5,
            "classes": len(classes),
            "sites_total": len(cfg.get("sites", [])),
            "sites_kept": len(out["sites"]),
            "dropped_blocklist": dropped_block,
            "dropped_duplicate": dropped_duplicate,
            "dropped_missing_class": dropped_class,
            "dropped_parses": dropped_parses,
            "parses_kept": len(out.get("parses", [])),
        }
        log("merged ok: %d/%d 站，blocklist 剔除 %d，重复品牌剔除 %d，缺类剔除 %d，解析剔除 %d，保留 %d" % (
            len(out["sites"]), len(cfg.get("sites", [])), len(dropped_block),
            len(dropped_duplicate), len(dropped_class), len(dropped_parses),
            len(out.get("parses", []))))
    except Exception as e:
        log("upstream FAIL: %r（merged.json 保留旧文件）" % (e,))
        status["sources"]["official_upstream"] = {"error": repr(e)}

    write_json("status.json", status)
    log("done")
    return 0


if __name__ == "__main__":
    sys.exit(main())
