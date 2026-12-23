# -*- coding: utf-8 -*-
"""
把 YOLO 标注建成 sqlite 库，用 SQL 做统计。
只用标准库（sqlite3 / csv / pathlib），不需要 pandas。

用法：
    python 分析/build_db.py
输出：
    分析/banana.db        数据库（可删，随时重建）
    分析/查询结果.md      每条 SQL 的结果
"""
import os
import sqlite3
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, 'Banana_Ripeness', 'dataset')
DB = os.path.join(ROOT, '分析', 'banana.db')
OUT_MD = os.path.join(ROOT, '分析', '查询结果.md')

CLASSES = {0: 'unripe', 1: 'ripe', 2: 'overripe', 3: 'rotten'}

SCHEMA = """
DROP TABLE IF EXISTS boxes;
DROP TABLE IF EXISTS images;

CREATE TABLE images (
    id     INTEGER PRIMARY KEY,
    split  TEXT NOT NULL,        -- train / valid / test
    name   TEXT NOT NULL,        -- 图片文件名（不含扩展名）
    UNIQUE(split, name)
);

CREATE TABLE boxes (
    id       INTEGER PRIMARY KEY,
    image_id INTEGER NOT NULL REFERENCES images(id),
    cls      INTEGER NOT NULL,   -- 0..3
    cx REAL, cy REAL, w REAL, h REAL,
    area     REAL                -- 归一化面积 = w * h
);

CREATE INDEX idx_boxes_image ON boxes(image_id);
CREATE INDEX idx_boxes_cls   ON boxes(cls);
"""

QUERIES = [
    ('每类框数与占比', """
        SELECT cls,
               CASE cls WHEN 0 THEN 'unripe' WHEN 1 THEN 'ripe'
                        WHEN 2 THEN 'overripe' ELSE 'rotten' END AS name,
               COUNT(*) AS n,
               ROUND(COUNT(*) * 100.0 / (SELECT COUNT(*) FROM boxes), 1) AS pct
        FROM boxes GROUP BY cls ORDER BY cls;
    """),
    ('各子集图片数与框数', """
        SELECT i.split,
               COUNT(DISTINCT i.id) AS images,
               COUNT(b.id)          AS boxes,
               ROUND(COUNT(b.id) * 1.0 / COUNT(DISTINCT i.id), 2) AS boxes_per_image
        FROM images i LEFT JOIN boxes b ON b.image_id = i.id
        GROUP BY i.split;
    """),
    ('框面积分布（分位）', """
        WITH s AS (SELECT area FROM boxes ORDER BY area),
        n AS (SELECT COUNT(*) AS c FROM s)
        SELECT
          (SELECT ROUND(area,3) FROM s LIMIT 1)                                  AS p0,
          (SELECT ROUND(area,3) FROM s LIMIT 1 OFFSET (SELECT c/2 FROM n))        AS p50,
          (SELECT ROUND(area,3) FROM s LIMIT 1 OFFSET (SELECT c*9/10 FROM n))     AS p90,
          (SELECT ROUND(area,3) FROM s LIMIT 1 OFFSET (SELECT c*95/100 FROM n))   AS p95,
          (SELECT ROUND(area,3) FROM s ORDER BY area DESC LIMIT 1)                AS p100;
    """),
    ('不同阈值下的“超大框”命中数（阈值敏感度）', """
        SELECT thr,
               SUM(CASE WHEN area > thr THEN 1 ELSE 0 END) AS hits,
               ROUND(SUM(CASE WHEN area > thr THEN 1 ELSE 0 END) * 100.0 / COUNT(*), 1) AS pct
        FROM (SELECT area, 0.80 AS thr FROM boxes
              UNION ALL SELECT area, 0.85 FROM boxes
              UNION ALL SELECT area, 0.90 FROM boxes
              UNION ALL SELECT area, 0.92 FROM boxes
              UNION ALL SELECT area, 0.95 FROM boxes)
        GROUP BY thr ORDER BY thr;
    """),
    ('各类框面积均值（判断类别是否混进异常框）', """
        SELECT CASE cls WHEN 0 THEN 'unripe' WHEN 1 THEN 'ripe'
                        WHEN 2 THEN 'overripe' ELSE 'rotten' END AS name,
               COUNT(*) AS n,
               ROUND(AVG(area),3) AS avg_area,
               ROUND(MIN(area),3) AS min_area,
               ROUND(MAX(area),3) AS max_area
        FROM boxes GROUP BY cls ORDER BY cls;
    """),
    ('框中心点是否偏向画面某一区域', """
        SELECT
          ROUND(AVG(cx),3) AS avg_cx, ROUND(AVG(cy),3) AS avg_cy,
          SUM(CASE WHEN cx BETWEEN 0.4 AND 0.6 THEN 1 ELSE 0 END) AS center_x,
          SUM(CASE WHEN cy BETWEEN 0.4 AND 0.6 THEN 1 ELSE 0 END) AS center_y,
          COUNT(*) AS total
        FROM boxes;
    """),
    ('面积超过 0.95 的图片清单（质检问题图）', """
        SELECT i.split, i.name, b.cls,
               CASE b.cls WHEN 0 THEN 'unripe' WHEN 1 THEN 'ripe'
                          WHEN 2 THEN 'overripe' ELSE 'rotten' END AS name_cn,
               ROUND(b.area,3) AS area
        FROM boxes b JOIN images i ON i.id = b.image_id
        WHERE b.area > 0.95
        ORDER BY b.area DESC;
    """),
]


def build():
    con = sqlite3.connect(DB)
    con.executescript(SCHEMA)
    n_img = n_box = 0
    for split in ('train', 'valid', 'test'):
        img_dir = os.path.join(DATA, split, 'images')
        lab_dir = os.path.join(DATA, split, 'labels')
        if not os.path.isdir(img_dir):
            continue
        for fn in sorted(os.listdir(img_dir)):
            stem, ext = os.path.splitext(fn)
            if ext.lower() not in ('.jpg', '.jpeg', '.png', '.bmp', '.webp'):
                continue
            cur = con.execute('INSERT OR IGNORE INTO images(split,name) VALUES(?,?)', (split, stem))
            img_id = cur.lastrowid or con.execute(
                'SELECT id FROM images WHERE split=? AND name=?', (split, stem)).fetchone()[0]
            n_img += 1
            lp = os.path.join(lab_dir, stem + '.txt')
            if not os.path.exists(lp):
                continue
            with open(lp, encoding='utf-8', errors='ignore') as f:
                for line in f:
                    p = line.split()
                    if len(p) < 5:
                        continue
                    try:
                        cls = int(float(p[0])); cx, cy, w, h = map(float, p[1:5])
                    except ValueError:
                        continue
                    con.execute('INSERT INTO boxes(image_id,cls,cx,cy,w,h,area) VALUES(?,?,?,?,?,?,?)',
                                (img_id, cls, cx, cy, w, h, w * h))
                    n_box += 1
    con.commit()
    print('入库：图片 %d 张，框 %d 个 -> %s' % (n_img, n_box, DB))
    return con


def report(con):
    lines = ['# SQL 查询结果', '', '数据源：`Banana_Ripeness/dataset`（train/valid/test），库文件 `分析/banana.db`', '']
    for title, sql in QUERIES:
        cur = con.execute(sql)
        cols = [d[0] for d in cur.description]
        rows = cur.fetchall()
        lines.append('## %s' % title)
        lines.append('')
        lines.append('| ' + ' | '.join(cols) + ' |')
        lines.append('|' + '|'.join(['---'] * len(cols)) + '|')
        for r in rows:
            lines.append('| ' + ' | '.join('' if v is None else str(v) for v in r) + ' |')
        lines.append('')
        print('\n== %s ==' % title)
        print(' | '.join(cols))
        for r in rows:
            print(' | '.join('' if v is None else str(v) for v in r))
    with open(OUT_MD, 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines))
    print('\n结果写入', OUT_MD)


if __name__ == '__main__':
    os.makedirs(os.path.join(ROOT, '分析'), exist_ok=True)
    con = build()
    report(con)
    con.close()
