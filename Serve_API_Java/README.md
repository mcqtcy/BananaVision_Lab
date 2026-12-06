# Java 版推理接口（Serve_API_Java）

同一个模型，另外写了一个 Java 的对外服务。用的是 **JDK 21 自带的能力，没有引任何第三方 jar**。

## 为什么不用 Spring Boot

说实话：我这台机器上没装 Maven，用 Spring Boot 要拉几十个依赖包（还要下载）。而我要的功能——收 HTTP 请求、转发给 Python、记日志、统计——`com.sun.net.httpserver` + `java.net.http.HttpClient` 完全够用，启动不到 1 秒，`javac` 一行命令就编完。

**这不是说 Spring Boot 不好**，而是这个规模的服务用不上框架。真要上生产（鉴权、连接池、配置管理、监控），还是得 Spring Boot。这点我清楚。

## 接口

| 方法 | 路径 | 干什么 |
|---|---|---|
| GET | `/health` | 返回服务状态、Java 版本、Python 后端是否在线 |
| POST | `/predict` | 请求体直接放图片字节，转发给 Python 的 `/predict`，把结果原样返回 |
| GET | `/stats` | 总请求数、错误数、平均耗时、最近 10 条 |
| 其他 | * | 返回 404，JSON 格式 |

## 怎么跑

```bat
:: 编译并启动（需要 JDK 21）
build+start.bat
```

或者手动：

```bash
javac -encoding UTF-8 -d out src/banana/api/*.java
java -cp out banana.api.Main
```

Python 后端默认在 `http://127.0.0.1:8000`，要改就设环境变量：

```bat
set PY_API=http://127.0.0.1:9000
```

## 本机实测

```
GET  /health  -> {"status":"ok","java":"21.0.8","python":"up","python_api":"http://127.0.0.1:8000"}
POST /predict -> {"mock":true,"received_bytes":4,"boxes":[[0.5,0.5,0.3,0.4,0.92]]}   # 后端是本机假服务
POST /predict（空 body）  -> 400
GET  /predict             -> 405
GET  /nope                -> 404
后端关掉后再 POST /predict -> 503 {"ok":false,"error":"python backend not reachable: ..."}
GET  /health              -> "python":"down"
```

每条请求都会追加一行到 `logs/requests.csv`：

```
time,method,path,status,ms
2026-12-06 16:52:36,POST,/predict,200,13
2026-12-06 16:52:49,POST,/predict,503,5
```

## 代码结构

```
Serve_API_Java/
├── src/banana/api/
│   ├── Main.java      # 路由、请求读取、发响应、CSV 日志
│   ├── Proxy.java     # 转发到 Python：超时、连接失败、异常分别处理
│   ├── Stats.java     # 线程安全的统计（AtomicLong + 最近 10 条）
│   └── Json.java      # 手写 JSON 转义，不引 Gson
├── build+start.bat
└── start.bat
```

## 为什么 Java 版只做"转发"，不自己推理

模型预处理和 ONNX 推理我只维护 Python 那一份，两个语言各写一遍容易不一致。Java 这边负责**对外接口、日志、统计、错误处理**——这是后端该干的活；推理留在 Python 服务里，职责分开。

面试被问"为什么不直接用 Spring Boot"时，就照上面第一节回答：规模不需要、本机没 Maven、启动更快；同时说明上生产会换。

## 局限，我知道的

- 单机、无鉴权、无 HTTPS —— 内网演示够用，对外不行；
- 统计存在内存里，进程重启就归零（要持久化就落 MySQL）；
- 没有连接池和限流，并发高了 Python 后端会先扛不住。
