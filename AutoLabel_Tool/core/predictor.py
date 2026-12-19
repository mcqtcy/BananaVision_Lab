# -*- coding: utf-8 -*-
"""
YOLO 预标注封装
- 懒加载：只有点“开始预标注”时才 import torch / ultralytics，启动秒开
- 输出与 YOLO txt 完全一致的归一化框
"""
import os
import time

_MODEL_CACHE = {}


class Predictor(object):
    def __init__(self, model_path, conf=0.25, iou=0.45, device='cpu'):
        self.model_path = model_path
        self.conf = conf
        self.iou = iou
        self.device = device
        self.model = None
        self.names = {}

    def load(self, progress=None):
        if self.model is not None:
            return self
        key = (os.path.abspath(self.model_path), self.device)
        if key in _MODEL_CACHE:
            self.model = _MODEL_CACHE[key]
        else:
            if progress:
                progress('加载模型 %s ...' % os.path.basename(self.model_path))
            from ultralytics import YOLO
            self.model = YOLO(self.model_path)
            try:
                self.model.to(self.device)
            except Exception:
                pass
            _MODEL_CACHE[key] = self.model
        self.names = getattr(self.model, 'names', {}) or {}
        return self

    def predict_one(self, img_path):
        """返回 [(cls, cx, cy, w, h), ...] 归一化"""
        self.load()
        t0 = time.time()
        res = self.model.predict(source=img_path, conf=self.conf, iou=self.iou,
                                 device=self.device, verbose=False)[0]
        boxes = []
        if res.boxes is not None and len(res.boxes) > 0:
            xywhn = res.boxes.xywhn.cpu().numpy()
            clss = res.boxes.cls.cpu().numpy().astype(int)
            for (cx, cy, w, h), c in zip(xywhn, clss):
                boxes.append((int(c), float(cx), float(cy), float(w), float(h)))
        return boxes, time.time() - t0

    def class_name(self, cid):
        if isinstance(self.names, dict):
            return str(self.names.get(cid, cid))
        if isinstance(self.names, (list, tuple)) and cid < len(self.names):
            return str(self.names[cid])
        return str(cid)


def available_models():
    """列出可选模型（按速度/精度排序）"""
    base = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # AutoLabel_Tool
    project_root = os.path.dirname(base)                                # BananaVision_Lab
    banana = os.path.join(project_root, 'Banana_Ripeness', 'runs', 'banana', 'weights', 'best.pt')
    local_n = os.path.join(project_root, 'Banana_Ripeness', 'yolov8n.pt')
    items = []
    if os.path.exists(banana):
        items.append(('自训练-香蕉成熟度 best.pt（4类，最快）', banana))
    if os.path.exists(local_n):
        items.append(('YOLOv8n 通用（COCO 80类，已下载）', local_n))
    items += [
        ('YOLOv8s 通用（精度↑，首次需下载约22MB）', 'yolov8s.pt'),
        ('YOLOv8m 通用（推荐平衡，首次下载约50MB）', 'yolov8m.pt'),
        ('YOLOv8l 通用（高精度，下载约87MB，CPU较慢）', 'yolov8l.pt'),
        ('YOLOv8x 通用（最高精度，下载约131MB，CPU很慢）', 'yolov8x.pt'),
    ]
    return items
