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
- 直播、解析、rules、ads、doh、headers、spider 全部原样保留

## 更新日志

见 commits。
