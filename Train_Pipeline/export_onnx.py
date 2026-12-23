# -*- coding: utf-8 -*-
"""模型导出：best.pt -> Serve_API/model.onnx（输入固定 416×416），并写入 model_meta.json。

用法（项目根目录下）：
    python Train_Pipeline/export_onnx.py

说明：新模型训练 imgsz=416，因此 ONNX 也按 416 导出，服务端与小程序的预处理尺寸
都由 Serve_API/main.py / miniprogram/utils/detector.js 的 INPUT_SIZE / SIZE 保持一致。
逐图 PT vs ONNX 一致性校验见 Train_Pipeline/validate_onnx.py。
"""
import hashlib
import json
import shutil
import sys
import time
from datetime import datetime
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
PROJECT = BASE_DIR.parent
WEIGHTS = PROJECT / 'Banana_Ripeness' / 'runs' / 'banana' / 'weights' / 'best.pt'
OUT = PROJECT / 'Serve_API' / 'model.onnx'
META = PROJECT / 'Serve_API' / 'model_meta.json'
IMGSZ = 416
CLASS_NAMES = {0: 'unripe', 1: 'ripe', 2: 'overripe', 3: 'rotten'}


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def main():
    from ultralytics import YOLO

    if not WEIGHTS.is_file():
        raise SystemExit('找不到权重: %s' % WEIGHTS)
    model = YOLO(str(WEIGHTS))
    t0 = time.time()
    exported = Path(model.export(format='onnx', imgsz=IMGSZ, device='cpu', simplify=False))
    print('导出完成: %s (%.1fs)' % (exported, time.time() - t0))

    OUT.parent.mkdir(parents=True, exist_ok=True)
    if OUT.exists():
        OUT.unlink()
    shutil.move(str(exported), str(OUT))
    sha = sha256_of(OUT)
    meta = {
        'model_version': sha[:12],
        'sha256': sha,
        'size_bytes': OUT.stat().st_size,
        'size_mb': round(OUT.stat().st_size / 1e6, 2),
        'input_size': IMGSZ,
        'anchors': sum((IMGSZ // s) ** 2 for s in (8, 16, 32)),
        'classes': CLASS_NAMES,
        'weights': str(WEIGHTS.relative_to(PROJECT)).replace('\\', '/'),
        'weights_sha256': sha256_of(WEIGHTS),
        'exported_at': datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
        'simplify': False,
    }
    META.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding='utf-8')
    print('已放置:', OUT, '大小 %.2f MB' % meta['size_mb'])
    print('model_version:', meta['model_version'], '| input:', IMGSZ, '| anchors:', meta['anchors'])
    print('已写入:', META)


if __name__ == '__main__':
    main()