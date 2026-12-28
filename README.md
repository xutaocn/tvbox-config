# TVBox 配置（每日自动更新）

每天 06:30（Asia/Shanghai）自动从上游拉取并净化后推送，地址固定不变，TVBox 里配一次即可。

## 点播配置

只维护一个点播配置 **merged.json**，不再发布其它源配置文件；上游原版不再单独落盘。

| 文件 | 站点 | 特点 |
|---|---|---|
| **merged.json** | 55 | 唯一对外配置。官方上游净化版（剔除缺类、blocklist 死源与死解析），首页固定为「豆瓣┃推荐」 |
| spider.jpg | - | 上游 spider 的字节码修补版（仅移除 `Init.init` 里触发 VerifyError 的 `FreeTip.show` 调用），由 merged.json 内 `spider` 字段引用（raw.githubusercontent.com）并带 md5 校验；不再写 raw 的 hosts 映射，避免手机 DoH 下被映射成 IP 后再走 DoH 解析失败 |

## 直播（live.json / m3u / merged.json 的 lives 全部撤下）

`live.json` 已删除，`update.py` 不再生成它。仓库里的 `cctv.m3u`、`cctv_ysp.m3u`、`hubei_unicom.m3u`、`iptv_extra.m3u` 已于 2026-12-01 全部下架，不再对外发布。

这四个播放列表已下载到本机保存（`D:\dev\tvbox\m3u\`），不再从仓库拉取，也不再对外发布；仓库只保留 `merged.json` / `blocklist.json` / `status.json` 与净化脚本 `update.py` / `probe.py`。

`merged.json` 里的 `lives` 统一置为空数组（键保留、值为空）：`update.py` 写盘前由 `drop_lives()` 处理，上游带的直播源一律丢弃。保留键而不删掉，是为了让客户端仍进入「有 `lives` 字段」的分支，把本地缓存的直播组一并清掉；电视版里「直播」入口打开是空列表。

## 地址

```
https://raw.githubusercontent.com/xutaocn/tvbox-config/main/merged.json
```


## 净化规则

- 上游配置里 type=3（`csp_` 类爬虫）的站点，逐个比对 spider 包内 classes.dex 的真实类名，缺类的直接剔除（这些站点加载时必 SpiderNull）
- `blocklist.json` 里列出的直连站点（type=1 HTTP 接口）直接剔除，判定依据是 DNS NXDOMAIN、GFW 污染指向假 IP、连接超时、以及 app 真实请求（`?ac=list`）持续 5xx
- 解析、rules、ads、doh、headers、spider 全部原样保留；`lives` 一律置空（保留键、值为空数组）

## 当前结果

| 文件 | 站点 | 解析 | 直播 | DoH |
|---|---|---|---|---|
| **merged.json** | 55 | 19 | 0 | 0 |

## 各字段清理口径

- `sites`：上游 160 站中剔除 dex 缺类（103）+ blocklist 屏蔽（2，盘迷、索尼死源），保留 55 站
- `parses`：两轮核验（HTTP + DoH/TCP），按 `parse_keys` 剔除 27 个，保留 19 个
- `lives`：置为空数组（键保留）。上游带来的直播组全部丢弃，电视版「直播」入口为空
- `doh`：5 个全部不可达，清空，TVBox 走系统 DNS
- `rules` / `ads`：无法静态测活，保留（`ads` 在 app 里零引用）

## 维护机制

- **每天 06:30（北京时间）**：GitHub Actions 跑 `update.py`，拉上游 → 校验 spider md5 → 必要时修补并更新 `spider.jpg` → 解析 dex 类名 → 剔除缺类站点 → 按 `blocklist.json` 剔除死源/死解析 → 固定首页 → 推送
- **每月 1 号 05:30**：豆包定时任务在国内网络跑 `probe.py`，探测直连/解析/DoH 的死活，更新 `blocklist.json` 后推送
- `probe.py` 只删"确认死"（NXDOMAIN / 端口不通 / 假 IP / 404·410 / 5xx 连续 3 次 / DoH 不可达），超时等不确定的不动
- type=1 采集站按 app 的真实请求探测：自动补 `ac=list` 并校验返回确实是接口数据（含 `class`/`list`/`code`/`pageindex`）。不带参数时 base 可能 200 而带参数 503，只看 base 会把死源探成活的
- `keys` 只增不减：本次探测判活的旧条目不会自动放回（这类站多为间歇性 5xx，放回去会让用户随机白屏），只在运行日志里提示"疑似复活"，要不要恢复由人工决定；`manual_keys` 里人工钉死的站永久保留

## 更新日志

见 commits。
