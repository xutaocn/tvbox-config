# TVBox 配置（每日自动更新）

每天 06:30（Asia/Shanghai）自动从上游拉取并净化后推送，地址固定不变，TVBox 里配一次即可。

## 点播配置（只维护 merged.json）

| 文件 | 站点 | 特点 |
|---|---|---|
| **merged.json** | 101 | 摸鱼儿（`https://6800.kstore.vip/fish.json`）净化版：保留 101 个站点（全部命中 spider 类，0 缺类），其中 37 个 4K 标签；首站「片单精选」改接仓库内 `douban.js`（豆瓣移动端 rexxar 接口），其余仍用 fish spider |

上游是单一完整 spider（md5 `322eb74e7c0bb9d768e690f13ece6af1`，1623 个 spider 类），不再合并官方拼盘和王二小。

## 直播、解析

- 上游自带的本地 `127.0.0.1:5266` 直播源（superiptv）和弹幕地址依赖摸鱼儿客户端本地服务，`update.py` 会去掉；TVBox 自己的 `127.0.0.1:9978` 壁纸代理保留。
- 仓库里的 `cctv.m3u`、`cctv_ysp.m3u`、`hubei_unicom.m3u`、`iptv_extra.m3u` 已于 2026-12-01 全部下架，不再对外发布，也不再从仓库拉取。

仓库保留 `merged.json` / `blocklist.json` / `status.json` 与净化脚本 `update.py` / `probe.py`，以及首站自用的 JS Spider `douban.js`。

## 地址

```
https://raw.githubusercontent.com/xutaocn/tvbox-config/main/merged.json
```

镜像（可选）：

```
https://cdn.jsdelivr.net/gh/xutaocn/tvbox-config@main/merged.json
```

## 净化规则

- 上游配置里 type=3（`csp_` 类爬虫）的站点，逐个比对 spider 包内 classes.dex 的真实类名，缺类的直接剔除（当前 101/101 全部命中）
- 首站 `Douban`（“🌕️┆片单┆精选”）改用仓库托管的 `douban.js`：用 `m.douban.com/rexxar/api/v2` 接口重做片单首页/分类/搜索/详情，避开上游 `frodo.douban.com` 的 997 反爬；海报自动附加 `@Referer=https://m.douban.com/`，详情页无播放地址时由 App 自动跨站搜索片源
- 把设置/文件/盘搜等工具入口移到末尾
- `blocklist.json` 里列出的站点 key 直接剔除（当前上游无命中）
- ext 完全相同的换皮站点去重（当前 0 个重复）
- 去掉本地 5266 直播/弹幕等摸鱼儿客户端专属地址

## 当前结果

| 文件 | 站点 | 4K 标签 | 解析 | 直播 | DoH |
|---|---|---|---|---|---|
| **merged.json** | 101 | 37 | 0 | 0 | 0 |

`hosts` 里固定写入 `raw.githubusercontent.com=185.199.108.133`，避免小米电视 IPv6 无出口时拉取超时。

## 维护机制

- **每天 06:30（北京时间）**：GitHub Actions 跑 `update.py`，拉取摸鱼儿上游 → 校验 spider md5 → 解析 dex 类名 → 剔除缺类站点 → 清理本地专属地址 → 去重 → 把首站 `Douban` 的 `api` 固定为 `douban.js` → 更新 `merged.json` 并推送；上游失败时保留旧 `merged.json` 并以非零退出码让 Actions 报错
- **每月 1 号 05:30**：豆包定时任务运行 `probe.py`，探测直连/解析/直播/DoH 死链，更新 `blocklist.json` 后推送
- `probe.py` 只删“确认死”（NXDOMAIN / 端口不通 / 假 IP / 404 / DoH 不可达），超时和本地回环地址不动

## 更新日志

见 commits。
