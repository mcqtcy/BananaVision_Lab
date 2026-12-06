package banana.api;

import java.util.ArrayDeque;
import java.util.Deque;
import java.util.concurrent.atomic.AtomicLong;

/**
 * 请求统计：总次数、平均耗时、最近 10 条记录。
 * 用 AtomicLong 是因为 HttpServer 是多线程处理的，统计要线程安全。
 */
public final class Stats {

    private final AtomicLong total = new AtomicLong();
    private final AtomicLong totalMs = new AtomicLong();
    private final AtomicLong errors = new AtomicLong();
    private final Deque<String> recent = new ArrayDeque<>();

    public void record(String path, int code, long ms) {
        total.incrementAndGet();
        totalMs.addAndGet(ms);
        if (code >= 400) {
            errors.incrementAndGet();
        }
        String item = Json.obj(
                "path", Json.str(path),
                "code", String.valueOf(code),
                "ms", String.valueOf(ms));
        synchronized (recent) {
            recent.addFirst(item);
            while (recent.size() > 10) {
                recent.removeLast();
            }
        }
    }

    public String toJson() {
        long n = total.get();
        long avg = n == 0 ? 0 : totalMs.get() / n;
        String recentJson;
        synchronized (recent) {
            recentJson = String.join(",", recent);
        }
        return "{" +
                "\"total\":" + n + "," +
                "\"errors\":" + errors.get() + "," +
                "\"avg_ms\":" + avg + "," +
                "\"recent\":[" + recentJson + "]" +
                "}";
    }
}
