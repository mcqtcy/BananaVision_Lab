package banana.api;

import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.time.Duration;

/**
 * 把 /predict 转发给现有的 Python 推理服务（FastAPI + ONNX）。
 * 这样不用在 Java 里重新实现推理：模型和预处理只在 Python 那一份，Java 负责对外接口与日志统计。
 */
public final class Proxy {

    private static final HttpClient CLIENT = HttpClient.newBuilder()
            .connectTimeout(Duration.ofSeconds(3))
            .build();

    private Proxy() {}

    /** 转发结果：状态码 + 响应体（出错时也是合法的 JSON 错误体） */
    public record Resp(int code, String body) {}

    /** 后端活着吗——给 /health 用，超时短一点，不要拖慢健康检查 */
    public static boolean alive(String base) {
        try {
            HttpRequest req = HttpRequest.newBuilder(URI.create(base + "/health"))
                    .timeout(Duration.ofSeconds(2))
                    .GET()
                    .build();
            HttpResponse<Void> resp = CLIENT.send(req, HttpResponse.BodyHandlers.discarding());
            return resp.statusCode() < 500;
        } catch (Exception e) {
            return false;
        }
    }

    /** 把请求体原样 POST 给 Python 服务的 /predict */
    public static Resp predict(String base, byte[] payload, String contentType) {
        try {
            HttpRequest req = HttpRequest.newBuilder(URI.create(base + "/predict"))
                    .timeout(Duration.ofSeconds(10))
                    .header("Content-Type", contentType == null ? "application/octet-stream" : contentType)
                    .POST(HttpRequest.BodyPublishers.ofByteArray(payload))
                    .build();
            HttpResponse<String> resp = CLIENT.send(req, HttpResponse.BodyHandlers.ofString());
            return new Resp(resp.statusCode(), resp.body());
        } catch (java.net.ConnectException e) {
            return new Resp(503, Json.err("python backend not reachable: " + base));
        } catch (java.net.http.HttpTimeoutException e) {
            return new Resp(504, Json.err("python backend timeout"));
        } catch (Exception e) {
            return new Resp(502, Json.err("proxy error: " + e.getClass().getSimpleName()));
        }
    }
}
