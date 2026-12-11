# -*- coding: utf-8 -*-
"""
公开数据采集（只用标准库）。

实现要点：
  1. 先读 robots.txt，只抓允许的路径；
  2. 请求间隔 0.6s；
  3. 固定 User-Agent，带联系方式；
  4. 超时 + 重试 + 单页异常隔离；
  5. 解析表格结果写入 SQLite（可接数仓 DWD 层）。

默认抓本机测试站（http://127.0.0.1:8000）。
用法:
    python crawler.py                       # 抓默认地址，存 crawler.db
    python crawler.py --base http://127.0.0.1:8000 --pages 3
"""
import argparse
import re
import sqlite3
import sys
import time
import urllib.error
import urllib.robotparser
import urllib.request
from html.parser import HTMLParser

USER_AGENT = "JiangHX-CourseCrawler/1.0 (+contact: 19845290798)"
TIMEOUT = 8
RETRY = 2
DELAY = 0.6  # 每次请求间隔，秒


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


def fetch(url):
    """带重试的 GET。失败返回 None，不抛异常炸掉整批任务。"""
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    for attempt in range(1, RETRY + 1):
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
                charset = resp.headers.get_content_charset() or "utf-8"
                return resp.read().decode(charset, errors="replace")
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            print(f"  [retry {attempt}/{RETRY}] {url} -> {e}")
            time.sleep(DELAY * attempt)
    return None


def allowed(robots, url, ua):
    """robots.txt 允许才抓；没有 robots 文件时按允许处理（这是最宽松的合法假设）。"""
    if robots is None:
        return True
    return robots.can_fetch(ua, url)


def crawl(base, pages):
    print(f"[1] 读 robots.txt: {base}/robots.txt")
    robots = None
    rp_url = base.rstrip("/") + "/robots.txt"
    rp = urllib.robotparser.RobotFileParser()
    rp.set_url(rp_url)
    try:
        rp.read()
        robots = rp
        print(f"    robots 读取成功，Crawl-delay={rp.crawl_delay(USER_AGENT)}")
    except Exception as e:
        print(f"    robots 读取失败（{e}），按无限制处理，但本 demo 仍限速 {DELAY}s")

    conn = sqlite3.connect("crawler.db")
    conn.execute("DROP TABLE IF EXISTS pages")
    conn.execute("""CREATE TABLE pages(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        url TEXT, title TEXT, links INTEGER, rows INTEGER, fetched_at TEXT)""")
    conn.execute("DROP TABLE IF EXISTS products")
    conn.execute("""CREATE TABLE products(
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        page_url TEXT, name TEXT, price TEXT, stock TEXT)""")

    seen, queue = set(), [base.rstrip("/") + "/"]
    ok = 0
    while queue and ok < pages:
        url = queue.pop(0)
        if url in seen:
            continue
        seen.add(url)

        if not allowed(robots, url, USER_AGENT):
            print(f"    [skip] robots 不允许: {url}")
            continue

        print(f"[2] 抓取 {url}")
        html = fetch(url)
        time.sleep(DELAY)          # 每次请求后都等，礼貌限速
        if html is None:
            print("    跳过（多次重试失败）")
            continue

        p = PageParser()
        p.feed(html)
        ok += 1
        conn.execute(
            "INSERT INTO pages(url,title,links,rows,fetched_at) VALUES(?,?,?,?,?)",
            (url, p.title.strip(), len(p.links), len(p.rows), time.strftime("%Y-%m-%d %H:%M:%S")),
        )
        # 抓到的表格数据落成"商品"结构化表（示例：第 1 列名、第 2 列价格、第 3 列库存）
        for row in p.rows:
            if len(row) >= 3 and not re.match(r"^(名称|name)$", row[0], re.I):
                conn.execute(
                    "INSERT INTO products(page_url,name,price,stock) VALUES(?,?,?,?)",
                    (url, row[0], row[1], row[2]),
                )
        # 把站内链接加入队列（同源、去重）
        for href in p.links:
            if href.startswith("/"):
                nxt = base.rstrip("/") + href
                if nxt not in seen:
                    queue.append(nxt)

    conn.commit()
    n_pages = conn.execute("SELECT COUNT(*) FROM pages").fetchone()[0]
    n_prod = conn.execute("SELECT COUNT(*) FROM products").fetchone()[0]
    print(f"[3] 完成：pages={n_pages}，products={n_prod}，库=crawler.db")
    conn.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8000")
    ap.add_argument("--pages", type=int, default=5)
    args = ap.parse_args()
    crawl(args.base, args.pages)


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    main()
