"""香蕉数据集整理：去重 + 分层划分 + 训练集轻量增强。

从 dataset_backup_20261128 读取原始图片（40 张唯一图），
按 MD5 去掉 train/test 之间重复的 3 张，
按类别分层划分 train/valid/test（保证每类都在三个集合里），
训练集做 3 倍增强：原图 + 水平翻转 + 亮度变化（标签同步变换），
最终总量约 100 张、约 1.5MB，不下载任何东西。

运行：/d/Anaconda3/python.exe prepare_data.py
"""

from pathlib import Path
from PIL import Image, ImageEnhance
import hashlib
import random
import shutil

BASE = Path(__file__).resolve().parent
SRC = BASE / 'dataset_backup_20261128'
DST = BASE / 'dataset'
random.seed(42)

CLASSES = [0, 1, 2, 3]


def flip_lines(lines):
    """水平翻转后 x_center -> 1 - x_center，其余不变。"""
    out = []
    for line in lines:
        parts = line.split()
        cls, x, y, w, h = parts[0], *map(float, parts[1:5])
        out.append(f'{cls} {1 - x:.6f} {y:.6f} {w:.6f} {h:.6f}')
    return out


# 1. 收集唯一图（按 MD5 去重，train 优先）
seen = {}
items = []
for split in ['train', 'valid', 'test']:
    img_dir = SRC / split / 'images'
    lbl_dir = SRC / split / 'labels'
    for img in sorted(img_dir.glob('*.png')):
        digest = hashlib.md5(img.read_bytes()).hexdigest()
        if digest in seen:
            continue
        seen[digest] = img
        lbl = lbl_dir / (img.stem + '.txt')
        if not lbl.exists():
            continue
        lines = [l.strip() for l in lbl.read_text(encoding='utf-8').splitlines() if l.strip()]
        if not lines:
            continue
        items.append((img, lines, int(lines[0].split()[0])))

print(f'唯一图片: {len(items)} 张')

# 2. 按类别分层划分（每类至少 1 张 val + 1 张 test）
by_cls = {c: [] for c in CLASSES}
for item in items:
    by_cls[item[2]].append(item)

splits = {'train': [], 'valid': [], 'test': []}
for c, group in by_cls.items():
    random.shuffle(group)
    hold = max(1, len(group) // 8)
    splits['valid'].extend(group[:hold])
    splits['test'].extend(group[hold:hold * 2])
    splits['train'].extend(group[hold * 2:])

for k, v in splits.items():
    dist = {c: sum(1 for x in v if x[2] == c) for c in CLASSES}
    print(f'  {k}: {len(v)} 张, 类别 {dist}')

# 3. 重建目录
if DST.exists():
    shutil.rmtree(DST)
for split in ['train', 'valid', 'test']:
    (DST / split / 'images').mkdir(parents=True)
    (DST / split / 'labels').mkdir(parents=True)

counter = {'train': 0, 'valid': 0, 'test': 0}


def save(img, lines, split, suffix=''):
    counter[split] += 1
    name = f'{split}_{counter[split]:03d}{suffix}'
    img.save(DST / split / 'images' / f'{name}.png')
    (DST / split / 'labels' / f'{name}.txt').write_text('\n'.join(lines) + '\n', encoding='utf-8')


# 4. val / test 原样保存
for split in ['valid', 'test']:
    for img, lines, _ in splits[split]:
        save(Image.open(img).convert('RGB'), lines, split)

# 5. train 3 倍增强：原图 + 水平翻转 + 提亮
for img, lines, _ in splits['train']:
    im = Image.open(img).convert('RGB')
    save(im, lines, 'train', '_o')
    save(im.transpose(Image.FLIP_LEFT_RIGHT), flip_lines(lines), 'train', '_f')
    save(ImageEnhance.Brightness(im).enhance(1.25), lines, 'train', '_b')

print('生成完毕:', counter, '总计', sum(counter.values()), '张')

# 6. 体积统计
total = sum(f.stat().st_size for f in DST.rglob('*') if f.is_file())
print(f'数据集体积: {total / 1024 / 1024:.2f} MB')
