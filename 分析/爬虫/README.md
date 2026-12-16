# 公开数据采集（爬虫）

用 Python 标准库（`urllib` + `html.parser`）抓公开网页表格，存 SQLite。无第三方依赖。

## 实现

| 项 | 做法 |
|---|---|
| robots.txt | 抓取前解析，`Disallow` 的路径跳过；代码里不硬编码任何黑名单，准入只看 robots |
| 请求间隔 | 0.6s（`--delay` 可调） |
| User-Agent | 固定标识，带联系方式 |
| 超时与重试 | 8s 超时，失败最多重试 3 次，**指数退避 0.6s → 1.2s → 2.4s（封顶 8s）** |
| 落地 | 解析 `<table>`，写 `pages` / `products` 两张表 |
| **去重** | `pages.url` 唯一索引（同一 URL 只留一条，重抓时更新）；`products` 用行内容 sha1 指纹 + `UNIQUE(page_url,row_hash)`，同一行不重复入库 |
| **增量** | `--since` 水位线：上次抓取时间在水位线之后的页面视为新鲜直接跳过；需要重抓时带 `If-Modified-Since` 条件请求，服务端回 304 就不重复解析 |
| **断点续爬** | 待抓队列落 `crawl_queue` 表，`--resume` 从未完成的 URL 接着跑；`--pages` 用完时队列原样留着 |
| 单页隔离 | 一页失败只记 `pages_failed`，不影响整批 |

## 运行

先起本机测试站（仓库里带了一个，`demo_site.py`，纯标准库）：

```bash
python demo_site.py                     # 起在 127.0.0.1:8000
python crawler.py --base http://127.0.0.1:8000 --pages 5
```

常用参数：

| 参数 | 作用 |
|---|---|
| `--base` | 目标站点，默认 http://127.0.0.1:8000 |
| `--pages` | 本次最多抓多少页 |
| `--db` | 库文件路径，默认 crawler.db |
| `--since` | 增量水位线（"YYYY-MM-DD HH:MM:SS"） |
| `--resume` | 断点续爬，接着跑队列里未完成的 URL |
| `--reset` | 清库重抓 |
| `--delay` | 请求间隔秒数，默认 0.6 |
| `--max-depth` | 站内链接最大深度，默认 2 |

## 实测（对着仓库自带的测试站跑的）

| 场景 | 实测结果 |
|---|---|
| 首次抓取 | `pages_new=2`、`products_new=3`、重复行被去重 `products_dup=1`、`/private/` 被 robots 拦截 `pages_skipped_robots=1` |
| 再次抓取 | `pages_new=0`、`pages_updated=2`、`products_dup=4` —— 库里仍是 3 条，没有重复膨胀 |
| 增量（水位线=过去时间） | `pages_skipped_fresh=1`，已抓过的页面直接跳过，不发请求 |
| 增量（水位线=未来时间） | 带 `If-Modified-Since`，服务端回 `304` → `pages_unchanged=1`，不重复解析入库 |
| 断点续爬 | `--pages 1` 抓完队列仍有待抓项，`--resume` 接着跑完 |

对应单测：`tests/pytest/test_crawler.py`（9 条，含 robots 拦截、去重、增量跳过、304、断点续爬、退避递增）。

## 边界（别夸大）

- 只处理表格结构，不解析 JS 渲染内容；不处理登录态、分页参数、POST 接口。
- 单线程，没有线程池；去重靠数据库唯一索引而不是内存队列。
- 增量依赖服务端支持 `Last-Modified`；服务端不给这个头时，退化成"按上次抓取时间跳过"。
- 不做 IP 轮换、验证码处理、不对抗反爬——这是合规采集，不是绕过的爬虫。
- 演示站只在本机，不访问任何外部站点。
