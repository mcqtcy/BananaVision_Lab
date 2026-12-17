# -*- coding: utf-8 -*-
"""API 测试客户端：服务启动后运行，验证 /health 与 /predict"""
import os
import sys
_EXTLIB = r'D:\Pythonproject\_pylibs'
if os.path.isdir(_EXTLIB) and _EXTLIB not in sys.path:
    sys.path.insert(0, _EXTLIB)

import glob
import json

import requests

BASE = 'http://127.0.0.1:8000'

r = requests.get(BASE + '/health', timeout=10)
print('HEALTH:', r.status_code, json.dumps(r.json(), ensure_ascii=False))

TEST_IMG_DIR = os.path.normpath(os.path.join(
    os.path.dirname(os.path.abspath(__file__)), '..', 'Banana_Ripeness', 'dataset', 'test', 'images'))
imgs = sorted(glob.glob(os.path.join(TEST_IMG_DIR, '*.png')))
if not imgs:
    print('没有测试图片'); sys.exit(1)

for p in imgs[:3]:
    with open(p, 'rb') as f:
        r = requests.post(BASE + '/predict', files={'file': (p.split('\\')[-1], f, 'image/png')}, timeout=30)
    d = r.json()
    det = d['detections'][0] if d['num_detections'] else None
    print('PREDICT:', r.status_code, p.split('\\')[-1],
          '->', det['class_name'] if det else '无检出',
          'conf=%s' % det['confidence'] if det else '',
          'time=%sms' % d['inference_ms'])
print('CLIENT OK')
