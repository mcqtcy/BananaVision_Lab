# Serve_API_Java — 推理接口的 Java 实现

用 JDK 自带的 `com.sun.net.httpserver` 与 `java.net.http.HttpClient` 实现的 HTTP 服务，不含任何第三方依赖（无 Spring、无 Gson），`javac` 编译后即可运行。

本服务不加载模型：`/predict` 将请求体转发给推理后端，由后端返回结果；本服务负责接口、转发、请求日志与统计。与 `Serve_API`（Python）互不引用，只通过 HTTP 交互。

## 接口

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/health` | 服务状态、Java 版本、推理后端是否可达 |
| POST | `/predict` | 请求体为图片字节流，转发至后端 `/predict`，原样返回结果 |
| GET | `/stats` | 累计请求数、错误数、平均耗时、最近 10 条记录 |
| 其他 | * | 404，JSON 格式错误体 |

## 构建与运行

需要 JDK 17 及以上（开发环境为 21）。

```bash
javac -encoding UTF-8 -d out src/banana/api/*.java
java -cp out banana.api.Main
```

或双击 `build+start.bat`（编译并启动），`start.bat` 仅启动已编译的服务。

默认端口 8081。

## 配置

| 环境变量 | 默认值 | 说明 |
|---|---|---|
| `PY_API` | `http://127.0.0.1:8000` | 推理后端地址 |

```bat
set PY_API=http://127.0.0.1:9000
```

## 错误处理

| 情况 | 状态码 | 响应 |
|---|---|---|
| 请求体为空 | 400 | `{"ok":false,"error":"empty body"}` |
| 请求体超过 10MB | 413 | `{"ok":false,"error":"body too large: ..."}` |
| `/predict` 使用非 POST | 405 | `{"ok":false,"error":"use POST"}` |
| 后端连接失败 | 503 | `{"ok":false,"error":"python backend not reachable: ..."}` |
| 后端超时（10s） | 504 | `{"ok":false,"error":"python backend timeout"}` |
| 其他转发异常 | 502 | `{"ok":false,"error":"proxy error: ..."}` |

## 日志与统计

每条请求追加一行到 `logs/requests.csv`：

```
time,method,path,status,ms
2026-12-06 16:52:36,POST,/predict,200,13
2026-12-06 16:52:49,POST,/predict,503,5
```

`/stats` 返回内存中的累计统计（进程重启后归零）。

## 验证记录

后端可用时：

```
GET  /health   -> {"status":"ok","java":"21.0.8","python":"up","python_api":"http://127.0.0.1:8000"}
POST /predict  -> 后端返回的结果原样透传
```

后端关闭后：

```
POST /predict  -> 503 {"ok":false,"error":"python backend not reachable: http://127.0.0.1:8000"}
GET  /health   -> "python":"down"
```

## 代码结构

```
Serve_API_Java/
├── src/banana/api/
│   ├── Main.java      # 路由、请求读取、响应输出、CSV 日志
│   ├── Proxy.java     # 转发：超时、连接失败、其他异常分别处理
│   ├── Stats.java     # 线程安全统计（AtomicLong + 最近 10 条）
│   └── Json.java      # JSON 字符串转义与拼装
├── build+start.bat
├── start.bat
└── README.md
```

## 设计取舍

**不使用 Spring Boot**：该服务只需路由、转发、日志、统计四项能力，JDK 自带组件可以覆盖；`javac` 一次编译即可运行，启动时间短，部署时无需解析依赖。若后续需要鉴权、连接池、配置中心与监控接入，再迁移至 Spring Boot 更合适——当前规模下引入框架的收益不足以抵消构建与启动开销。

**Java 侧不重复实现推理**：模型预处理与 ONNX 推理只在 Python 服务中维护一份，避免两套实现产生数值差异；Java 侧承担接口层职责。

## 局限

- 单机、无鉴权、无 HTTPS，仅适用于内网或本地演示；
- 统计保存在内存，不做持久化；
- 无线程池调优与限流，并发压力会直接传导至推理后端。
