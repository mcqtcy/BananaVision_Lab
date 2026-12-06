# BananaVision Lab — 数据标注 / AI 训练师岗位作品集

> 个人项目（AI 辅助编码）。围绕「数据标注 → 模型训练 → 服务部署」做了一条完整的流水线：半自动标注工具（模型预标注 + 人工复核 + 6 类质检规则 + COCO/CSV/HTML 导出），在 104 张自建图像上完成端到端验证，并把训练好的模型导出 ONNX、封装成 FastAPI 接口。

面向岗位：**数据标注实习生 / 数据质检 / AI 训练师 / 计算机视觉实习**。
项目全部由本人独立完成，代码、README、报告均为原创。

更完整的项目说明、标注规范与质检报告在 [项目文档/](项目文档/)，标注质检可以直接跑 `python label_audit.py Banana_Ripeness/dataset --max-area 0.92`（纯标准库，无需装依赖）。

---

## 一、这个项目对应岗位里的哪些活

| 岗位常见要求              | 本项目对应实现                                     | 代码位置                                |
| ------------------- | ------------------------------------------- | ----------------------------------- |
| 用标注工具做预标注 + 人工复核    | YOLOv8 批量预标注，Tkinter 界面点选删除、Ctrl+S 保存、方向键切图 | `AutoLabel_Tool/app.py`             |
| 标注质检（漏标 / 越界 / 重复框） | 6 类规则：空标注、超小框、超大框、坐标越界、同类重复(IoU)、类别不均衡      | `AutoLabel_Tool/core/quality.py`    |
| 按格式导出标注结果           | 一键导出 COCO JSON、质检问题 CSV、可视化 HTML 报告         | `AutoLabel_Tool/core/exporter.py`   |
| 模型训练与评估             | YOLOv8n 训练、逐类 AP 报告、混淆矩阵、PR 曲线              | `Train_Pipeline/`                   |
| 模型部署 / 推理接口         | ONNX 导出 + 推理一致性校验 + FastAPI `/predict` 接口   | `Serve_API/`                        |
| Java 侧同接口实现           | JDK HttpServer + HttpClient，零第三方依赖，带请求日志与统计 | `Serve_API_Java/`                   |
| 数据整理 / 版本管理         | 数据集自动切分、标注原文件自动备份、评估报告归档                    | `Banana_Ripeness/prepare_data.py` 等 |

**面试时最想讲的一点**：标注不是单纯"画框"，而是「机器出初稿 → 人做判断 → 规则兜底 → 结果可追溯」。六类质检规则是我按标注公司真实质检口径写的，不是玩具 demo。

---

## 二、目录结构

```
BananaVision_Lab/
├── AutoLabel_Tool/     # ① 半自动标注 + 质检平台（核心作品）
│   ├── app.py                  # Tkinter 主界面（457 行）
│   ├── core/quality.py         # 6 类质检规则（157 行）
│   ├── core/predictor.py       # YOLO 预标注封装
│   ├── core/exporter.py        # COCO / CSV / HTML 导出
│   ├── demo_dataset/           # 演示用图片 + 标注
│   ├── docs/                   # 使用说明
│   └── 启动.bat
├── Banana_Ripeness/    # ② 数据集 + 训练
│   ├── prepare_data.py         # 数据集切分
│   ├── train.py                # YOLOv8n 训练（CPU）
│   ├── data.yaml
│   ├── dataset/                # 自建香蕉成熟度数据集（104 张，4 类）
│   └── runs/banana/weights/    # 训练权重 best.pt
├── Train_Pipeline/     # ③ 评估 + ONNX 导出
│   ├── evaluate.py             # 逐类 AP、混淆矩阵、PR 曲线
│   └── export_onnx.py          # ONNX 导出 + 推理一致性校验
├── Serve_API/          # ④ FastAPI 推理服务
│   ├── main.py                 # /health、/predict、/
│   ├── model.onnx
│   ├── test_client.py
│   └── 启动服务.bat
└── Serve_API_Java/     # ⑤ 同一接口的 Java 实现（JDK 21，零第三方依赖）
    ├── src/banana/api/         # 路由、转发、统计、CSV 日志
    ├── build+start.bat
    └── README.md
```

## 三、快速开始

**本机（作者环境）**：双击 `AutoLabel_Tool/启动.bat` 或 `Serve_API/启动服务.bat`，使用的是本机 `Fruit_env` 环境和 `D:\Pythonproject\_pylibs` 里的依赖。

**其他人拉下来想跑**：仓库里不含第三方依赖（体积太大），请先安装：

```bash
pip install ultralytics fastapi uvicorn onnxruntime pillow numpy
```

然后：

```bash
cd AutoLabel_Tool
python app.py

cd ../Serve_API
python main.py        # 打开 http://127.0.0.1:8000
cd ../Train_Pipeline
python evaluate.py
```

> 注：源码里的 `D:\Pythonproject\_pylibs` 是作者本机的依赖目录，不是项目代码；在其他机器上按上面的 `pip install` 装好依赖即可，路径只影响 sys.path 的一行，不影响功能逻辑。

## 四、关于数据规模的说明

数据集共 **104 张**自建图像、4 个类别（unripe / ripe / overripe / rotten），CPU 训练 50 轮，验证集 mAP50=0.995。

这是一个**小样本验证项目**：目的是把「预标注 → 人工复核 → 规则质检 → 版本归档 → 训练 → 部署」的完整链路跑通、验证每个环节能衔接。小样本上指标偏高是正常的，不代表在大规模数据上也能达到同样数值；**流程本身可直接复用到更大的数据集**，这也是我面试时想重点讲的部分。

## 五、技术栈

Python 3.8 · Tkinter · YOLOv8 (ultralytics) · OpenCV/PIL · ONNX / onnxruntime · FastAPI · COCO 格式

---

作者：姜鸿鑫 · 黑龙江八一农垦大学 计算机科学与技术（2028 届）
联系：19845290798 · asdmdlbjn21@163.com
