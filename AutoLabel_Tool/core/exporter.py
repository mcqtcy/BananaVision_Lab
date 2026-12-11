# -*- coding: utf-8 -*-
"""
导出模块
  - to_coco   : 转 COCO 格式 JSON（标注公司对接平台通用格式）
  - to_csv    : 质检报告 CSV，可直接给组长/客户看
  - to_html   : 质检报告 HTML（可视化，可直接归档或附在周报里）
"""
import os
import json
import csv
import datetime


def _img_size(path):
    """用 PIL 读图片宽高，失败则返回 (640, 640)"""
    try:
        from PIL import Image
        with Image.open(path) as im:
            return im.width, im.height
    except Exception:
        return 640, 640


def to_coco(scan_result, images_dir, class_names=None, out_path='output/annotations_coco.json'):
    """把 scan_result 转成 COCO JSON"""
    images, annotations = [], []
    ann_id = 1
    cat_set = sorted(scan_result['class_dist'].keys())

    for img_id, item in enumerate(scan_result['images'], start=1):
        w, h = _img_size(os.path.join(images_dir, item['name']))
        images.append({'id': img_id, 'file_name': item['name'], 'width': w, 'height': h})
        for box in item['boxes']:
            c, cx, cy, bw, bh = box
            x = (cx - bw / 2) * w
            y = (cy - bh / 2) * h
            annotations.append({
                'id': ann_id, 'image_id': img_id, 'category_id': int(c) + 1,
                'bbox': [round(x, 2), round(y, 2), round(bw * w, 2), round(bh * h, 2)],
                'area': round(bw * w * bh * h, 2), 'iscrowd': 0})
            ann_id += 1

    categories = []
    for cid in cat_set:
        name = class_names[cid] if class_names and cid < len(class_names) else 'class_%d' % cid
        categories.append({'id': int(cid) + 1, 'name': name, 'supercategory': 'object'})

    coco = {'info': {'description': 'AutoLabel Tool export',
                     'date_created': datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')},
            'images': images, 'annotations': annotations, 'categories': categories}

    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    with open(out_path, 'w', encoding='utf-8') as f:
        json.dump(coco, f, ensure_ascii=False, indent=2)
    return out_path, len(images), len(annotations)


def to_csv(scan_result, out_path='output/质检报告.csv'):
    """逐条问题清单 CSV"""
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    with open(out_path, 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.writer(f)
        w.writerow(['图片', '问题类型', '严重程度', '说明'])
        for it in scan_result['issues_flat']:
            w.writerow([it['image'], it['type'], it['level'], it['msg']])
    return out_path, len(scan_result['issues_flat'])


def to_html(scan_result, images_dir, out_path='output/质检报告.html'):
    """生成可视化质检报告（可直接归档或附在周报里）"""
    s = scan_result['summary']
    cd = scan_result['class_dist']
    rows = ''.join(
        '<tr><td>%s</td><td>%s</td><td class="%s">%s</td><td>%s</td></tr>' %
        (it['image'], it['type'], 'lv-high' if it['level'] == '高' else (
            'lv-mid' if it['level'] == '中' else 'lv-low'), it['level'], it['msg'])
        for it in scan_result['issues_flat'][:300])

    bars = ''
    mx = max(cd.values()) if cd else 1
    for cid, cnt in sorted(cd.items()):
        pct = cnt / mx * 100
        bars += ('<div class="bar-row"><span class="bar-label">class %d</span>'
                 '<div class="bar"><i style="width:%.1f%%"></i></div>'
                 '<span class="bar-val">%d</span></div>') % (cid, pct, cnt)

    html = """<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8">
<title>数据标注质检报告</title>
<style>
body{font-family:-apple-system,"Microsoft YaHei",sans-serif;background:#f5f7fa;margin:0;padding:32px;color:#1f2d3d}
.wrap{max-width:1080px;margin:0 auto}
h1{font-size:24px;margin:0 0 4px}
.sub{color:#8492a6;font-size:13px;margin-bottom:24px}
.cards{display:grid;grid-template-columns:repeat(4,1fr);gap:14px;margin-bottom:26px}
.card{background:#fff;border-radius:10px;padding:18px;box-shadow:0 1px 4px rgba(0,0,0,.06)}
.card .n{font-size:28px;font-weight:700;color:#1f4e79}
.card .t{font-size:12px;color:#8492a6;margin-top:4px}
.card.ok .n{color:#22a06b}.card.warn .n{color:#e6a23c}
.panel{background:#fff;border-radius:10px;padding:20px;margin-bottom:20px;box-shadow:0 1px 4px rgba(0,0,0,.06)}
.panel h2{font-size:15px;margin:0 0 14px;border-left:3px solid #1f4e79;padding-left:10px}
table{width:100%%;border-collapse:collapse;font-size:13px}
th{background:#f0f4f9;text-align:left;padding:9px;font-weight:600;color:#4a5a6a}
td{padding:8px 9px;border-bottom:1px solid #eef2f6}
.lv-high{color:#e04b4b;font-weight:600}.lv-mid{color:#e6a23c}.lv-low{color:#8492a6}
.bar-row{display:flex;align-items:center;gap:10px;margin:7px 0;font-size:13px}
.bar-label{width:70px;color:#4a5a6a}.bar{flex:1;background:#eef2f6;height:14px;border-radius:7px;overflow:hidden}
.bar i{display:block;height:100%%;background:linear-gradient(90deg,#4a90d9,#1f4e79);border-radius:7px}
.bar-val{width:50px;text-align:right;color:#1f4e79;font-weight:600}
</style></head><body><div class="wrap">
<h1>数据标注质检报告</h1>
<div class="sub">数据集：%s ｜ 生成时间：%s</div>
<div class="cards">
<div class="card"><div class="n">%d</div><div class="t">图片总数</div></div>
<div class="card ok"><div class="n">%d%%</div><div class="t">质检通过率</div></div>
<div class="card warn"><div class="n">%d</div><div class="t">问题图片</div></div>
<div class="card"><div class="n">%d</div><div class="t">标注框总数</div></div>
</div>
<div class="panel"><h2>类别分布</h2>%s</div>
<div class="panel"><h2>问题清单（最多显示 300 条）</h2>
<table><tr><th>图片</th><th>问题类型</th><th>程度</th><th>说明</th></tr>%s</table></div>
</div></body></html>""" % (
        os.path.basename(os.path.abspath(images_dir)),
        datetime.datetime.now().strftime('%Y-%m-%d %H:%M'),
        s['total'], s['pass_rate'], s['issue_imgs'], s['boxes'],
        bars or '<div style="color:#8492a6">无数据</div>',
        rows or '<tr><td colspan="4" style="color:#22a06b">未发现问题</td></tr>')

    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    with open(out_path, 'w', encoding='utf-8') as f:
        f.write(html)
    return out_path
