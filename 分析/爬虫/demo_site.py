# -*- coding: utf-8 -*-
"""爬虫演示用的本机静态站（纯标准库）。

为什么需要它： crawler.py 默认抓 http://127.0.0.1:8000，但站点本身必须存在，
才能验证 robots.txt 拦截、重复行去重、增量跳过、断点续爬这几件事。

    python demo_site.py            # 起在 127.0.0.1:8000
    python demo_site.py --port 8123

站点包含：
    /                 目录页：表格含 2 行完全相同的数据 + 指向 /page2 的链接
    /page2            表格页：1 行数据 + 指向 /private/secret 的链接
    /private/secret   robots.txt 禁止抓取的目录
    /robots.txt       User-agent: * / Disallow: /private/
"""
import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROBOTS = "User-agent: *\nDisallow: /private/\n"

PAGE1 = """<!doctype html><html><head><meta charset="utf-8"><title>公开数据目录</title></head><body>
<h1>公开数据目录</h1>
<a href="/page2">第二页</a>
<table>
<tr><th>名称</th><th>价格</th><th>库存</th></tr>
<tr><td>香蕉</td><td>3.50</td><td>12</td></tr>
<tr><td>香蕉</td><td>3.50</td><td>12</td></tr>
<tr><td>苹果</td><td>5.00</td><td>3</td></tr>
</table>
</body></html>"""

PAGE2 = """<!doctype html><html><head><meta charset="utf-8"><title>公开数据第二页</title></head><body>
<a href="/private/secret">受限目录</a>
<table>
<tr><th>名称</th><th>价格</th><th>库存</th></tr>
<tr><td>橙子</td><td>4.20</td><td>8</td></tr>
</table>
</body></html>"""

SECRET = """<!doctype html><html><head><meta charset="utf-8"><title>受限</title></head><body>
<table><tr><td>不该被采集</td><td>1.00</td><td>1</td></tr></table></body></html>"""

LAST_MODIFIED = "Wed, 16 Dec 2026 00:00:00 GMT"


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        print("[site] " + (fmt % args))

    def _send(self, body, ctype="text/html; charset=utf-8", status=200):
        data = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        if ctype.startswith("text/html"):
            self.send_header("Last-Modified", LAST_MODIFIED)
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        path = self.path.split("?")[0]
        ims = self.headers.get("If-Modified-Since")
        if ims and ims == LAST_MODIFIED:
            # 内容没变：回 304，让爬虫的增量逻辑能验证
            self.send_response(304)
            self.send_header("Last-Modified", LAST_MODIFIED)
            self.end_headers()
            return
        if path == "/robots.txt":
            self._send(ROBOTS, "text/plain; charset=utf-8")
        elif path in ("/", "/index.html"):
            self._send(PAGE1)
        elif path == "/page2":
            self._send(PAGE2)
        elif path.startswith("/private"):
            self._send(SECRET)
        else:
            self._send("<html><body>not found</body></html>", status=404)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--host", default="127.0.0.1")
    args = ap.parse_args()
    srv = ThreadingHTTPServer((args.host, args.port), Handler)
    print("测试站已启动：http://%s:%d（Ctrl+C 停止）" % (args.host, args.port))
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止")


if __name__ == "__main__":
    main()
