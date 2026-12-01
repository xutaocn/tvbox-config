# TVBox 配置（每日自动更新）

每天 06:30（Asia/Shanghai）自动从上游拉取并净化后推送，地址固定不变，TVBox 里配一次即可。

## 点播配置（only merged.json）

| 文件 | 站点 | 特点 |
|---|---|---|
| **merged.json** | 105 | 唯一维护的点播配置。官方上游净化版 + 王二小独有站点，spider 相同（145 类） |

上游的 `official.json` / `fish.json` 不再单独发布，只把官方上游作为 `merged.json` 的数据源。

## 直播（live.json 已撤下）

`live.json` 已从仓库删除，`update.py` 不再生成它，TVBox 的“直播源地址”先留空即可。仓库里仍保留可直接当 M3U 直播源填的播放列表：

- **cctv.m3u**：央视频官方票 62 个频道（1080p，CCTV-1~17 全套、4K/8K、6 个 CGTN、付费剧场、33 个省级卫视）+ 国内 IPTV 备源 28 条（CCTV-1~15 兜底）。票有效期 4 小时，自动刷新任务已停止，过期后需重新执行 `refresh_cctv.sh` 取票
- **hubei_unicom.m3u**：湖北联通 IPTV 组播 91 频道（rtp://228.0.0.x，仅联通宽带且 IGMP 通的环境可播）
- **iptv_extra.m3u**：免登录地方台/景观高清

`merged.json` 内仍带上游清理后的 17 组直播组，不填直播源地址时 TVBox 不会加载它们。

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
