# TVBox 配置（每日自动更新）

每天 06:30（Asia/Shanghai）自动从上游拉取并净化后推送，地址固定不变，TVBox 里配一次即可。

## 三个配置

| 文件 | 站点 | 特点 |
|---|---|---|
| **merged.json** | 112 | 推荐。official 净化版 100 + 王二小独有 12，spider 相同（145 类），4K 站点 19 个 |
| official.json | 100 | 官方源净化版，只保留 dex 里真实存在的类 |
| fish.json | 104 | 摸鱼儿，完整 jar（1536 类），4K 站点 39 个，网盘源偏多 |

## 直播源（live.json，独立于点播配置）

直播单独一份配置，点播配置（merged / official / fish）里不再混直播组，两边互不干扰。

- **地址**：`https://raw.githubusercontent.com/xutaocn/tvbox-config/main/live.json`（TVBox 的"直播源地址"填这里）
- **组结构**：央视高清置顶（`playerType: 1` = IJK/LJK 硬解，自带 51zmt EPG）+ 上游清理后 16 组（Kimentanm 的同内容双代理重复项已去掉）
- **cctv.m3u** 是央视高清组的播放列表，两段来源合并：
  - **央视频官方票**（62 个频道，1080p，官方 CDN）：CCTV-1 至 CCTV-17 全套、CCTV-4K/8K、CCTV-16 4K、6 个 CGTN、3 个付费剧场、33 个省级卫视、CETV1、国学频道。票 4 小时有效，由定时任务每 3 小时刷新（`refresh_cctv.sh` → `gen_cctv.mjs` → `merge_cctv.py`）
  - **国内 IPTV 备源**（28 条，作 CCTV-1~15 的兜底）：湖南 IPTV `119.39.9.8:9901`（6.5 MB/s）+ 山西 IPTV `124.165.251.82:85`（413 KB/s）
- 新疆卫视当前无直播流（官方返回“节目已结束”），其余 62 个频道全部取票成功

## 地址

```
https://raw.githubusercontent.com/xutaocn/tvbox-config/main/merged.json
```

备用：

```
https://raw.githubusercontent.com/xutaocn/tvbox-config/main/official.json
https://raw.githubusercontent.com/xutaocn/tvbox-config/main/fish.json
```

## 净化规则

- 上游配置里 type=3（`csp_` 类爬虫）的站点，逐个比对 spider 包内 classes.dex 的真实类名，缺类的直接剔除（这些站点加载时必 SpiderNull）
- `blocklist.json` 里列出的直连站点（type=1 HTTP 接口）直接剔除，判定依据是 DNS NXDOMAIN、GFW 污染指向假 IP、连接超时
- 直播、解析、rules、ads、doh、headers、spider 全部原样保留

## 当前结果

| 文件 | 站点 | 解析 | 直播 | DoH |
|---|---|---|---|---|---|
| **merged.json** | 105 | 25 | 17 | 0 |
| official.json | 93 | 25 | 17 | 0 |
| fish.json | 104 | 0 | 1 | 0 |
| live.json | — | — | 17 | — |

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
