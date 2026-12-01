# TVBox 配置（每日自动更新）

每天 06:30（Asia/Shanghai）自动从上游拉取并净化后推送，地址固定不变，TVBox 里配一次即可。

## 点播配置（only merged.json）

| 文件 | 站点 | 特点 |
|---|---|---|
| **merged.json** | 105 | 唯一维护的点播配置。官方上游净化版 + 王二小独有站点，spider 相同（145 类） |

上游的 `official.json` / `fish.json` 不再单独发布，只把官方上游作为 `merged.json` 的数据源。

## 直播（live.json 已撤下；`hubei_unicom.m3u` 已恢复发布）

`live.json` 已删除，`update.py` 不再生成它。仓库里的 `cctv.m3u`、`cctv_ysp.m3u`、`iptv_extra.m3u` 已于 2026-12-01 下架，不再对外发布。`hubei_unicom.m3u` 于 2026-12-01 重新发布，仅作为本人在 TVBox 里配置的外网备用直播源（94 条，含 CCTV-15 音乐与 CCTV-4K）。

其余三个播放列表已下载到本机保存（`D:\dev\tvbox\m3u\`），不再从仓库拉取，也不再对外发布；仓库只保留 `merged.json` / `blocklist.json` / `status.json` 与净化脚本 `update.py` / `probe.py`。

`merged.json` 内仍带上游清理后的 17 组直播组。

## 地址

```
https://raw.githubusercontent.com/xutaocn/tvbox-config/main/merged.json
```


## 净化规则

- 上游配置里 type=3（`csp_` 类爬虫）的站点，逐个比对 spider 包内 classes.dex 的真实类名，缺类的直接剔除（这些站点加载时必 SpiderNull）
- `blocklist.json` 里列出的直连站点（type=1 HTTP 接口）直接剔除，判定依据是 DNS NXDOMAIN、GFW 污染指向假 IP、连接超时
- 直播、解析、rules、ads、doh、headers、spider 全部原样保留

## 当前结果

| 文件 | 站点 | 解析 | 直播 | DoH |
|---|---|---|---|---|
| **merged.json** | 105 | 25 | 17 | 0 |

## 各字段清理口径

- `sites`：剔除 dex 里不存在的类（69）+ 直连死链（9）
- `parses`：两轮核验（HTTP + DoH/TCP），剔除 24 个
- `lives`：404 / DNS 不可达的剔除 6 个；type=3 python 类无 URL 的保留（无法静态测）
- `doh`：5 个全部不可达，清空，TVBox 走系统 DNS
- `rules` / `ads`：无法静态测活，保留（`ads` 在 app 里零引用）

## 维护机制

- **每天 06:30（北京时间）**：GitHub Actions 跑 `update.py`，拉上游 → 校验 spider md5 → 解析 dex 类名 → 剔除缺类站点 → 按 `blocklist.json` 剔除死源 → 合并王二小 → 推送
- **每月 1 号 05:30**：豆包定时任务在国内网络跑 `probe.py`，探测直连/解析/直播/DoH 的死活，更新 `blocklist.json` 后推送
- `probe.py` 只删"确认死"（NXDOMAIN / 端口不通 / 假 IP / 404 / DoH 不可达），超时等不确定的不动；活过来的会从 blocklist 自动移除

## 更新日志

见 commits。
