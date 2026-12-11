-- ============================================================
-- 香蕉数据集 · 数据仓库分层示例（ODS → DWD → ADS）
-- 库：分析/banana.db（SQLite）
-- 用法：sqlite3 banana.db < warehouse_layers.sql
-- 说明：ODS 尽量还原原始标注、不做加工；DWD 做清洗与打宽；
--       ADS 面向"看板/报表"做聚合，一个指标宽表供 BI 直接取。
-- ============================================================

-- ---------- ODS：贴源层，保留原始结构，只做类型规整 ----------
DROP TABLE IF EXISTS ods_images;
CREATE TABLE ods_images AS
SELECT id            AS image_id,
       split,
       name,
       CAST(substr(split, 1, 1) AS TEXT) AS split_flag  -- 原始字段照搬，不加业务含义
FROM images;

DROP TABLE IF EXISTS ods_boxes;
CREATE TABLE ods_boxes AS
SELECT id       AS box_id,
       image_id,
       cls      AS cls_raw,
       cx, cy, w, h,
       area
FROM boxes;

-- ---------- DWD：明细层，清洗 + 打宽 + 关联维度 ----------
DROP TABLE IF EXISTS dwd_box_detail;
CREATE TABLE dwd_box_detail AS
SELECT b.box_id,
       b.image_id,
       i.split,
       i.name              AS image_name,
       b.cls_raw           AS cls_id,
       CASE b.cls_raw
            WHEN 0 THEN 'unripe'
            WHEN 1 THEN 'ripe'
            WHEN 2 THEN 'overripe'
            WHEN 3 THEN 'rotten'
            ELSE 'unknown' END                     AS cls_name,
       ROUND(b.cx, 4) AS cx,
       ROUND(b.cy, 4) AS cy,
       ROUND(b.w, 4)  AS w,
       ROUND(b.h, 4)  AS h,
       ROUND(b.area, 4) AS area,
       -- 派生指标：面积分档，供看板做直方图
       CASE
         WHEN b.area < 0.60 THEN 'small'
         WHEN b.area < 0.80 THEN 'medium'
         WHEN b.area < 0.92 THEN 'large'
         ELSE 'oversize' END                      AS area_band,
       -- 派生指标：是否落在画面中央区（0.4~0.6），衡量构图一致性
       CASE WHEN b.cx BETWEEN 0.4 AND 0.6
             AND b.cy BETWEEN 0.4 AND 0.6 THEN 1 ELSE 0 END AS is_center
FROM ods_boxes b
JOIN ods_images i ON i.image_id = b.image_id;

-- 数据质量校验视图（DWD 层）：只查空值/越界/重复
DROP VIEW IF EXISTS dwd_dq_check;
CREATE VIEW dwd_dq_check AS
SELECT
  (SELECT COUNT(*) FROM dwd_box_detail WHERE cls_name = 'unknown')        AS cls_out_of_range,
  (SELECT COUNT(*) FROM dwd_box_detail WHERE area <= 0 OR area > 1)       AS area_invalid,
  (SELECT COUNT(*) FROM dwd_box_detail
     WHERE cx < 0 OR cx > 1 OR cy < 0 OR cy > 1 OR w <= 0 OR h <= 0)      AS coord_invalid,
  (SELECT COUNT(*) FROM (SELECT image_id, cls_id, COUNT(*) c
      FROM dwd_box_detail GROUP BY image_id, cls_id HAVING c > 1))        AS dup_same_class,
  (SELECT COUNT(*) FROM dwd_box_detail)                                   AS total_rows;

-- ---------- ADS：应用层，直接供看板/报表 ----------
-- 指标 1：类别分布（对应看板"类别均衡"卡）
DROP TABLE IF EXISTS ads_class_distribution;
CREATE TABLE ads_class_distribution AS
SELECT cls_id, cls_name,
       COUNT(*) AS box_cnt,
       ROUND(COUNT(*) * 100.0 / (SELECT COUNT(*) FROM dwd_box_detail), 1) AS pct,
       ROUND(AVG(area), 3) AS avg_area
FROM dwd_box_detail
GROUP BY cls_id, cls_name
ORDER BY cls_id;

-- 指标 2：子集划分（对应"测试集过小"风险卡）
DROP TABLE IF EXISTS ads_split_summary;
CREATE TABLE ads_split_summary AS
SELECT split,
       COUNT(DISTINCT image_id) AS image_cnt,
       COUNT(*)                 AS box_cnt
FROM dwd_box_detail
GROUP BY split
ORDER BY split;

-- 指标 3：面积分档（对应面积分位/直方图）
DROP TABLE IF EXISTS ads_area_band;
CREATE TABLE ads_area_band AS
SELECT area_band, COUNT(*) AS cnt
FROM dwd_box_detail
GROUP BY area_band
ORDER BY CASE area_band WHEN 'small' THEN 1 WHEN 'medium' THEN 2
                        WHEN 'large' THEN 3 ELSE 4 END;

-- 指标 4：构图集中度（对应"目标都在正中"卡；横/纵分开算，与看板同口径）
DROP TABLE IF EXISTS ads_composition;
CREATE TABLE ads_composition AS
SELECT COUNT(*) AS total_box,
       SUM(is_center) AS center_both,                       -- 横纵同时居中
       ROUND(SUM(is_center) * 100.0 / COUNT(*), 1) AS both_pct,
       SUM(CASE WHEN cx BETWEEN 0.4 AND 0.6 THEN 1 ELSE 0 END) AS center_x,
       ROUND(SUM(CASE WHEN cx BETWEEN 0.4 AND 0.6 THEN 1 ELSE 0 END) * 100.0 / COUNT(*), 1) AS x_pct,
       SUM(CASE WHEN cy BETWEEN 0.4 AND 0.6 THEN 1 ELSE 0 END) AS center_y,
       ROUND(SUM(CASE WHEN cy BETWEEN 0.4 AND 0.6 THEN 1 ELSE 0 END) * 100.0 / COUNT(*), 1) AS y_pct,
       ROUND(AVG(cx), 3) AS avg_cx,
       ROUND(AVG(cy), 3) AS avg_cy
FROM dwd_box_detail;

-- 指标 5：阈值敏感度（对应"0.80→0.92"卡；阈值参数放 ADS 而非写死）
DROP TABLE IF EXISTS ads_threshold_scan;
CREATE TABLE ads_threshold_scan AS
WITH params AS (
  SELECT 0.80 AS thr UNION ALL SELECT 0.85 UNION ALL
  SELECT 0.90 UNION ALL SELECT 0.92
)
SELECT p.thr,
       SUM(CASE WHEN d.area > p.thr THEN 1 ELSE 0 END) AS oversize_hits,
       ROUND(SUM(CASE WHEN d.area > p.thr THEN 1 ELSE 0 END) * 100.0
             / (SELECT COUNT(*) FROM dwd_box_detail), 1) AS hit_pct
FROM params p, dwd_box_detail d
GROUP BY p.thr
ORDER BY p.thr;

-- ---------- 自检：跑完看这几张 ADS 表 ----------
SELECT '--- ads_class_distribution ---' AS section;
SELECT * FROM ads_class_distribution;
SELECT '--- ads_split_summary ---' AS section;
SELECT * FROM ads_split_summary;
SELECT '--- ads_area_band ---' AS section;
SELECT * FROM ads_area_band;
SELECT '--- ads_composition ---' AS section;
SELECT * FROM ads_composition;
SELECT '--- ads_threshold_scan ---' AS section;
SELECT * FROM ads_threshold_scan;
SELECT '--- dwd_dq_check ---' AS section;
SELECT * FROM dwd_dq_check;
