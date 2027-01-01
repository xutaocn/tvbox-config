# TVBox 配置（每日自动更新）

每天 06:30（Asia/Shanghai）自动从上游拉取并净化后推送，地址固定不变，TVBox 里配一次即可。

## 点播配置

只维护一个点播配置 **merged.json**，不再发布其它源配置文件；上游原版不再单独落盘。

| 文件 | 站点 | 特点 |
|---|---|---|
| **merged.json** | 89 | 唯一对外配置。基于官方上游站点列表净化：去掉站点名 emoji/图标和「王二小」字样，首页站点显示名改为「豆瓣热门」，首页固定第一位、名称含 4K 的站点紧随其后全部排前（双星排在整组 4K 之后，其余保持上游相对顺序）；剔除确认死链、直播源、人工钉死的 115-only 源（盘迷、115分享）以及全部 Python 站点和迅雷源，以及手动剔除的 123、趣盘、韩圈、剧圈99、即刻、指南、人人、体育┃直播、新片┃预告、Emby、Emby001 |

## 直播（live.json / m3u / merged.json 的 lives 全部撤下）

`live.json` 已删除，`update.py` 不再生成它。仓库里的 `cctv.m3u`、`cctv_ysp.m3u`、`hubei_unicom.m3u`、`iptv_extra.m3u` 已于 2026-12-01 全部下架，不再对外发布。

这四个播放列表已下载到本机保存（`D:\dev\tvbox\m3u\`），不再从仓库拉取，也不再对外发布；仓库只保留 `merged.json`、`blocklist.json`、`status.json`、`spider.jpg`、`guard.jpg` 与脚本 `update.py` / `probe.py`。

`merged.json` 里的 `lives` 统一置为空数组（键保留、值为空）：`update.py` 写盘前由 `drop_lives()` 处理，上游带的直播源一律丢弃。保留键而不删掉，是为了让客户端仍进入「有 `lives` 字段」的分支，把本地缓存的直播组一并清掉；电视版里「直播」入口打开是空列表。

## 地址

```
https://raw.githubusercontent.com/xutaocn/tvbox-config/main/merged.json
```

## 净化规则

- 站点直接使用官方上游 `TVboxorg/TVbox` 的 `official.json`，去掉站点名里的 emoji/图标、「王二小」字样和首尾装饰分隔符（如「花卷┃4K·王二小」→「花卷┃4K」「韩剧┃秒播·王二小」→「韩剧┃秒播」），首页站点（key=`豆瓣`）显示名改为「豆瓣热门」；不再合并王二小独立配置
- 死源判定：探测确认死链（域名/端口/HTTP 状态）之外，搜索实测搜不出结果的站点也按死源处理，人工钉死进 `blocklist.json` 的 `keys` 与 `manual_keys`（如韩圈、剧圈99、即刻、指南、人人）
- 按品牌去重：站点名去掉装饰后按 `┃｜•·` 和空白取第一段作为品牌词；王二小 Guard 站点（key 以 `tv_pref-001_` 开头或名称含「王二小」）的品牌词与任一官方站点相同时，只保留官方站点、删除重复的王二小站点（如玩偶、瓜子、热播、爱看、哔哩、独播、蜻蜓、戏曲）；只去重不整类删站，其余 Guard 站点保留（名称去掉「王二小」字样）
- 排序：首页站点（豆瓣热门）固定第一位；名称含 4K（不区分大小写）的站点紧随其后全部排最前（官方和王二小 Guard 里的 4K 站都算），按上游相对顺序；其中「双星」固定排在整个 4K 组的末尾（全部 4K 站之后、其余站点之前）；其余站点保持上游相对顺序
- `blocklist.json` 的 `keys`（确认死链 + 人工钉死，含盘迷/115分享、全部 Python 站点和迅雷吧）直接剔除；`parse_keys` 剔除确认死的解析；`doh_names` 剔除死 DoH
- 上游 `parses` 原样保留，只按 `parse_keys` 剔除死解析
- `lives` 一律置空（保留键，值为空数组）
- 站点自带 `jar` 的 csp 站点按上游原样保留，不再拿全局 spider 去误判缺类；只有没有站点级 `jar` 的 csp 站点才校验本地修补版 `spider.jpg` 的类，缺类的确为死源才剔除
- 上游王二小 Guard 站点自带的 jar 地址统一替换为仓库内独立发布 `guard.jpg`（2026-12-31 新负载，保留 115 过滤、Android 14 加载修复与去提示，固定提交地址），避免 115 结果回流，也不覆盖全局 `spider.jpg`
- 全局 spider 固定为仓库内修补版官方 `spider.jpg`（修复 `FreeTip` 字节码、去掉顶部提示条；云盘 Cookie 同步写入 App 私有目录并在外部文件读不到时回退读取，修复 Android 11+ 扫码成功仍显示未登录），通过 `testingcf.jsdelivr.net` 固定提交地址分发，避免上游坏包导致 JAR 初始化失败

## 当前结果

| 文件 | 站点 | 解析 | 直播 | DoH |
|---|---|---|---|---|
| **merged.json** | 89 | 25 | 0 | 0 |

## 维护机制

- **每天 06:30（北京时间）**：GitHub Actions 跑 `update.py`，拉官方上游 → 按 `blocklist.json` 剔死链 → 按品牌去重王二小 Guard 重复站点 → 校验本地修补版 spider 的类（仅无站点级 jar 的 csp 站）→ 去掉直播 → 排序（首页「豆瓣热门」固定第一位，4K 站点紧随其后靠前，双星排 4K 组末）→ 写 `merged.json`
- **每月 1 号 05:30**：豆包定时任务在国内网络跑 `probe.py`，探测直连/解析/DoH 的死活，更新 `blocklist.json` 后推送
- `probe.py` 只删“确认死”（NXDOMAIN / 端口不通 / 假 IP / 404·410 / 5xx 连续 3 次 / DoH 不可达），超时等不确定的不动
- type=1 采集站按 app 的真实请求探测：自动补 `ac=list` 并校验返回确实是接口数据（含 `class`/`list`/`code`/`pageindex`）
- `keys` 只增不减，`manual_keys` 为人工钉死的站永久保留

## 更新日志

见 commits。
