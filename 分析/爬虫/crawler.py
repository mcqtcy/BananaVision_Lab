# -*- coding: utf-8 -*-
"""
公开数据采集（只用标准库，零第三方依赖）。

实现要点：
  1. 先读 robots.txt，只抓允许的路径；
  2. 请求间隔 0.6s；固定 User-Agent（带联系方式）；8s 超时；
  3. 失败重试用指数退避（0.6s → 1.2s → 2.4s，封顶 8s），单页失败不影响整批；
  4. SQLite 唯一索引去重：同一 URL 只保留一条记录（刷新时更新），同一行内容不重复入库；
  5. 增量：--since 只重抓"过期"页面，并用 If-Modified-Since 发条件请求，304 不重复解析；
  6. 断点续爬：--resume 从 crawl_queue 表接着跑未完成的 URL；
  7. 解析 <table> 结果写入 SQLite（pages / products），可接数仓 DWD 层。

默认抓本机测试站（http://127.0.0.1:8000），不访问外部站点。
用法:
    python crawler.py                                   # 抓默认地址，存 crawler.db
    python crawler.py --base http://127.0.0.1:8000 --pages 3
    python crawler.py --since 2026-12-01                # 增量：只重抓过期页面
    python crawler.py --resume                          # 断点续爬
    python crawler.py --reset                           # 清库重抓
    python crawler.py --db D:/tmp/crawl.db              # 指定库路径
"""
import argparse
import hashlib
import re
import sqlite3
import sys
import time
import urllib.error
import urllib.robotparser
import urllib.request
from html.parser import HTMLParser

USER_AGENT = "JiangHX-CourseCrawler/1.0 (+contact: https://github.com/mcqtcy)"
TIMEOUT = 8
RETRY = 3
DELAY = 0.6          # 基础请求间隔，秒
MAX_BACKOFF = 8.0    # 退避封顶，秒
SCHEMA_VERSION = 2


class PageParser(HTMLParser):
    """从页面里抽标题、表格行、链接。只做纯字段提取，不做渲染。"""

    def __init__(self):
        super().__init__()
        self.title = ""
        self._in_title = False
        self.links = []
        self.rows = []          # 表格里的数据行（list[list[str]]）
        self._in_td = False
        self._cur_row = []
        self._cur_cell = ""

    def handle_starttag(self, tag, attrs):
        if tag == "title":
            self._in_title = True
        elif tag == "a":
            href = dict(attrs).get("href", "").strip()
            if href:
                self.links.append(href)
        elif tag == "tr":
            self._cur_row = []
        elif tag in ("td", "th"):
            self._in_td = True
            self._cur_cell = ""

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False
        elif tag in ("td", "th"):
            self._in_td = False
            self._cur_row.append(self._cur_cell.strip())
        elif tag == "tr" and self._cur_row:
            self.rows.append(self._cur_row)
            self._cur_row = []

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        if self._in_td:
            self._cur_cell += data


def _now():
    return time.strftime("%Y-%m-%d %H:%M:%S")


def _row_hash(row):
    """同一行内容算一个指纹：用于唯一索引去重，内容变了指纹就变（等于新增一行）。"""
    return hashlib.sha1("\x1f".join(row).encode("utf-8")).hexdigest()


def fetch(url, if_modified_since=None):
    """带指数退避重试的 GET。

    返回 {"status": 200|304|None, "body": str|None, "last_modified": str|None}：
    200 表示拿到新内容，304 表示服务端说没变（条件请求命中），None 表示多次重试仍失败。
    """
    headers = {"User-Agent": USER_AGENT}
    if if_modified_since:
        headers["If-Modified-Since"] = if_modified_since
    last_err = None
    for attempt in range(1, RETRY + 1):
        try:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
                charset = resp.headers.get_content_charset() or "utf-8"
                body = resp.read().decode(charset, errors="replace")
                return {"status": 200, "body": body,
                        "last_modified": resp.headers.get("Last-Modified")}
        except urllib.error.HTTPError as e:
            if e.code == 304:
                # 条件请求命中：内容没变，不用重新解析，只更新 last_seen
                return {"status": 304, "body": None, "last_modified": if_modified_since}
            last_err = e
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            last_err = e
        if attempt < RETRY:
            backoff = min(DELAY * (2 ** (attempt - 1)), MAX_BACKOFF)
            print(f"  [retry {attempt}/{RETRY}] {url} -> {last_err}，{backoff:.1f}s 后重试")
            time.sleep(backoff)
    print(f"  [fail] {url} -> {last_err}")
    return {"status": None, "body": None, "last_modified": None}


def allowed(robots, url, ua):
    """robots.txt 允许才抓；没有 robots 文件时按允许处理（这是最宽松的合法假设）。"""
    if robots is None:
        return True
    return robots.can_fetch(ua, url)


def open_db(db_path, reset=False):
    conn = sqlite3.connect(db_path)
    if reset:
        for t in ("pages", "products", "crawl_queue", "crawl_state"):
            conn.execute(f"DROP TABLE IF EXISTS {t}")
    conn.execute("""CREATE TABLE IF NOT EXISTS pages(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        url TEXT NOT NULL UNIQUE,
        title TEXT, links INTEGER, rows INTEGER,
        fetched_at TEXT, last_seen TEXT, last_modified TEXT, status INTEGER)""")
    conn.execute("""CREATE TABLE IF NOT EXISTS products(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        page_url TEXT NOT NULL,
        name TEXT, price TEXT, stock TEXT,
        row_hash TEXT NOT NULL,
        UNIQUE(page_url, row_hash))""")
    # 断点续爬用的待抓队列：url 唯一，state ∈ pending/done/skipped/failed
    conn.execute("""CREATE TABLE IF NOT EXISTS crawl_queue(
        url TEXT PRIMARY KEY,
        depth INTEGER DEFAULT 0,
        state TEXT DEFAULT 'pending',
        enqueued_at TEXT,
        updated_at TEXT)""")
    conn.execute("""CREATE TABLE IF NOT EXISTS crawl_state(
        key TEXT PRIMARY KEY, value TEXT)""")
    conn.execute("INSERT OR REPLACE INTO crawl_state VALUES('schema_version', ?)", (str(SCHEMA_VERSION),))
    conn.commit()
    return conn


def enqueue(conn, url, depth):
    conn.execute(
        "INSERT OR IGNORE INTO crawl_queue(url,depth,state,enqueued_at,updated_at) VALUES(?,?,'pending',?,?)",
        (url, depth, _now(), _now()))


def set_state(conn, url, state):
    conn.execute("UPDATE crawl_queue SET state=?, updated_at=? WHERE url=?", (state, _now(), url))


def fetch_robots(base):
    rp_url = base.rstrip("/") + "/robots.txt"
    rp = urllib.robotparser.RobotFileParser()
    rp.set_url(rp_url)
    try:
        rp.read()
        print(f"[1] 读 robots.txt: {rp_url} 成功，Crawl-delay={rp.crawl_delay(USER_AGENT)}")
        return rp
    except Exception as e:
        print(f"[1] robots 读取失败（{e}），按无限制处理，但仍限速 {DELAY}s")
        return None


def crawl(base, pages, db_path="crawler.db", since=None, resume=False, reset=False,
          delay=DELAY, max_depth=2):
    """主流程。返回统计 dict，便于测试断言与流程化调用。"""
    robots = fetch_robots(base)
    conn = open_db(db_path, reset=reset)
    stats = {"pages_new": 0, "pages_updated": 0, "pages_unchanged": 0,
             "pages_skipped_robots": 0, "pages_skipped_fresh": 0, "pages_failed": 0,
             "products_new": 0, "products_dup": 0, "links_queued": 0}

    root = base.rstrip("/") + "/"
    if resume:
        pending = conn.execute(
            "SELECT url, depth FROM crawl_queue WHERE state='pending' ORDER BY depth, url").fetchall()
        print(f"[0] 断点续爬：队列里还有 {len(pending)} 条待抓")
    else:
        conn.execute("DELETE FROM crawl_queue WHERE state='done'")
        enqueue(conn, root, 0)
        pending = []

    processed = 0
    while True:
        if pending:
            url, depth = pending.pop(0)
        else:
            row = conn.execute(
                "SELECT url, depth FROM crawl_queue WHERE state='pending' ORDER BY depth, url LIMIT 1").fetchone()
            if row is None:
                break
            url, depth = row[0], row[1]
            conn.execute("DELETE FROM crawl_queue WHERE url=?", (url,))

        if processed >= pages:
            enqueue(conn, url, depth)
            break

        if not allowed(robots, url, USER_AGENT):
            print(f"    [skip] robots 不允许: {url}")
            set_state(conn, url, "skipped")
            stats["pages_skipped_robots"] += 1
            continue

        # 增量：since 之后抓过的页面默认视为新鲜，不再重抓
        prev = conn.execute(
            "SELECT last_seen, last_modified FROM pages WHERE url=?", (url,)).fetchone()
        if since and prev and prev[0] and prev[0] >= since:
            print(f"    [fresh] 增量跳过（{prev[0]} 抓过）: {url}")
            set_state(conn, url, "done")
            stats["pages_skipped_fresh"] += 1
            continue

        print(f"[2] 抓取 {url}")
        result = fetch(url, if_modified_since=prev[1] if (prev and since) else None)
        time.sleep(delay)          # 每次请求后都等，礼貌限速

        if result["status"] is None:
            set_state(conn, url, "failed")
            stats["pages_failed"] += 1
            continue
        processed += 1

        if result["status"] == 304:
            print("    [304] 内容未变，只更新 last_seen")
            conn.execute("UPDATE pages SET last_seen=?, status=304 WHERE url=?",
                         (_now(), url))
            set_state(conn, url, "done")
            stats["pages_unchanged"] += 1
            conn.commit()
            continue

        html = result["body"]
        p = PageParser()
        p.feed(html)
        exists = prev is not None
        if exists:
            conn.execute(
                """UPDATE pages SET title=?, links=?, rows=?, fetched_at=?, last_seen=?,
                          last_modified=?, status=200 WHERE url=?""",
                (p.title.strip(), len(p.links), len(p.rows), _now(), _now(),
                 result["last_modified"], url))
            stats["pages_updated"] += 1
        else:
            conn.execute(
                """INSERT INTO pages(url,title,links,rows,fetched_at,last_seen,last_modified,status)
                   VALUES(?,?,?,?,?,?,?,200)""",
                (url, p.title.strip(), len(p.links), len(p.rows), _now(), _now(),
                 result["last_modified"]))
            stats["pages_new"] += 1

        # 抓到的表格数据落成"商品"结构化表；同一行内容靠 row_hash 唯一索引去重
        for row in p.rows:
            if len(row) >= 3 and not re.match(r"^(名称|name)$", row[0], re.I):
                h = _row_hash(row)
                cur = conn.execute(
                    "INSERT OR IGNORE INTO products(page_url,name,price,stock,row_hash) VALUES(?,?,?,?,?)",
                    (url, row[0], row[1], row[2], h))
                if cur.rowcount:
                    stats["products_new"] += 1
                else:
                    stats["products_dup"] += 1

        # 把站内链接加入队列（同源、限深、去重）
        if depth < max_depth:
            for href in p.links:
                if href.startswith("/"):   # 不在这里硬编码黑名单，准入只看 robots.txt
                    nxt = base.rstrip("/") + href
                    enqueue(conn, nxt, depth + 1)
                    stats["links_queued"] += 1

        set_state(conn, url, "done")
        conn.commit()

    conn.commit()
    n_pages = conn.execute("SELECT COUNT(*) FROM pages").fetchone()[0]
    n_prod = conn.execute("SELECT COUNT(*) FROM products").fetchone()[0]
    n_pending = conn.execute("SELECT COUNT(*) FROM crawl_queue WHERE state='pending'").fetchone()[0]
    stats.update({"pages_total": n_pages, "products_total": n_prod, "queue_pending": n_pending})
    print("[3] 完成：" + "，".join(f"{k}={v}" for k, v in stats.items()) + f"，库={db_path}")
    conn.close()
    return stats


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8000")
    ap.add_argument("--pages", type=int, default=5)
    ap.add_argument("--db", default="crawler.db")
    ap.add_argument("--since", default=None, help="增量起点（YYYY-MM-DD HH:MM:SS），该时间后抓过的页面跳过")
    ap.add_argument("--resume", action="store_true", help="从 crawl_queue 里继续抓未完成的 URL")
    ap.add_argument("--reset", action="store_true", help="清库重抓")
    ap.add_argument("--delay", type=float, default=DELAY, help="请求间隔秒数")
    ap.add_argument("--max-depth", type=int, default=2)
    args = ap.parse_args()
    crawl(args.base, args.pages, db_path=args.db, since=args.since,
          resume=args.resume, reset=args.reset, delay=args.delay,
          max_depth=args.max_depth)


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    main()
