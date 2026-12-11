# BananaVision Lab

自己拍了 104 张香蕉照片，分四类标框，然后从标注、质检、训练一路做到接口部署。数据量很小，所以重点没放在刷指标上，而是想看每个环节到底会在哪里出问题——实际也确实出了问题：质检工具用默认阈值一跑，104 张里报了 24 张"有问题"，其中大部分框其实是准的；训练完的测试集只有 4 张，指标基本说明不了模型好坏。

推理接口写了两个版本，Python 和 Java。原因写在 [docs/api.md](docs/api.md) 里：想看看同一份接口契约落到两种技术栈上，出错的方式会不会不一样。

## 目录

| 目录 | 内容 | 语言 |
|---|---|---|
| `AutoLabel_Tool/` | 半自动标注工具：模型预标注 + 人工复核 + 6 条质检规则 + COCO/CSV/HTML 导出 | Python |
| `Banana_Ripeness/` | 数据集（104 张，4 类，每图 1 个目标）和训练脚本 | Python |
| `Train_Pipeline/` | 评估（逐类 AP、PR 曲线、混淆矩阵）、ONNX 导出 | Python |
| `Serve_API/` | 推理服务，FastAPI + ONNX Runtime | Python |
| `Serve_API_Java/` | 同一接口的 Java 版，用 `com.sun.net.httpserver`，不带第三方依赖 | Java |
| `分析/` | 标注数据入 SQLite、SQL 统计、数据分析报告、数据看板、数仓分层（ODS→DWD→ADS）、公开数据采集脚本 | Python / SQL |
| `测试/` | 16 条用例、6 条缺陷（3 条已修并回归、3 条没修） | — |
| `项目文档/` | 项目说明、标注规范、质检报告 | — |
| `label_audit.py` | 质检命令行工具，纯标准库 | Python |

## 两个推理服务是什么关系

`Serve_API` 和 `Serve_API_Java` 是两份互不引用的代码，都提供 `/health` 和 `/predict`，但内部做的事不一样：

- `Serve_API/` 真的加载 `model.onnx` 推理；
- `Serve_API_Java/` 自己不加载模型，`/predict` 是转发给 Python 那边（地址取环境变量 `PY_API`，默认 `http://127.0.0.1:8000`），它负责请求日志和按状态码计数。

可以只跑一个，也可以一起跑（Java 在 8081，转发到 8000）。Java 版不持模型是有意这么做的，不是没写完，边界和原因在 docs 里写了。

## 怎么跑

Python：

```bash
pip install ultralytics fastapi uvicorn onnxruntime pillow numpy

python AutoLabel_Tool/app.py        # 标注工具（GUI）
python Train_Pipeline/evaluate.py   # 评估
python Serve_API/main.py            # 推理服务，默认 8000
python label_audit.py Banana_Ripeness/dataset --max-area 0.92   # 质检，不用装依赖
```

Java（需要 JDK 17 以上，我这边是 21）：

```bash
cd Serve_API_Java
javac -encoding UTF-8 -d out src/banana/api/*.java
java -cp out banana.api.Main        # 默认 8081
```

Windows 下也可以直接双击 `Serve_API_Java/build+start.bat`。

## 数据与结果

- 104 张图，unripe / ripe / overripe / rotten 各 26 张，标注框 104 个（每张一个目标）；
- CPU 训练 50 轮，验证集（4 张）mAP50 = 0.995；
- 测试集（4 张）mAP50 = 0.622，`rotten` 类 AP50 = 0。

后两个数看看就行。测试集 4 张，随机性太大，`rotten` 一类在验证集和测试集上是完全不同的结果，这种波动不是模型能力能解释的。

## 用到的库

Python 3.8、Tkinter、YOLOv8（ultralytics）、OpenCV / PIL、ONNX Runtime、FastAPI；Java 21 只用 JDK 自带的 `com.sun.net.httpserver` 和 `java.net.http`。

## 文档

接口和规则这两篇是后面补的，写的时候尽量按"别人接手要怎么用"来组织：

- [docs/api.md](docs/api.md)：两个服务的接口契约、字段含义、8 个错误码分别在什么情况下出现、ONNX 和 PyTorch 结果怎么对齐校验
- [docs/audit-rules.md](docs/audit-rules.md)：6 条质检规则的判据、阈值从 0.80 调到 0.92 的完整过程、这套规则查不出什么

过程记录在仓库里，没有整理成文章：

- [项目文档/项目说明.md](项目文档/项目说明.md)
- [项目文档/标注规范.md](项目文档/标注规范.md)
- [项目文档/质检报告.md](项目文档/质检报告.md)
- [分析/README.md](分析/README.md)：分析目录索引与数据流
- [分析/数据分析报告.md](分析/数据分析报告.md)
- [分析/可视化报告.html](分析/可视化报告.html)：把阈值敏感度、面积分位、各类面积均值画成图，浏览器直接打开，无依赖
- [分析/看板/数据看板.html](分析/看板/数据看板.html)：数据质量看板（类别均衡、子集划分、阈值敏感度、构图集中度），6 张卡的数字全部由 `queries.sql` 从 `banana.db` 查出，SVG 手写、离线可开
- [分析/数仓/README.md](分析/数仓/README.md)：把原始标注拆成 ODS / DWD / ADS 三层，DWD 里带数据质量校验视图，ADS 出 5 张指标表供看板直接读；脚本 [`数仓/warehouse_layers.sql`](分析/数仓/warehouse_layers.sql) 可直接 `sqlite3 banana.db < 数仓/warehouse_layers.sql` 跑
- [分析/爬虫/README.md](分析/爬虫/README.md)：公开数据采集脚本，标准库实现，读 robots.txt、限速、UA、超时重试，结果写 SQLite
- [测试/测试用例.md](测试/测试用例.md)、[测试/缺陷记录.md](测试/缺陷记录.md)

---

姜鸿鑫 · 黑龙江八一农垦大学 计算机科学与技术（2028 届）
19845290798 · asdmdlbjn21@163.com

<sub>文档整理过程中有 AI 工具（WorkBuddy / TRAE）辅助，事实与数据均回代码核对过。</sub>
