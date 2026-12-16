# -*- coding: utf-8 -*-
"""爬虫去重 / 增量 / 退避 / 断点续爬的 pytest 单测（纯标准库，不访问外网）。

用线程起一个本机静态站当夹具：自带 robots.txt、表格页、重复行页面和被禁目录。
"""
import importlib.util
import socket
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

CRAWLER_PATH = Path(__file__).resolve().parents[2] / "分析" / "爬虫" / "crawler.py"
spec = importlib.util.spec_from_file_location("banana_crawler", CRAWLER_PATH)
crawler = importlib.util.module_from_spec(spec)
sys.modules["banana_crawler"] = crawler
spec.loader.exec_module(crawler)


ROBOTS = "User-agent: *\nDisallow: /private/\n"

PAGE1 = """<html><head><title>目录页</title></head><body>
<a href="/page2">第二页</a>
<table>
<tr><th>名称</th><th>价格</th><th>库存</th></tr>
<tr><td>香蕉</td><td>3.50</td><td>12</td></tr>
<tr><td>香蕉</td><td>3.50</td><td>12</td></tr>
</table></body></html>"""

PAGE2 = """<html><head><title>第二页</title></head><body>
<a href="/private/secret">不该被抓</a>
<table>
<tr><th>名称</th><th>价格</th><th>库存</th></tr>
<tr><td>苹果</td><td>5.00</td><td>3</td></tr>
</table></body></html>"""

SECRET = "<html><head><title>secret</title></head><body><table><tr><td>x</td><td>1</td><td>1</td></tr></table></body></html>"


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, body, ctype="text/html; charset=utf-8", status=200, last_modified=None):
        data = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        if last_modified:
            self.send_header("Last-Modified", last_modified)
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        path = self.path.split("?")[0]
        ims = self.headers.get("If-Modified-Since")
        if ims:
            # 条件请求：Last-Modified 没变就回 304（增量抓取的核心机制）
            lm = "Wed, 16 Dec 2026 00:00:00 GMT"
            if lm == ims:
                self.send_response(304)
                self.send_header("Last-Modified", lm)
                self.end_headers()
                return
        if path == "/robots.txt":
            self._send(ROBOTS, "text/plain; charset=utf-8")
        elif path in ("/", "/index.html"):
            self._send(PAGE1, last_modified="Wed, 16 Dec 2026 00:00:00 GMT")
        elif path == "/page2":
            self._send(PAGE2, last_modified="Wed, 16 Dec 2026 00:00:00 GMT")
        elif path.startswith("/private"):
            self._send(SECRET)
        else:
            self._send("<html><body>404</body></html>", status=404)


@pytest.fixture(scope="module")
def site():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    yield "http://127.0.0.1:%d" % srv.server_address[1]
    srv.shutdown()


def _run(site, tmp_path, **kw):
    db = str(tmp_path / "crawler.db")
    kw.setdefault("pages", 10)
    kw.setdefault("delay", 0)
    return crawler.crawl(site, db_path=db, **kw), db


def test_robots_disallow_is_skipped(site, tmp_path):
    stats, db = _run(site, tmp_path)
    assert stats["pages_skipped_robots"] >= 1
    import sqlite3
    con = sqlite3.connect(db)
    urls = [r[0] for r in con.execute("SELECT url FROM pages").fetchall()]
    con.close()
    assert not any("/private" in u for u in urls)


def test_duplicate_rows_are_deduped(site, tmp_path):
    stats, db = _run(site, tmp_path)
    # PAGE1 里两行内容完全相同，products 只应落 1 条（香蕉）+ PAGE2 的 1 条（苹果）
    assert stats["products_new"] == 2
    assert stats["products_dup"] == 1


def test_second_run_updates_instead_of_duplicating(site, tmp_path):
    _run(site, tmp_path)
    stats2, db = _run(site, tmp_path)
    assert stats2["pages_new"] == 0
    assert stats2["pages_updated"] >= 1
    assert stats2["products_dup"] >= 1          # 重复行被唯一索引挡住


def test_since_skips_fresh_pages(site, tmp_path):
    # 水位线给过去时间：这些页面"上次抓取时间"在水位线之后，属于新鲜，跳过不重抓
    _run(site, tmp_path)
    stats, db = _run(site, tmp_path, since="2000-01-01 00:00:00")
    assert stats["pages_skipped_fresh"] >= 1
    assert stats["pages_new"] == 0


def test_since_with_conditional_get_gets_304(site, tmp_path):
    # 水位线给未来时间：全部需要重抓，但因为带了 If-Modified-Since，服务端回 304，不重复解析
    _run(site, tmp_path)
    future = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(time.time() + 3600))
    stats, db = _run(site, tmp_path, since=future)
    assert stats["pages_unchanged"] >= 1
    assert stats["products_new"] == 0


def test_resume_keeps_pending_queue(site, tmp_path):
    stats, db = _run(site, tmp_path, pages=1, max_depth=2)
    import sqlite3
    con = sqlite3.connect(db)
    pending = con.execute("SELECT COUNT(*) FROM crawl_queue WHERE state='pending'").fetchone()[0]
    con.close()
    # 只抓 1 页就停，队列里应当还留着待抓的 URL
    assert pending >= 1
    stats2, _ = _run(site, tmp_path, pages=10, resume=True, max_depth=2)
    assert stats2["pages_new"] >= 1


def test_backoff_grows_between_retries(monkeypatch):
    sleeps = []
    monkeypatch.setattr(crawler.time, "sleep", lambda s: sleeps.append(s))

    def boom(*a, **kw):
        raise crawler.urllib.error.URLError("boom")

    monkeypatch.setattr(crawler.urllib.request, "urlopen", boom)
    res = crawler.fetch("http://127.0.0.1:1/x")
    assert res["status"] is None
    # 两次重试之间的等待应递增：0.6 → 1.2
    assert len(sleeps) == 2
    assert sleeps[1] > sleeps[0]


def test_row_hash_changes_with_content():
    assert crawler._row_hash(["a", "b"]) != crawler._row_hash(["a", "c"])
    assert crawler._row_hash(["a", "b"]) == crawler._row_hash(["a", "b"])


def test_allowed_respects_robots():
    import urllib.robotparser
    rp = urllib.robotparser.RobotFileParser()
    rp.parse(["User-agent: *", "Disallow: /private/"])
    assert crawler.allowed(rp, "http://x/private/a", crawler.USER_AGENT) is False
    assert crawler.allowed(rp, "http://x/open", crawler.USER_AGENT) is True
    assert crawler.allowed(None, "http://x/anything", crawler.USER_AGENT) is True
