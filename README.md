<div align="center">

<img src="docs/banner.svg" alt="BananaVision Lab" width="100%">

</div>

104 张自建图像、4 类香蕉成熟度，打通「标注 → 质检 → 训练 → 部署」一条链路。同一条推理接口提供了两个独立实现：Python（FastAPI）与 Java（JDK 21）。

## 仓库结构

| 目录 | 内容 | 语言 |
|---|---|---|
| `AutoLabel_Tool/` | 半自动标注工具：模型预标注 + 人工复核 + 6 条质检规则 + COCO/CSV/HTML 导出 | Python |
| `Banana_Ripeness/` | 自建数据集（104 张，4 类，每图 1 个目标）与训练脚本 | Python |
| `Train_Pipeline/` | 评估（逐类 AP、PR 曲线、混淆矩阵）与 ONNX 导出 | Python |
| `Serve_API/` | 推理服务（FastAPI + ONNX Runtime） | Python |
| `Serve_API_Java/` | 同一接口的 Java 实现（`com.sun.net.httpserver`，无第三方依赖） | Java |
| `分析/` | 标注数据入库（sqlite）+ SQL 统计 + 数据分析报告 | Python / SQL |
| `测试/` | 测试用例与缺陷记录（16 条用例、6 条缺陷，含 3 条已修复回归） | — |
| `项目文档/` | 项目概况、标注规范、质检报告 | — |
| `label_audit.py` | 标注质检命令行工具（纯标准库） | Python |

## 两个推理服务的关系

`Serve_API` 与 `Serve_API_Java` 是**两份独立代码**，互不引用，都对外提供 `/health`、`/predict`：

- `Serve_API/`：Python 实现，加载 `model.onnx` 完成推理；
- `Serve_API_Java/`：Java 实现，本身不加载模型，把 `/predict` 请求转发给推理后端（地址由环境变量 `PY_API` 指定，默认 `http://127.0.0.1:8000`），并负责请求日志与统计。

两者可以只跑其一，也可以一起跑（Java 跑在 8081，转发给 8000）。

## 运行

**Python 部分**

```bash
pip install ultralytics fastapi uvicorn onnxruntime pillow numpy

python AutoLabel_Tool/app.py        # 标注工具（GUI）
python Train_Pipeline/evaluate.py   # 评估
python Serve_API/main.py            # 推理服务，默认 8000
python label_audit.py Banana_Ripeness/dataset --max-area 0.92   # 质检，无需依赖
```

**Java 部分（需要 JDK 17+，开发环境为 21）**

```bash
cd Serve_API_Java
javac -encoding UTF-8 -d out src/banana/api/*.java
java -cp out banana.api.Main        # 默认 8081
```

或直接双击 `Serve_API_Java/build+start.bat`。

## 数据与指标

- 数据集 104 张，4 类各 26 张（unripe / ripe / overripe / rotten），标注框 104 个；
- CPU 训练 50 轮，验证集（4 张）mAP50 = 0.995；
- 测试集（4 张）mAP50 = 0.622，其中 `rotten` 类 AP50 = 0。测试集过小，该数值只作参考，不作结论。

## 技术栈

Python 3.8 · Tkinter · YOLOv8 (ultralytics) · OpenCV/PIL · ONNX Runtime · FastAPI · Java 21（`com.sun.net.httpserver`、`java.net.http`）

## 文档

**接口与规则（新增，读这两篇就够上手）**

- [docs/api.md](docs/api.md)：两个推理服务的接口契约、请求/响应字段、8 个错误码分别意味着什么、ONNX 一致性校验方法
- [docs/audit-rules.md](docs/audit-rules.md)：6 条质检规则的判据与命中含义、阈值从 0.80 校准到 0.92 的完整过程、这套规则查不出的东西

**过程记录**

- [项目文档/项目说明.md](项目文档/项目说明.md)：目标、做法、数据、已知问题
- [项目文档/标注规范.md](项目文档/标注规范.md)：4 类判定依据与边界处理
- [项目文档/质检报告.md](项目文档/质检报告.md)：质检结果与阈值校准过程
- [分析/数据分析报告.md](分析/数据分析报告.md)：SQL 统计、阈值敏感度、类别与尺度耦合
- [测试/测试用例.md](测试/测试用例.md)、[测试/缺陷记录.md](测试/缺陷记录.md)：16 条用例、6 条缺陷

---

作者：姜鸿鑫 · 黑龙江八一农垦大学 计算机科学与技术（2028 届）
联系：19845290798 · asdmdlbjn21@163.com
