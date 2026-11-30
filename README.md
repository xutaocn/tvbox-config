# TVBox 配置（每日自动更新）

每天 06:30（Asia/Shanghai）自动从上游拉取并净化后推送，地址固定不变，TVBox 里配一次即可。

## 三个配置

| 文件 | 站点 | 特点 |
|---|---|---|
| **merged.json** | 112 | 推荐。official 净化版 100 + 王二小独有 12，spider 相同（145 类），4K 站点 19 个 |
| official.json | 100 | 官方源净化版，只保留 dex 里真实存在的类 |
| fish.json | 104 | 摸鱼儿，完整 jar（1536 类），4K 站点 39 个，网盘源偏多 |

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
| **merged.json** | 103 | 25 | 17 | 0 |
| official.json | 91 | 25 | 17 | 0 |
| fish.json | 104 | 0 | 1 | 0 |

## 各字段清理口径

- `sites`：剔除 dex 里不存在的类（69）+ 直连死链（9）
- `parses`：两轮核验（HTTP + DoH/TCP），剔除 24 个
- `lives`：404 / DNS 不可达的剔除 6 个；type=3 python 类无 URL 的保留（无法静态测）
- `doh`：5 个全部不可达，清空，TVBox 走系统 DNS
- `rules` / `ads`：无法静态测活，保留（`ads` 在 app 里零引用）

## 更新日志

见 commits。
