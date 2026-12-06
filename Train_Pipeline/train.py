# -*- coding: utf-8 -*-
"""香蕉成熟度检测 · YOLOv8 训练脚本（带数据增强配置）
用法：
    python train.py --epochs 50 --batch 4 --imgsz 640 --seed 0
    python train.py --epochs 2            # 快速验证脚本能跑通
特点：
  1. 命令行可调：轮数 / 批次 / 图像尺寸 / 随机种子 / 基础模型
  2. 显式数据增强配置（HSV 色彩抖动、翻转、马赛克、平移缩放），参数集中可讲
  3. 固定随机种子，结果可复现
  4. 训练完自动在 valid 集评估，输出曲线与混淆矩阵
"""
import argparse
import random
from pathlib import Path

import numpy as np
import torch
from ultralytics import YOLO

BASE_DIR = Path(__file__).resolve().parent
DATA_YAML = BASE_DIR.parent / 'Banana_Ripeness' / 'data.yaml'

# ---- 数据增强配置（面试可逐条讲） ----
AUGMENT = dict(
    hsv_h=0.015,      # 色调抖动 ±1.5%：香蕉靠黄绿区分成熟度，调大了会把未熟染成过熟
    hsv_s=0.7,        # 饱和度：实拍光照变化大，放开增强鲁棒性
    hsv_v=0.4,        # 明度：模拟阴天/强光
    degrees=10.0,     # 旋转：果盘摆放角度随机
    translate=0.1,    # 平移：目标不总在画面正中
    scale=0.3,        # 缩放：远近不同
    shear=2.0,        # 剪切：轻微透视
    flipud=0.0,       # 不做上下翻转：香蕉上下颠倒不符合真实分布
    fliplr=0.5,       # 左右翻转：天然对称，免费数据翻倍
    mosaic=1.0,       # 马赛克拼图：小数据集增广主力
    mixup=0.1,        # 混图：正则化防过拟合
)


def set_seed(seed: int):
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)


def main():
    ap = argparse.ArgumentParser(description='YOLOv8 香蕉成熟度训练')
    ap.add_argument('--epochs', type=int, default=50)
    ap.add_argument('--batch', type=int, default=4)
    ap.add_argument('--imgsz', type=int, default=640)
    ap.add_argument('--seed', type=int, default=0)
    ap.add_argument('--model', type=str, default=str(BASE_DIR.parent / 'Banana_Ripeness' / 'yolov8n.pt'))
    ap.add_argument('--patience', type=int, default=20, help='早停：连续 N 轮无提升则停止')
    ap.add_argument('--name', type=str, default='banana')
    args = ap.parse_args()

    set_seed(args.seed)
    model = YOLO(args.model)

    results = model.train(
        data=str(DATA_YAML),
        epochs=args.epochs,
        imgsz=args.imgsz,
        batch=args.batch,
        device='cpu',
        workers=0,
        patience=args.patience,
        project=str(BASE_DIR / 'runs'),
        name=args.name,
        exist_ok=True,
        **AUGMENT,
    )

    # 训练完在验证集上评估一次，生成混淆矩阵 / PR 曲线
    metrics = model.val(data=str(DATA_YAML), device='cpu', workers=0, plots=True)
    print('mAP50 = %.4f   mAP50-95 = %.4f' % (metrics.box.map50, metrics.box.map))

    best = BASE_DIR / 'runs' / args.name / 'weights' / 'best.pt'
    print('最佳权重：', best)


if __name__ == '__main__':
    main()
