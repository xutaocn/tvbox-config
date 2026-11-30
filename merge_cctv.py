#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把央视频实时票（cctv_ysp.m3u）与国内 IPTV 备源合并成 cctv.m3u。

央视频票 4 小时有效，由 refresh_cctv.sh 定时重新生成；
IPTV 备源是固定地址，用于票过期或央视频线路失败时兜底。
"""
import re

YSP = "cctv_ysp.m3u"
OUT = "cctv.m3u"

# 国内 IPTV 备源：频道号 → (湖南是否可用, 山西是否可用)
HUNAN = "119.39.9.8:9901"
SHANXI = "124.165.251.82:85"
HUNAN_OK = {1, 2, 3, 4, 5, 7, 8, 9, 10, 11, 13, 14, 15}
SHANXI_OK = {1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15}


def iptv_urls(num):
    out = []
    if num in HUNAN_OK:
        out.append("http://%s/tsfile/live/%04d_1.m3u8?key=txiptv&playlive=0&authid=0" % (HUNAN, num))
    if num in SHANXI_OK:
        out.append("http://%s/tsfile/live/%04d_1.m3u8?key=txiptv&playlive=0&authid=0" % (SHANXI, num))
    return out


def main():
    raw = open(YSP, encoding="utf-8").read().splitlines()
    entries = []
    for i in range(len(raw) - 1):
        if raw[i].startswith("#EXTINF") and raw[i + 1].startswith("http"):
            entries.append((raw[i], raw[i + 1]))

    lines = ['#EXTM3U x-tvg-url="http://epg.51zmt.top:8000/e.xml"']
    backups = 0
    for info, url in entries:
        lines.append(info)
        lines.append(url)
        m = re.search(r'tvg-name="CCTV-(\d{1,2})"', info)
        if m:
            num = int(m.group(1))
            for b in iptv_urls(num):
                lines.append(info)
                lines.append(b)
                backups += 1

    open(OUT, "w", encoding="utf-8").write("\n".join(lines) + "\n")
    print("cctv.m3u: %d 个央视频道 + %d 条 IPTV 备线路 = %d 行" % (len(entries), backups, len(lines)))


if __name__ == "__main__":
    main()
