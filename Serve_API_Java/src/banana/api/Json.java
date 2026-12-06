package banana.api;

/**
 * 极小的 JSON 拼装工具。
 * 不引第三方库（Gson/Jackson 都要额外 jar），服务里只需要拼几个字段，手写够了。
 */
public final class Json {

    private Json() {}

    /** 把字符串转义成合法的 JSON 字符串字面量（含引号） */
    public static String str(String s) {
        if (s == null) {
            return "null";
        }
        StringBuilder sb = new StringBuilder(s.length() + 16);
        sb.append('"');
        for (int i = 0; i < s.length(); i++) {
            char c = s.charAt(i);
            switch (c) {
                case '"' -> sb.append("\\\"");
                case '\\' -> sb.append("\\\\");
                case '\n' -> sb.append("\\n");
                case '\r' -> sb.append("\\r");
                case '\t' -> sb.append("\\t");
                default -> {
                    if (c < 0x20) {
                        sb.append(String.format("\\u%04x", (int) c));
                    } else {
                        sb.append(c);
                    }
                }
            }
        }
        return sb.append('"').toString();
    }

    /** 统一的错误返回体 */
    public static String err(String message) {
        return "{\"ok\":false,\"error\":" + str(message) + "}";
    }

    /** key-value 拼成对象，kv 必须是偶数个：key1, value1, key2, value2 ... */
    public static String obj(String... kv) {
        StringBuilder sb = new StringBuilder("{");
        for (int i = 0; i + 1 < kv.length; i += 2) {
            if (i > 0) {
                sb.append(',');
            }
            sb.append(str(kv[i])).append(':').append(kv[i + 1]);
        }
        return sb.append('}').toString();
    }
}
