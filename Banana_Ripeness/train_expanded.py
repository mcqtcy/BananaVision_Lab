"""扩增数据集（923 张）后的训练脚本（CPU 轻量配置）。

运行前激活环境：conda activate Fruit_env
然后从项目根目录运行：python Banana_Ripeness/train_expanded.py
"""

from pathlib import Path
import re

from ultralytics import YOLO

BASE_DIR = Path(__file__).resolve().parent
DATA_YAML = BASE_DIR / "data.yaml"
LOCAL_YAML = BASE_DIR / "data_local.yaml"
WEIGHTS = BASE_DIR / "yolov8n.pt"


def make_local_yaml():
    text = DATA_YAML.read_text(encoding="utf-8")
    dataset_path = str((BASE_DIR / "dataset").resolve()).replace("\\", "/")
    text = re.sub(r"^path:.*$", f"path: {dataset_path}", text, flags=re.M)
    LOCAL_YAML.write_text(text, encoding="utf-8")
    return LOCAL_YAML


if __name__ == "__main__":
    data_yaml = make_local_yaml()
    model = YOLO(str(WEIGHTS))
    model.train(
        data=str(data_yaml),
        epochs=10,
        imgsz=416,
        batch=16,
        device="cpu",
        workers=0,
        seed=42,
        plots=False,
        project=str(BASE_DIR / "runs"),
        name="banana",
        exist_ok=True,
    )
    metrics = model.val(
        data=str(data_yaml),
        split="test",
        imgsz=416,
        batch=16,
        device="cpu",
        workers=0,
        plots=False,
    )
    print("\n测试集指标：")
    print("mAP50", float(metrics.box.map50))
    print("mAP50-95", float(metrics.box.map))
    print("precision", float(metrics.box.mp))
    print("recall", float(metrics.box.mr))
    best = BASE_DIR / "runs" / "banana" / "weights" / "best.pt"
    print("最佳权重：", best)