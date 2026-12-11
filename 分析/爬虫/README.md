# 公开数据采集

用 Python 标准库（`urllib` + `html.parser`）抓公开网页表格，存 SQLite。无第三方依赖。

## 实现

| 项 | 做法 |
|---|---|
| robots.txt | 抓取前解析，`Disallow` 的路径跳过 |
| 请求间隔 | 0.6s |
| User-Agent | 固定标识，带联系方式 |
| 超时与重试 | 8s 超时，失败重试 2 次，单页失败不影响整批 |
| 落地 | 解析 `<table>`，写 `pages` / `products` 两张表 |

## 运行

```
python crawler.py --base http://127.0.0.1:8000 --pages 3
```

默认抓本机测试站，不访问外部站点。本机起过一个带 `robots.txt` 的静态站验证：抓 2 页 5 条数据，`/private/` 被拦截。测试库 `crawler.db` 已加入 `.gitignore`。

## 局限

- 单线程，无去重队列，不支持增量续爬。
- 只处理表格结构，不解析 JS 渲染内容。
