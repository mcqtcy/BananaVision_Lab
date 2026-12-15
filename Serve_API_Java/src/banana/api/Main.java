package banana.api;

import com.sun.net.httpserver.HttpExchange;
import com.sun.net.httpserver.HttpServer;

import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.InetSocketAddress;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.nio.file.StandardOpenOption;
import java.time.LocalDateTime;
import java.time.format.DateTimeFormatter;
import java.util.concurrent.Executors;

/**
 * 推理接口服务（纯 JDK 21，零第三方依赖）
 *
 * 接口：
 *   GET  /health   服务状态 + Python 后端是否在线
 *   POST /predict  图片字节直接 POST 过来，转发给 Python 的 /predict
 *   GET  /stats    总请求数、错误数、平均耗时、最近 10 条
 *
 * 为什么不用 Spring Boot：本机没装 Maven，拉 Spring Boot 依赖要下载几十个 jar。
 * 用 JDK 自带的 com.sun.net.httpserver 一样能做完整的 HTTP 服务，而且启动只要 1 秒。
 *
 * 启动：javac -encoding UTF-8 -d out src/banana/api/*.java && java -cp out banana.api.Main
 */
public final class Main {

    static final int PORT = 8081;
    /** Python 后端地址，可用环境变量 PY_API 覆盖 */
    static final String PY_API = System.getenv().getOrDefault("PY_API", "http://127.0.0.1:8000");
    static final int MAX_BODY = 10 * 1024 * 1024; // 10MB，图片足够了

    static final Stats STATS = new Stats();
    static final Path LOG_DIR = Paths.get("logs");
    static final Path LOG_FILE = LOG_DIR.resolve("requests.csv");
    static final DateTimeFormatter TS = DateTimeFormatter.ofPattern("yyyy-MM-dd HH:mm:ss");

    /** 后端存活探测结果缓存 3 秒：避免每次 /health 都同步等一次网络往返（实测首屏 334ms） */
    static volatile boolean aliveCache = false;
    static volatile long aliveAt = 0L;

    public static void main(String[] args) throws IOException {
        Files.createDirectories(LOG_DIR);
        if (!Files.exists(LOG_FILE)) {
            Files.writeString(LOG_FILE, "time,method,path,status,ms\n", StandardCharsets.UTF_8);
        }

        HttpServer server = HttpServer.create(new InetSocketAddress(PORT), 0);
        server.createContext("/", Main::route);
        server.setExecutor(Executors.newFixedThreadPool(4));
        server.start();

        System.out.println("[banana-api] listening  http://127.0.0.1:" + PORT);
        System.out.println("[banana-api] python    " + PY_API);
        System.out.println("[banana-api] log       " + LOG_FILE.toAbsolutePath());
    }

    static void route(HttpExchange ex) {
        long t0 = System.currentTimeMillis();
        String path = ex.getRequestURI().getPath();
        int code;
        String body;

        try {
            switch (path) {
                case "/health" -> {
                    code = 200;
                    body = Json.obj(
                            "status", Json.str("ok"),
                            "java", Json.str(System.getProperty("java.version")),
                            "python", Json.str(backendAlive() ? "up" : "down"),
                            "python_api", Json.str(PY_API));
                }
                case "/predict" -> {
                    if (!"POST".equalsIgnoreCase(ex.getRequestMethod())) {
                        code = 405;
                        body = Json.err("use POST");
                        break;
                    }
                    // 先看 Content-Length，超限直接拒，不要先把 10MB+ 读进内存
                    String cl = ex.getRequestHeaders().getFirst("Content-Length");
                    if (cl != null) {
                        try {
                            if (Long.parseLong(cl) > MAX_BODY) {
                                code = 413;
                                body = Json.err("body too large: " + cl + " bytes");
                                break;
                            }
                        } catch (NumberFormatException ignored) {
                        }
                    }
                    byte[] payload = readBody(ex);
                    if (payload.length == 0) {
                        code = 400;
                        body = Json.err("empty body");
                        break;
                    }
                    if (payload.length > MAX_BODY) {
                        code = 413;
                        body = Json.err("body too large: " + payload.length + " bytes");
                        break;
                    }
                    String ct = ex.getRequestHeaders().getFirst("Content-Type");
                    if (!isAllowedContentType(ct)) {
                        code = 415;
                        body = Json.err("unsupported content-type: " + (ct == null ? "missing" : ct));
                        break;
                    }
                    Proxy.Resp r = Proxy.predict(PY_API, payload, ct);
                    code = r.code();
                    body = r.body();
                }
                case "/stats" -> {
                    code = 200;
                    body = STATS.toJson();
                }
                default -> {
                    code = 404;
                    body = Json.err("not found: " + path);
                }
            }
        } catch (Exception e) {
            code = 500;
            body = Json.err(e.getClass().getSimpleName() + ": " + e.getMessage());
        }

        long ms = System.currentTimeMillis() - t0;
        send(ex, code, body);
        STATS.record(path, code, ms);
        log(ex.getRequestMethod(), path, code, ms);
        ex.close();
    }

    static boolean isAllowedContentType(String ct) {
        if (ct == null || ct.isBlank()) {
            return false;
        }
        String mime = ct.split(";")[0].trim().toLowerCase();
        return mime.startsWith("image/") || mime.equals("application/octet-stream");
    }

    static byte[] readBody(HttpExchange ex) throws IOException {        try (InputStream in = ex.getRequestBody()) {
            return in.readAllBytes();
        }
    }

    /** 3 秒内复用上次探测结果；超过 3 秒才真的去问后端 */
    static boolean backendAlive() {
        long now = System.currentTimeMillis();
        if (now - aliveAt < 3000) {
            return aliveCache;
        }
        aliveCache = Proxy.alive(PY_API);
        aliveAt = now;
        return aliveCache;
    }

    static void send(HttpExchange ex, int code, String body) {
        try {
            byte[] bytes = (body == null ? "" : body).getBytes(StandardCharsets.UTF_8);
            ex.getResponseHeaders().set("Content-Type", "application/json; charset=utf-8");
            ex.sendResponseHeaders(code, bytes.length);
            try (OutputStream out = ex.getResponseBody()) {
                out.write(bytes);
            }
        } catch (IOException ignored) {
            // 客户端提前断开时写不进去，忽略即可，统计里已经记录了
        }
    }

    /** 每条请求追加一行 CSV，方便事后统计，也便于演示"请求日志"这件事 */
    static synchronized void log(String method, String path, int code, long ms) {
        String line = LocalDateTime.now().format(TS) + "," + method + "," + path + "," + code + "," + ms + "\n";
        try {
            Files.writeString(LOG_FILE, line, StandardCharsets.UTF_8, StandardOpenOption.APPEND);
        } catch (IOException ignored) {
        }
    }
}
