# BananaVision Lab

![CI](https://github.com/mcqtcy/BananaVision_Lab/actions/workflows/ci.yml/badge.svg)

> **English TL;DR** — A 923-image, four-class banana-ripeness dataset (104 self-collected + 819 public BananaImageBD images under CC BY 4.0, auto-boxed and spot-checked) and an end-to-end workflow: semi-automatic labeling (YOLOv8 pre-label + human review), six rule-based QC checks as a CLI, a defect-injection audit that measures the rules' blind spots, SQLite analytics, YOLOv8 training, and FastAPI / Java 21 inference services. The QC CLI scans all 923 images in a few seconds, the blind-spot audit injects 9 defect types on all 923 clean images (4 in-bound semantic/position types are missed 100% of the time), the new 416×416 ONNX model (version `716ba4dd2655`) matches PyTorch at 100% class agreement (box IoU 0.9994) and the 923-image model lifts mAP50 on the 77-image public test subset from 0.0303 (104-image model) to 0.9518, an LLM case generator drafts API test cases from the interface contract with schema/coverage/conflict checks (12/12 valid, but 3 expected-status conflicts caught vs. manual cases), 49 offline unit tests pass and 17 interface tests run against the live service (Postman collection included); CI runs on push and weekly.

数据集为 923 张香蕉照片，四类标框，链路覆盖标注、质检、训练与接口部署。原始 104 张自采图之外，2026-12-23 引入 Mendeley BananaImageBD 公开检测集 819 张（CC BY 4.0，自动框 + 抽查，见 [项目文档/数据扩增说明.md](项目文档/数据扩增说明.md)），按类别分层且近重复组内同 split 划为 train 737 / valid 93 / test 93。`rotten` 仍只有 26 张，类别不均衡和自动框误差在 README 与扩增说明里都写明。

推理接口提供 Python 与 Java 两个版本，用于比较同一份接口契约在两种技术栈下的差异，边界说明见 [项目文档/接口契约.md](项目文档/接口契约.md)。

本机实测（2026-12-17）：质检 CLI 扫描 104 张图 0.84 秒；49 条 pytest（新增 7 条重复划分单测）全过；缺陷注入盲区评估 923 张干净图 × 9 类缺陷（8307 次）约 1 秒跑完；大模型生成 12 条接口测试用例（glm-4-flash）19.6 秒，合法 12/12，自动抓出 3 条预期状态码与人工用例冲突。

## 一键启动

双击根目录 `启动.bat`，默认打开半自动标注工具；脚本自动查找带 tkinter / PIL / yaml 的 Python 解释器，不下载依赖。需要指定环境时设环境变量 `BANANA_PY=path\to\python.exe`。

| 入口 | 内容 |
|---|---|
| `启动.bat` | 半自动标注工具（GUI） |
| `启动.bat 2` | 数据看板路径提示（浏览器打开 `分析/看板/数据看板.html`） |
| `启动.bat 3` | Python 推理服务，端口 8000 |
| `启动.bat 4` | Java 推理服务，端口 8081 |
| `启动.bat 5` | 标注质检命令行 |
| `启动.bat 6` | 数据集划分审计（图/标对应、跨子集查重、类别分布） |
| `启动.bat check` | 本机环境与模块检查 |

## 目录

| 目录 | 内容 | 语言 |
|---|---|---|
| `AutoLabel_Tool/` | 半自动标注工具：模型预标注 + 人工复核 + 6 条质检规则 + COCO/CSV/HTML 导出 | Python |
| `Banana_Ripeness/` | 数据集（923 张：104 自采 + 819 公开，4 类，每图 1 个目标）和训练脚本 | Python |
| `Train_Pipeline/` | 评估（逐类 AP、PR 曲线、混淆矩阵）、ONNX 导出 | Python |
| `Serve_API/` | 推理服务，FastAPI + ONNX Runtime | Python |
| `Serve_API_Java/` | 同一接口的 Java 版，用 `com.sun.net.httpserver`，不带第三方依赖 | Java |
| `分析/` | 标注数据入 SQLite、SQL 统计、数据分析报告、数据看板、数仓分层（ODS→DWD→ADS）、公开数据采集脚本 | Python / SQL |
| `测试/` | 20 条用例（TC-01～TC-20）、6 条缺陷（修 5 留 1，D-005 按设计保留） | — |
| `项目文档/` | 项目说明、接口契约、标注规范、质检规则、质检报告、质检盲区报告 | — |
| `tools/label_audit.py` | 标注质检命令行工具，纯标准库，6 条规则查单张图标注 |
| `tools/qc_blindspot.py` | 质检盲区评估：对干净图逐类注入 9 种标注缺陷，统计每条规则的检出率与漏检边界 | Python |
| `tools/case_gen.py` | 大模型按接口契约生成测试用例：JSON 抽取/字段校验/去重/错误码覆盖/与人工用例状态码冲突比对 | Python |
| `tools/split_audit.py` | 数据集划分审计，纯标准库，查图/标对应、跨子集 md5 查重、类别分布、框数 | Python |
| `tools/bench_analysis/` | 台架遥测数据分析与可视化：4 条阈值规则（超温/过流/跟踪超差/过载）+ 完整性检查 + matplotlib 四联图 + Markdown/JSON 报告；合成工况实测 4 类注入异常全部命中，自测 11 条 | Python |

## 两个推理服务是什么关系

`Serve_API` 和 `Serve_API_Java` 是两份互不引用的代码，都提供 `/health` 和 `/predict`，但内部做的事不一样：

- `Serve_API/` 真的加载 `model.onnx` 推理；
- `Serve_API_Java/` 自己不加载模型，`/predict` 是转发给 Python 那边（地址取环境变量 `PY_API`，默认 `http://127.0.0.1:8000`），它负责请求日志和按状态码计数。

可以只跑一个，也可以一起跑（Java 在 8081，转发到 8000）。Java 版不持模型是有意这么做的，不是没写完，边界和原因在 docs 里写了。

## 怎么跑

Python：

```bash
pip install -r requirements.txt

python AutoLabel_Tool/app.py        # 标注工具（GUI）
python Train_Pipeline/evaluate.py   # 评估
python Serve_API/main.py            # 推理服务，默认 0.0.0.0:8000（API_HOST 可改回 127.0.0.1）
python tools/label_audit.py Banana_Ripeness/dataset --max-area 0.95   # 质检，不用装依赖
python tools/split_audit.py --selftest                    # 划分审计自测，五条规则全触发
python tools/split_audit.py                              # 划分审计：查图/标对应与跨子集重复
python tools/qc_blindspot.py Banana_Ripeness/dataset --max-area 0.95   # 缺陷注入看质检盲区
```

> 训练/评估请从项目根目录（`BananaVision_Lab`）运行；`Banana_Ripeness/data.yaml` 的 `path` 已改为相对路径。换电脑后如果 Ultralytics 仍报找不到数据集，把 `path` 改成你本机 `Banana_Ripeness/dataset` 的绝对路径即可；推理/服务/测试不依赖训练数据路径。

Java（JDK 17 及以上，本机 JDK 21）：

```bash
cd Serve_API_Java
javac -encoding UTF-8 -d out src/banana/api/*.java
java -cp out banana.api.Main        # 默认 8081
```

Windows 下也可以直接双击 `Serve_API_Java/build+start.bat`。

## 数据与结果

- 923 张图：104 张自采（四类各 26）+ 819 张 Mendeley BananaImageBD 公开图（Green 212、Semi-ripe 204、Ripe 200、Overripe 203，CC BY 4.0，自动框 + 抽查）；
- 映射后类别：unripe 442 / ripe 226 / overripe 229 / rotten 26；`rotten` 仍只有 26 张，测试集 3 张，该类的单次结果波动大；
- 分层且近重复组内不跨 split 划分：train 737 / valid 93 / test 93；
- 近重复审计（32×32 RGB MAD，阈值 3.2）：全库 16 组 / 33 张；原随机划分有 8 个跨 split 组（16 张图），重划后该口径下跨 split 近重复组 0、最小跨 split MAD 3.5，逐类数量不变，报告见 `项目文档/近重复审计报告.md`；
- 水平镜像审计（64×64 RGB 原图与水平翻转图 MAD ≤ 3.2）：全库 32 对精确水平镜像（32 组）；修复前有 14 对跨 split（valid 6、test 8）。`tools/regroup_split.py` 把镜像边并入近重复分组重划后，32 对全部同 split、跨 split 0 对 0 组，train/valid/test 仍为 737/93/93 且逐类数量不变；`tools/mirror_audit.py` 可复查，报告见 `项目文档/水平镜像审计报告.md`；
- 原 104 张 8 个超大框已修（6 个整图框收紧、2 个贴边特写保留 94.2% 面积），`--max-area 0.95` 下 923/923 通过（100%）；
- 自动框在 104 张人工复核框上的压力测试：IoU 均值 0.6204、中位数 0.6698，≥0.7 为 38/104；只作自动框 + 抽查，不当作复杂背景通用标注器，报告见 `项目文档/自动框验证报告.md`；
- 划分经 `tools/split_audit.py` 核验：923 张 md5 全唯一、跨子集重复 0 张、图/标一一对应、每图 1 个框，问题 0 项；报告见 `项目文档/数据集划分审计报告.md`；
- 自动框的边界、映射折中与来源详见 [项目文档/数据扩增说明.md](项目文档/数据扩增说明.md) 与 `Banana_Ripeness/dataset_manifest.csv`。

### 扩增数据训练结果（2026-12-26，水平镜像修复后重训）

YOLOv8n，imgsz=416、batch=16、seed=42、10 轮（CPU），取 `runs/banana/weights/best.pt` 在新 93 张测试集上按 `Train_Pipeline/evaluate.py` 同一协议（conf=0.25、IoU=0.45）评估：

| 指标 | 值 |
|---|---:|
| Precision | 0.9154 |
| Recall | 0.9245 |
| mAP50 | 0.9298 |
| mAP50-95 | 0.8176 |

| 类别 | 测试张数 | AP50 | AP50-95 |
|---|---:|---:|---:|
| unripe | 44 | 0.9143 | 0.8651 |
| ripe | 23 | 0.9205 | 0.8210 |
| overripe | 23 | 0.8844 | 0.8348 |
| rotten | 3 | 1.0000 | 0.7495 |

`rotten` 测试集只有 3 张，AP50 1.0000、AP50-95 0.7495 波动大，只能当参考；训练/评估的完整数据与边界见 [Train_Pipeline/output/expanded_test_report.md](Train_Pipeline/output/expanded_test_report.md)。**这版是先把 14 对水平镜像跨 split 修掉后重训的结果，与 2026-12-23 的 mAP50 0.8717 / mAP50-95 0.8083 不是同一份权重，不能直接对比。** Ultralytics 训练末默认阈值（conf=0.001）下打印的 mAP50 0.9604 / mAP50-95 0.8469 只是另一种口径，本表统一采用 `evaluate.py` 的 conf=0.25、IoU=0.45，两者不混报。

**扩增消融**（同一份 77 张纯公开测试图，旧 104 模型 vs 2026-12-23 版 923 模型）：mAP50 0.0303 → 0.9518（+0.9215），mAP50-95 0.0043 → 0.8897（+0.8854）；旧模型在公开白底图上几乎检不出目标，提升来自数据分布覆盖。本轮重训后未重跑消融，数字只作历史参考，完整表见 [Train_Pipeline/output/data_expansion_ablation.md](Train_Pipeline/output/data_expansion_ablation.md)。

**ONNX 导出**：`Serve_API/model.onnx` 已按新权重和 416 输入重导（版本 `716ba4dd2655`，12.65 MB，输出 `[1,8,3549]`）；PT 与 ONNX 在 93 张测试图上双方都检出 93/93，类别一致 93/93，第一框 IoU 均值 0.9994、中位数 0.9996、最低 0.9963，置信度绝对差均值 0.0008、最大 0.0139。[Train_Pipeline/output/onnx_consistency_report.md](Train_Pipeline/output/onnx_consistency_report.md)

复现命令：`python Banana_Ripeness/train_expanded.py`（脚本会自动生成 `data_local.yaml`，写绝对路径以绕开 Ultralytics 对相对 `path` 的解析问题）。

> 旧版 104 张（96/4/4）的 50 轮训练与 5 折评估结果保留在下方“多折重复评估”一节作历史记录；那批数字对应的测试集 4 张，不能与扩增后的 93 张测试集直接对比。

## 用到的库

Python 3.10+（本机 Python 3.14 实测；依赖清单见根目录 `requirements.txt`，台架分析单独需要 `matplotlib`）、Tkinter、YOLOv8（ultralytics）、OpenCV / PIL、ONNX Runtime、FastAPI；Java 17+（本机 JDK 21，只用 JDK 自带的 `com.sun.net.httpserver` 和 `java.net.http`）。

## 质检规则盲区：缺陷注入评估

`tools/qc_blindspot.py` 回答一个问题：这 6 条规则到底查不出什么？做法不是列清单，而是往干净标注里**注入已知缺陷**再跑规则（纯标准库，不改原始数据）。

- 先按 `max_area=0.95` 跑基线：923 张图 0 张报错，全部 923 张干净图参与注入；
- 9 类缺陷各注入 923 次（改第一个框）：类别互换、框小幅偏移 0.03、框大幅偏移、框缩小一半（宽高 ×0.5）、整图漏标、坐标越界、缩成噪点框（0.008）、放大到满屏（0.98）、重复标一个框；
- 注入后 `check_boxes` 返回任何问题即算抓出，逐类算检出率；第 6 条「类别不均衡」是全库统计，单列不混入。

| 缺陷类型 | 归类 | 注入 | 抓出 | 检出率 |
|---|---|---|---|---|
| 类别互换 | 盲区 | 923 | 0 | 0% |
| 框小幅偏移 | 盲区 | 923 | 0 | 0% |
| 框大幅偏移 | 盲区 | 923 | 0 | 0% |
| 框缩小一半 | 盲区 | 923 | 0 | 0% |
| 整图漏标 | 硬错误 | 923 | 923 | 100% |
| 坐标越界 | 硬错误 | 923 | 923 | 100% |
| 缩成噪点框 | 硬错误 | 923 | 923 | 100% |
| 放大到满屏 | 硬错误 | 923 | 923 | 100% |
| 重复标一个框 | 硬错误 | 923 | 923 | 100% |

结论：6 条规则对格式/几何极端错误（漏标、越界、超小/超大、重复框）全部命中，但对**框得规整、位置/大小/类别却错了**的 4 类语义错误完全无感——这正是规则质检的边界，需要模型预标注交叉比对与分层人工抽检兜底。完整方法与下一步方向见 [项目文档/质检盲区报告.md](项目文档/质检盲区报告.md)。

```bash
python tools/qc_blindspot.py Banana_Ripeness/dataset --max-area 0.95   # 约 0.1 秒，写 md 报告
python -m pytest tests/pytest/test_blindspot.py -q                      # 4 条单测：变异函数/检出率/基线排除/CLI 报告
```

## 用大模型生成接口测试用例（含确定性的质量校验）

`tools/case_gen.py` 把「读接口契约 → 生成用例 → 校验」串起来：纯标准库读 `项目文档/接口契约.md` 与 `测试/测试用例.md` 的已有标题，调 OpenAI 兼容模型（本机用智谱 `glm-4-flash`）产出 JSON 用例，再**用确定性规则验收模型输出**——抽 JSON 数组、字段/类别校验、标题去重、10 个错误码的文本覆盖统计，以及对同标题人工用例比对预期状态码，冲突自动列清单。

本机实测（2026-12-17，12 条，耗时 19.6 秒）：

| 指标 | 结果 |
|---|---|
| 模型返回 / 字段合法 / 去重后 | 12 / 12（100%）/ 12 |
| 类别分布 | 正常 2、边界 2、异常 8（边界偏少） |
| 契约错误码覆盖 | 6/10（400、404、405、413、502、503；缺 415、422、500、504），文本匹配口径（按现行 10 个错误码重算） |
| 与已有手工用例标题重复 | 9 条（如健康检查、正常推理、空请求体） |
| **与人工用例预期状态码冲突（自动比对）** | **3 条**：AI-02 后端离线写 503（人工 200）、AI-04 空请求体写 413（人工 400）、AI-08 后端不可用写 502（人工 503） |

结论：模型能把契约写成格式完全合法的用例，但会照抄标题、预期写错状态码——**生成的东西不能直接并入用例库**。所以脚本把「格式合法」和「事实对不对」分开验收：前者自动查，后者给出冲突清单交人工复核；本次输出只作为草案（`测试/AI生成测试用例.json`），没有修改原有 20 条手工用例，也没有逐条对服务执行。

```bash
# 真实生成（key 放在本地 JSON 或 CASE_GEN_API_KEY，不提交）
python tools/case_gen.py --config ../ProjectQA_RAG/src/llm_config.json --num 12 \
    --out 测试/AI生成测试用例.json --report 测试/AI生成测试用例评估.md
python tools/case_gen.py --dry-run          # 只看提示词长度，不联网
python -m pytest tests/pytest/test_case_gen.py -q   # 3 条单测：解析/校验与冲突/假模型 CLI 端到端
```

报告：[测试/AI生成测试用例评估.md](测试/AI生成测试用例评估.md)。

## 接口自动化与 Postman 集合（2026-12-17 补充）

服务启动后跑真实 HTTP 请求（pytest + requests），不是函数内调用：

```bash
启动.bat 3                              # 或 python Serve_API/main.py
python -m pytest tests/api -v           # 17 passed（15 个测试函数，含 2 组参数化）
```

| 分组 | 用例 | 预期 |
|---|---|---|
| 服务状态 | `GET /health` | 200；status=ok、backend 为 onnxruntime/ultralytics、四类映射固定、带 `model_version` 与 `input_size` |
| 服务状态 | `GET /model/version`、`HEAD /model.onnx` | 版本号、sha256、输入尺寸与 `/health` 一致；`ETag`/`X-Model-Version` 含同一版本号 |
| 服务状态 | `GET /` | 200；text/html；标题「香蕉成熟度检测」 |
| 契约 | `GET /openapi.json` | /predict 为 multipart、file 字段 required 且 binary、声明 422 |
| 正常推理 | `POST /predict`（image/png、公开集 jpg、octet-stream） | 200；image_size 与原图一致；num_detections==len(detections)；带 `model_version`；类别/置信度/框合法且降序 |
| 坐标还原 | 1100×700 画布贴 360×360 香蕉图 | image_size=[1100,700]；框与「原图单独推理换算到画布」的预期框 IoU>0.7，且坐标超过 416（letterbox 缩放与 padding 还原回原图） |
| 异常 | Content-Type=text/plain、application/json | 415；error 提示仅支持图片上传 |
| 异常 | 非图片字节（image/png、octet-stream） | 400；{"error":"图片无法解析"} |
| 异常 | 0 字节文件 | 400；同上 |
| 异常 | 不带请求体 POST /predict | 422；detail[0].loc=["body","file"]、type=missing |
| 异常 | GET /predict、POST /health | 405；Allow 含 POST |
| 异常 | `GET /nope` | 404；返回 detail |
| 并发 | 6 并发（3×/health + 3×/predict） | 全部 200，结构不串 |

- 服务没起时整个文件 skip，不影响离线单测；`tests/api` 不在 CI 的 `tests/pytest` 路径里，CI 不用装 fastapi/onnxruntime。
- Postman 集合在 `测试/postman/`：4 个文件夹、9 条请求，每条带断言脚本；导入集合与 `BananaVision_Local` 环境即可运行（`image_path` 默认相对仓库根目录，找不到文件时改成绝对路径）。
- 写用例的过程中把 `项目文档/接口契约.md` 的错误码表补齐：原先漏了 415（两版都有）与 422（Python 缺 file 字段），404/405 也并非只有 Java 返回；错误体形状按两版实际响应分开写（Java 与 Python 的 400/415/500 是 `{"error": ...}`，Python 的 404/405/422 是 FastAPI 默认 `{"detail": ...}`）。


## 微信小程序（`miniprogram/`，2026-12-17 补充）

原生小程序（WXML/WXSS/JS，无 npm 依赖），**端侧推理**：用微信小程序 AI 推理能力（`wx.createInferenceSession`）在手机本机跑 YOLOv8n ONNX 模型。模型（约 12.65 MB，版本 `716ba4dd2655`）不放代码包（单个分包上限 2 MB，且预览会过滤无依赖文件），首次打开时经 `GET /model.onnx` 下载到 `USER_DATA_PATH/banana_model.onnx` 缓存，之后直接读本地文件、**离线可用**；版本号不匹配会自动重新下载。

- 选图 / 拍照（`wx.chooseMedia`）或「用示例图片」（`images/sample.png`，即数据集 `test_001.png`，416×416）；
- 模型下载顺序：本机缓存（版本号匹配才直接用）→ 页面「服务地址」+ `/model.onnx`（真机用电脑局域网 IP）→ 公网 CDN 兜底（开发版预览不校验域名时）；全部失败会逐条显示 URL 与报错；
- 前处理：letterbox 到 416×416、`#727272` 灰底、`/255` 归一化、NCHW float32；输出 `output0 [1,8,3549]`，置信度阈值 0.25，逐类 NMS IoU 0.45，坐标按 letterbox 还原（与 `Serve_API/main.py` 一致，后端用新模型实测 `sample.png` 输出为 `unripe 0.9294，bbox [1.0, 0.0, 416.0, 356.0]`（本轮换模型后未在微信开发者工具重跑端侧推理对照））；
- 用 `canvas type="2d"` 按原图比例画图，再把 `bbox_xyxy` 按 `画布宽 / 原图宽` 还原画框，左上角贴「标签 + 置信度」色条（未熟绿 / 成熟黄 / 过熟橙 / 腐烂棕）；
- 页面顶部显示本机模型状态（可重试、可进「本机模型说明」页），下方列出每个目标的类别、置信度与框坐标；
- 保留远程降级模式（页面点「改用远程服务」）：`wx.uploadFile`（`name: 'file'`）上传到 `{apiBase}/predict`；非 200 显示错误条（400 图片无法解析、415 类型不支持、413 超限、422 缺 file、503 服务不可用）。

导入方式：微信开发者工具 → 导入项目 → 目录选 `miniprogram/` → 「编译」后等首页显示「本机模型就绪 · 离线可用」→ 用示例图片点「开始检测」。手机上点工具栏「预览」扫码（开发版）；开发者工具模拟器不支持 `wx.createInferenceSession`，会自动切到远程服务看效果。体验版/正式版需在小程序后台配置 downloadFile 合法域名（正式 AppID 见 `project.config.json`）。结构与排查说明见 [miniprogram/README.md](miniprogram/README.md)。

## 文档

文档都在 `项目文档/`，按"接手的人怎么用"来组织：

- [项目文档/接口契约.md](项目文档/接口契约.md)：两个服务的接口契约、字段含义、10 个错误码分别在什么情况下出现、ONNX 和 PyTorch 结果怎么对齐校验
- [项目文档/质检规则.md](项目文档/质检规则.md)：6 条质检规则的判据、阈值从 0.80 到 0.95 的完整过程、这套规则查不出什么
- [项目文档/项目说明.md](项目文档/项目说明.md)
- [项目文档/标注规范.md](项目文档/标注规范.md)
- [项目文档/数据扩增说明.md](项目文档/数据扩增说明.md)：2026-12-23 引入 BananaImageBD 公开数据（819 张、CC BY 4.0）的来源、类别映射、自动框方法、划分与已知短板
- [项目文档/质检报告.md](项目文档/质检报告.md)：单图标注的 6 条规则与阈值校准过程
- [项目文档/数据集划分审计报告.md](项目文档/数据集划分审计报告.md)：图/标对应、跨子集 md5 查重、类别分布与框数
- [项目文档/质检盲区报告.md](项目文档/质检盲区报告.md)：对 923 张干净图逐类注入 9 种缺陷（8307 次；类别互换、偏移、缩放、漏标、越界、噪点、满屏、重复框等），量化 6 条规则抓得住什么、抓不住什么
- [分析/README.md](分析/README.md)：分析目录索引与数据流
- [分析/数据分析报告.md](分析/数据分析报告.md)
- [分析/可视化报告.html](分析/可视化报告.html)：把阈值敏感度、面积分位、各类面积均值画成图，浏览器直接打开，无依赖（扩增前 104 张自采库的历史产物）
- [分析/看板/数据看板.html](分析/看板/数据看板.html)：数据质量看板（类别均衡、子集划分、阈值敏感度、构图集中度），6 张卡的数字全部由 `queries.sql` 从 `banana.db` 查出，SVG 手写、离线可开（扩增前 104 张自采库的历史产物）
- [分析/数仓/README.md](分析/数仓/README.md)：把原始标注拆成 ODS / DWD / ADS 三层，DWD 里带数据质量校验视图，ADS 出 5 张指标表供看板直接读；脚本 [`数仓/warehouse_layers.sql`](分析/数仓/warehouse_layers.sql) 可直接 `sqlite3 banana.db < 数仓/warehouse_layers.sql` 跑
- [分析/爬虫/README.md](分析/爬虫/README.md)：公开数据采集脚本，标准库实现，读 robots.txt、限速、UA、超时重试，结果写 SQLite
- [测试/测试用例.md](测试/测试用例.md)、[测试/缺陷记录.md](测试/缺陷记录.md)、[tests/api/README.md](tests/api/README.md)（接口自动化 17 条）、[测试/postman/README.md](测试/postman/README.md)、[miniprogram/README.md](miniprogram/README.md)（微信小程序）

### 多折重复评估：旧 104 张数据集的 5 折历史结果（2026-12-19 实测，勿与扩增后指标混用）

`Train_Pipeline/repeat_eval.py` 把 train(96)+valid(4)+test(4) 共 104 张按类别分层重新分 5 折（每折 4 份训练、1 份留出），逐折训练 YOLOv8n（30 轮、batch 4、imgsz 640、seed 0、CPU）后在留出折上评估 mAP50 / mAP50-95，输出到 `Train_Pipeline/output/repeat_eval_report.md/json`。2026-12-19 晚在 D 盘独立 venv（torch 2.16.0+cpu、torchvision 0.29.2+cpu、ultralytics 8.4.249）真跑完 5 折，全程约 70 分钟：

| 折 | 留出张数 | mAP50 | mAP50-95 |
|---|---|---|---|
| fold 1 | 21 | 1.0000 | 0.8235 |
| fold 2 | 21 | 1.0000 | 0.8591 |
| fold 3 | 21 | 1.0000 | 0.8850 |
| fold 4 | 21 | 1.0000 | 0.7893 |
| fold 5 | 20 | 1.0000 | 0.8362 |

- **mAP50：1.0000 ± 0.0000**（5 折全为 1.0，104 张小样本上四类都分开了）
- **mAP50-95：0.8386 ± 0.0324**（min 0.7893 fold4，max 0.8850 fold3，n=5）
- 单次 96/4/4 划分的验证集 4 张 0.995、测试集 4 张 0.622 保留作历史对照：4 张留出集换一批样本指标能差一大截，这也是要做 5 折看均值±标准差的原因。
- 复现：`python Train_Pipeline/repeat_eval.py --folds 5 --epochs 30 --batch 4 --imgsz 640 --device cpu --seed 0`；脚本支持 `--resume`（每折结果写 `output/repeat_eval/foldN_result.json`，已有结果的折跳过、只补缺的折），逐折产物（权重、曲线、缓存）不入库（见 `.gitignore`），报告 `repeat_eval_report.md/json` 入库。划分、聚合、文件夹物化 7 条单测通过（`python -m pytest tests/pytest/test_repeat_eval.py -q`）。
- 边界：只在这一份 104 张数据集、单一 seed、CPU 30 轮下得到；每张图只被留出一次，换 seed 的训练随机性、更多轮数的方差没有测，也不能代表更大数据集。

另外 `tools/case_gen.py` 修了一个跨盘符问题：仓库在 C:、临时目录在 D: 时 `os.path.relpath` 会抛 ValueError，现改为 `_display_path()` 兜底为绝对路径（本机 `pytest tests/pytest` 49 条全过）。

---

姜鸿鑫 · 黑龙江八一农垦大学 计算机科学与技术（2028 届）
GitHub: https://github.com/mcqtcy · asdmdlbjn21@163.com


## 数据链路与工程化（2026-12-16 补充）

一条从原始文件一路到日报、且**每个数字都被核过一遍**的完整链路：

| 目录 | 内容 | 关键点 |
|---|---|---|
| `分析/爬虫/` | 合规采集（纯标准库） | robots.txt 准入（不硬编码黑名单）、指数退避 0.6→1.2→2.4s、SQLite 唯一索引去重、`--since` 增量 + `If-Modified-Since` 条件请求、`--resume` 断点续爬 |
| `分析/` | 标准库 SQL 分析（主链路） | 7 组查询 + ODS/DWD/ADS 三层数仓 + 看板，零第三方依赖 |
| `分析/pandas版/` | pandas 独立复现同一套口径 | 与 SQL **8 项逐项全等**；图表纯手写 SVG，不依赖 matplotlib |
| `分析/流水线/` | 端到端流水线 | 采集→清洗→入库→指标→日报→核数，产出 `日报.md` / `证据.json` / `trace.jsonl` |
| `tests/pytest/` | 49 条 pytest | 质检逻辑 20 + 盲区评估 4 + 用例生成 3 + 爬虫 9 + 流水线 6 + 重复划分/聚合 7 |
| `tests/api/`、`测试/postman/` | 接口自动化 17 条 + Postman 集合 9 条请求 | 对运行中的 Python 服务（8000）发真实请求：健康检查、模型版本/ETag、OpenAPI 契约、正常推理、letterbox 坐标还原、415/400/422/405/404、6 并发 |
| `.github/workflows/` | CI | pytest + 划分审计自检 + 质检 CLI + 质检盲区评估 |

### 跑法

```bash
python 分析/流水线/pipeline.py        # 端到端跑一遍；核数不过就非零退出
python 分析/build_db.py               # 重建 banana.db
python tools/label_audit.py Banana_Ripeness/dataset --max-area 0.95
python tools/split_audit.py --selftest
python 分析/爬虫/demo_site.py         # 起本机测试站（含 robots.txt）
python 分析/爬虫/crawler.py --base http://127.0.0.1:8000 --pages 5
```

pandas 版（需要 pandas；可装在独立 venv，主链路仍是标准库）：

```bash
python 分析/pandas版/analysis_pandas.py
```

### 日报里为什么每个数字都有出处

流水线的最后一步是**核数**：把日报正文里的每个数字抽出来，回到 `证据.json` 精确匹配，
对不上就拦截并让进程非零退出。比对按数值而不是字符串——日报写 0.80、证据记 0.8 是同一个数，
但 0.8 冒充 0.85 必须拦下来。这个护栏在开发时真的抓到过一次口径不一致。

### 边界

- 923 张样本里 rotten 只有 26 张，验证的是流程与口径，不对总体做统计推断。
- 数仓是单机 SQLite 三层示例，未涉及分区、调度、元数据管理，维度建模只做打宽。
- pandas 版是**补充脚本**，不参与生产链路。
- 爬虫只处理表格结构，不解析 JS 渲染，不做反爬对抗。
