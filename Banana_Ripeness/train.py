"""香蕉成熟度检测：YOLO 训练脚本（CPU 版）

运行前先激活环境：conda activate Fruit_env
然后：python train.py
"""

from pathlib import Path

from ultralytics import YOLO

# 所有路径都在 D 盘项目目录内
BASE_DIR = Path(__file__).resolve().parent
DATA_YAML = BASE_DIR / 'data.yaml'


if __name__ == '__main__':
    # yolov8n 是最小最快的模型，适合 CPU；用项目目录内的本地权重，不会重复下载
    WEIGHTS = BASE_DIR / 'yolov8n.pt'
    model = YOLO(str(WEIGHTS))

    model.train(
        data=str(DATA_YAML),
        epochs=50,          # 96 张小数据集，轮数少了学不到东西，50 轮出效果
        imgsz=640,          # 320 太小，模型看不清；保持 640
        batch=4,            # 批次大一点，训练更稳
        device='cpu',       # 本机没有 NVIDIA 显卡，只能用 CPU
        workers=0,          # Windows 下避免多进程报错
        project=str(BASE_DIR / 'runs'),
        name='banana',
        exist_ok=True,
    )

    # 训练完在测试集上验证一次
    model.val(data=str(DATA_YAML), device='cpu', workers=0)

    best = BASE_DIR / 'runs' / 'banana' / 'weights' / 'best.pt'
    print('\n训练完成！最佳权重在：', best)
