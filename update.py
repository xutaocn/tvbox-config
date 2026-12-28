#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""每日更新 TVBox 配置：只发布 merged.json（官方上游净化版 + 王二小合并）。

净化规则：type=3 且 api 为 csp_<类名> 的站点，若 spider 包内 classes.dex 找不到该类，剔除。
任一上游失败则保留该文件旧版本，其余照常更新。
"""
import hashlib
import io
import json
import os
import re
import struct
import sys
import time
import urllib.request
import zipfile
import zlib

UPSTREAM = {
    # 官方上游只作为 merged.json 的数据源，不再单独发布 official.json
    "official": "https://raw.githubusercontent.com/TVboxorg/TVbox/main/dist/official.json",
    "wangerxiao": "https://9280.kstore.vip/newwex.json",
}
UA = "Mozilla/5.0 (Linux; Android 14; armv7l) AppleWebKit/537.36 TVBox"

# 上游 2026-12-28 的 spider 包在 Init.init 中调用了有问题的 FreeTip.show(Context)，
# FreeTip.attachMarquee 字节码寄存器数不匹配，Android 17 会直接 VerifyError 导致 JAR 全局
# 初始化失败。这里只把 Init.init 里那一条 invoke 改成 NOP（同时重算 dex 校验和），
# 修补后的包以 spider.jpg 发布到本仓库（jsDelivr 不允许 .jar 扩展名），merged.json 内的 spider 指向它并带 md5。
FREE_TIP_CALL = bytes.fromhex("7110c7140a00")  # invoke-static {v10}, FreeTip.show(Context)
FREE_TIP_DESC = b"Lcom/github/catvod/spider/FreeTip;"
LOCAL_SPIDER_URL = "https://cdn.jsdelivr.net/gh/xutaocn/tvbox-config@main/spider.jpg"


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
    """下载 spider 包并解析类名，返回 (classes, md5, declared_md5, data)。失败抛异常。"""
    url, declared = parse_spider(spider)
    data = fetch(url, timeout=120)
    real = hashlib.md5(data).hexdigest()
    if declared and real != declared:
        raise ValueError("spider md5 不匹配 声明=%s 实际=%s" % (declared, real))
    zf = zipfile.ZipFile(io.BytesIO(data))
    cls = set()
    for n in [x for x in zf.namelist() if x.endswith(".dex")]:
        cls |= dex_classes(zf.read(n))
    return cls, real, declared, data


def patch_spider(data):
    """修补 Init.init 里触发 VerifyError 的 FreeTip.show 调用；无需修补返回 None。"""
    zf = zipfile.ZipFile(io.BytesIO(data))
    patched = False
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zo:
        for n in zf.namelist():
            if n.startswith("META-INF/"):
                continue  # dex 已改动，旧签名无用，直接丢弃
            raw = zf.read(n)
            if n.endswith(".dex") and FREE_TIP_DESC in raw and raw.count(FREE_TIP_CALL) == 1:
                dex = bytearray(raw)
                i = dex.find(FREE_TIP_CALL)
                dex[i:i + 6] = b"\x00" * 6
                dex[12:32] = hashlib.sha1(bytes(dex[32:])).digest()
                struct.pack_into("<I", dex, 8, zlib.adler32(bytes(dex[12:])) & 0xFFFFFFFF)
                raw = bytes(dex)
                patched = True
            zi = zipfile.ZipInfo(n, date_time=zf.getinfo(n).date_time)
            zi.compress_type = zf.getinfo(n).compress_type
            zi.external_attr = zf.getinfo(n).external_attr
            zo.writestr(zi, raw)
    return out.getvalue() if patched else None


def load_blocklist():
    try:
        with open("blocklist.json", encoding="utf-8") as f:
            d = json.load(f)
        return (set(d.get("keys", [])), set(d.get("parse_keys", [])),
                set(d.get("live_keys", [])), set(d.get("doh_names", [])))
    except Exception:
        return set(), set(), set(), set()


def drop_lives(cfg):
    """直播源已全量撤下：merged.json 的 lives 置为空数组（键保留、值为空），上游带的直播源一律丢弃。

    保留键而不是删掉，是为了让客户端仍进入「配置里有 lives 字段」的分支，
    顺手把本地缓存的直播组一起清掉；删键会让客户端直接跳过这段，旧缓存留在机器上。
    """
    cfg = dict(cfg)
    cfg["lives"] = []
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


def clean_sites(cfg, classes, block=None):
    block = block or set()
    kept, dropped = [], []
    for s in cfg.get("sites", []):
        key = str(s.get("key", ""))
        api = str(s.get("api", ""))
        # 上游会把站点 key 加上 tv_pref-001_ / tv_back-023_ 等前缀，去掉前缀后原名命中 blocklist 同样剔除
        if key in block or any(b and key.endswith("_" + b) for b in block):
            dropped.append(key + "(blocklist)")
            continue
        if s.get("type") == 3 and api.startswith("csp_") and api[4:] not in classes:
            dropped.append(key)
            continue
        kept.append(s)
    out = dict(cfg)
    out["sites"] = kept
    return out, dropped


def ensure_home(cfg, stage):
    """配置必须保留可用首页：优先固定豆瓣为 indexs=1，否则沿用上游已有首页标记。"""
    sites = cfg.get("sites") or []
    if not sites:
        raise ValueError("%s 站点为空" % stage)
    home = None
    for key in ("Douban", "豆瓣"):
        for site in sites:
            if str(site.get("key", "")) == key:
                home = site
                break
        if home is not None:
            break
    if home is not None:
        for site in sites:
            site.pop("indexs", None)
        home["indexs"] = 1
    if not any(site.get("indexs") for site in sites):
        raise ValueError("%s 缺少可用首页站点(indexs=1)，保留旧 merged.json" % stage)
    return cfg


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


# 上游配置的站点名普遍带 emoji 装饰（💓虎斑┃4K💓、💥咕噜┃秒播💥），手机版列表里
# 一排排彩色图标很杂乱；写盘前统一剥掉装饰符号和零宽连接符，只留纯文字名称，
# 站名中间的竖杠 ┃（如 花卷┃4K）保留，只去掉首尾多余的分隔符。
NAME_EMOJI = re.compile("[\U0001F000-\U0001FAFF\u200d\ufe0f]")


def clean_names(cfg):
    for group in ("sites", "parses", "lives"):
        for item in cfg.get(group) or []:
            if not isinstance(item, dict) or not item.get("name"):
                continue
            name = NAME_EMOJI.sub("", str(item["name"]))
            name = name.replace("\u3000", " ")
            name = re.sub(r"\s+", " ", name)
            name = re.sub(r"\s*┃\s*", "┃", name)
            name = name.strip().strip("【】|｜┃ ")
            if name:
                item["name"] = name
    return cfg


# 首页站点（indexs:1）在上游里叫「免费分享」，是引流话术，且上游哪天改名也不可控；
# 按 key 固定成中性名，写盘前覆盖，上游改名同样生效。
SITE_RENAME = {
    "Douban": "豆瓣┃推荐",
    "豆瓣": "豆瓣┃推荐",
}


def rename_sites(cfg):
    for s in cfg.get("sites") or []:
        if not isinstance(s, dict):
            continue
        new = SITE_RENAME.get(str(s.get("key", "")))
        if new and s.get("name") != new:
            s["name"] = new
    return cfg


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

    # ---------- official ----------
    try:
        raw = fetch(UPSTREAM["official"])
        cfg = json.loads(raw.decode("utf-8"))
        official_spider_raw = str(cfg.get("spider", ""))
        cls, smd5, _, spider_data = load_spider(official_spider_raw)
        patched = patch_spider(spider_data)
        if patched is not None:
            pmd5 = hashlib.md5(patched).hexdigest()
            cfg = dict(cfg)
            cfg["spider"] = "%s;md5;%s" % (LOCAL_SPIDER_URL, pmd5)
            log("spider patched: %s -> %s" % (smd5[:8], pmd5[:8]))
        else:
            pmd5 = smd5
        cleaned, dropped = clean_sites(cfg, cls, block)
        cleaned = clean_parses(cleaned, pblock)
        cleaned = clean_doh(cleaned, dblock)
        # 只作 merged 的数据源，不落 official.json
        status["sources"]["official_upstream"] = {
            "config_md5": hashlib.md5(raw).hexdigest(),
            "spider_md5": smd5,
            "spider_published_md5": pmd5,
            "spider_patched": patched is not None,
            "classes": len(cls),
            "sites_total": len(cfg.get("sites", [])),
            "sites_kept": len(cleaned["sites"]),
            "dropped": len(dropped),
        }
        log("upstream ok: %d/%d 保留, 剔除 %d, 类 %d" % (
            len(cleaned["sites"]), len(cfg.get("sites", [])), len(dropped), len(cls)))
    except Exception as e:
        log("upstream FAIL: %r（merged.json 保留旧文件）" % (e,))
        status["sources"]["official_upstream"] = {"error": repr(e)}
        cfg, cls, smd5, patched = None, None, None, None

    # ---------- merged ----------
    merged_ok = False
    if cfg is not None:
        try:
            w2 = json.loads(fetch(UPSTREAM["wangerxiao"]).decode("utf-8"))
            wcls, wmd5, _, _ = load_spider(w2.get("spider", ""))
            w2_clean, w2_drop = clean_sites(w2, wcls, block)
            w2_clean = clean_parses(w2_clean, pblock)
            w2_clean = clean_doh(w2_clean, dblock)
            spider_same = official_spider_raw == str(w2.get("spider", ""))
            o_keys = set(s["key"] for s in cleaned["sites"])
            extra = [s for s in w2_clean["sites"] if s["key"] not in o_keys]
            if spider_same:
                m = dict(cleaned)
                m["sites"] = list(cleaned["sites"]) + extra
                m["sites"], dup = dedup_sites(m["sites"])
                if dup:
                    log("dedup: 去掉 %d 个换皮重复站点 %r" % (len(dup), dup))
                out = with_cdn_hosts(rename_sites(clean_names(drop_lives(m))))
                out = ensure_home(out, "merged")
                write_json("merged.json", out)
                merged_ok = True
                log("merged ok: %d 站点 (+%d 来自王二小, spider 相同)" % (len(m["sites"]), len(extra)))
            else:
                m = dict(cleaned)
                m["sites"], dup = dedup_sites(m["sites"])
                if dup:
                    log("dedup: 去掉 %d 个换皮重复站点 %r" % (len(dup), dup))
                out = with_cdn_hosts(rename_sites(clean_names(drop_lives(m))))
                out = ensure_home(out, "merged")
                write_json("merged.json", out)
                merged_ok = True
                log("merged: spider 已变化(%s vs %s)，不合并，等于 official" % (smd5[:8], wmd5[:8]))
            status["sources"]["wangerxiao"] = {
                "spider_md5": wmd5, "classes": len(wcls), "sites_total": len(w2.get("sites", [])),
                "sites_kept": len(w2_clean["sites"]), "dropped": len(w2_drop),
                "spider_same_as_official": spider_same, "merged_added": len(extra) if spider_same else 0,
            }
        except Exception as e:
            log("merged FAIL: %r（保留旧文件）" % (e,))
            status["sources"]["wangerxiao"] = {"error": repr(e)}

    if merged_ok:
        if patched is not None:
            if not os.path.exists("spider.jpg") or open("spider.jpg", "rb").read() != patched:
                with open("spider.jpg", "wb") as f:
                    f.write(patched)
        elif os.path.exists("spider.jpg"):
            os.remove("spider.jpg")
    write_json("status.json", status)
    log("done")
    return 0


if __name__ == "__main__":
    sys.exit(main())
