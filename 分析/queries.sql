-- 香蕉成熟度数据集 · 统计分析 SQL
-- 配合 分析/build_db.py 使用（该脚本会建库并逐条执行本文件的查询）
-- 库结构：images(id, split, name) / boxes(id, image_id, cls, cx, cy, w, h, area)

-- 1. 每类框数与占比（检查类别均衡）
SELECT cls,
       CASE cls WHEN 0 THEN 'unripe' WHEN 1 THEN 'ripe'
                WHEN 2 THEN 'overripe' ELSE 'rotten' END AS name,
       COUNT(*) AS n,
       ROUND(COUNT(*) * 100.0 / (SELECT COUNT(*) FROM boxes), 1) AS pct
FROM boxes
GROUP BY cls
ORDER BY cls;

-- 2. 各子集图片数与框数（检查是否有图没标注）
SELECT i.split,
       COUNT(DISTINCT i.id) AS images,
       COUNT(b.id)          AS boxes,
       ROUND(COUNT(b.id) * 1.0 / COUNT(DISTINCT i.id), 2) AS boxes_per_image
FROM images i
LEFT JOIN boxes b ON b.image_id = i.id
GROUP BY i.split;

-- 3. 框面积分位（SQLite 没有 percentile 函数，用 ORDER BY + LIMIT/OFFSET 代替）
WITH s AS (SELECT area FROM boxes ORDER BY area),
     n AS (SELECT COUNT(*) AS c FROM s)
SELECT
  (SELECT ROUND(area,3) FROM s LIMIT 1)                                AS p0,
  (SELECT ROUND(area,3) FROM s LIMIT 1 OFFSET (SELECT c/2   FROM n))   AS p50,
  (SELECT ROUND(area,3) FROM s LIMIT 1 OFFSET (SELECT c*9/10 FROM n))  AS p90,
  (SELECT ROUND(area,3) FROM s LIMIT 1 OFFSET (SELECT c*95/100 FROM n)) AS p95,
  (SELECT ROUND(area,3) FROM s ORDER BY area DESC LIMIT 1)             AS p100;

-- 4. 阈值敏感度：同一批框在不同阈值下有多少被判为"超大框"
SELECT thr,
       SUM(CASE WHEN area > thr THEN 1 ELSE 0 END) AS hits,
       ROUND(SUM(CASE WHEN area > thr THEN 1 ELSE 0 END) * 100.0 / COUNT(*), 1) AS pct
FROM (SELECT area, 0.80 AS thr FROM boxes
      UNION ALL SELECT area, 0.85 FROM boxes
      UNION ALL SELECT area, 0.90 FROM boxes
      UNION ALL SELECT area, 0.92 FROM boxes)
GROUP BY thr
ORDER BY thr;

-- 5. 各类面积均值（看是否存在"类别—尺度"耦合）
SELECT CASE cls WHEN 0 THEN 'unripe' WHEN 1 THEN 'ripe'
                WHEN 2 THEN 'overripe' ELSE 'rotten' END AS name,
       COUNT(*)         AS n,
       ROUND(AVG(area),3) AS avg_area,
       ROUND(MIN(area),3) AS min_area,
       ROUND(MAX(area),3) AS max_area
FROM boxes
GROUP BY cls
ORDER BY cls;

-- 6. 目标是否偏向画面某个区域（看构图一致性）
SELECT
  ROUND(AVG(cx),3) AS avg_cx,
  ROUND(AVG(cy),3) AS avg_cy,
  SUM(CASE WHEN cx BETWEEN 0.4 AND 0.6 THEN 1 ELSE 0 END) AS center_x,
  SUM(CASE WHEN cy BETWEEN 0.4 AND 0.6 THEN 1 ELSE 0 END) AS center_y,
  COUNT(*) AS total
FROM boxes;

-- 7. 面积超过 0.92 的问题图清单（交给人工复核）
SELECT i.split, i.name, b.cls,
       CASE b.cls WHEN 0 THEN 'unripe' WHEN 1 THEN 'ripe'
                  WHEN 2 THEN 'overripe' ELSE 'rotten' END AS name_cn,
       ROUND(b.area,3) AS area
FROM boxes b
JOIN images i ON i.id = b.image_id
WHERE b.area > 0.92
ORDER BY b.area DESC;
