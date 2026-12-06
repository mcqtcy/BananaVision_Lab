"""香蕉成熟度分拣：YOLO 检测 + PyQt5 界面 + QTimer 图片轮播

运行前先激活环境：conda activate Fruit_env
然后：python Fruit_sorting.py

依赖：train.py 先跑完，生成 runs/banana/weights/best.pt
"""

import os
import sys
from pathlib import Path

from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtGui import QImage, QPixmap, QPainter, QColor, QFont
from PyQt5.QtWidgets import (
    QApplication, QWidget, QMainWindow, QLabel, QPushButton,
    QFileDialog, QVBoxLayout, QHBoxLayout, QMessageBox
)

from ultralytics import YOLO

# 所有路径都在 D 盘项目目录内
BASE_DIR = Path(__file__).resolve().parent
MODEL_PATH = BASE_DIR / 'runs' / 'banana' / 'weights' / 'best.pt'

# 类别中文名（顺序和 data.yaml 一致）
CLASS_ZH = {
    0: '未成熟 (unripe)',
    1: '成熟 (ripe)',
    2: '过熟 (overripe)',
    3: '腐烂 (rotten)',
}


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle('香蕉成熟度分拣')
        self.setGeometry(500, 200, 900, 700)

        # 状态变量
        self.model = None
        self.image_files = []       # 当前轮播的图片路径列表
        self.current_index = 0      # 当前显示的下标
        self.current_result = ''    # 当前检测结果文字

        self.ui_init()

        # 定时器：每 2 秒切下一张
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.show_next_image)

        self.load_model()

    # ---------- 界面搭建 ----------
    def ui_init(self):
        # 显示图片的标签
        self.image_label = QLabel('请先选择图片或文件夹')
        self.image_label.setAlignment(Qt.AlignCenter)
        self.image_label.setMinimumSize(640, 480)
        self.image_label.setStyleSheet(
            'border: 1px solid #999; background: #f5f5f5; font-size: 16px;'
        )

        # 显示检测结果的标签
        self.result_label = QLabel('检测结果：等待中...')
        self.result_label.setAlignment(Qt.AlignCenter)
        self.result_label.setStyleSheet('font-size: 16px; color: #c0392b;')

        # 按钮
        self.btn_image = QPushButton('选择图片')
        self.btn_folder = QPushButton('选择文件夹（轮播）')
        self.btn_toggle = QPushButton('开始轮播')
        self.btn_stop = QPushButton('停止')
        self.btn_image.clicked.connect(self.open_image)
        self.btn_folder.clicked.connect(self.open_folder)
        self.btn_toggle.clicked.connect(self.toggle_play)
        self.btn_stop.clicked.connect(self.stop_play)

        btn_row = QHBoxLayout()
        btn_row.addWidget(self.btn_image)
        btn_row.addWidget(self.btn_folder)
        btn_row.addWidget(self.btn_toggle)
        btn_row.addWidget(self.btn_stop)

        main_layout = QVBoxLayout()
        main_layout.addWidget(self.image_label, 1)
        main_layout.addWidget(self.result_label)
        main_layout.addLayout(btn_row)

        container = QWidget()
        container.setLayout(main_layout)
        self.setCentralWidget(container)

    # ---------- 加载模型 ----------
    def load_model(self):
        if not MODEL_PATH.exists():
            QMessageBox.warning(
                self, '缺少模型',
                f'没找到训练好的模型：\n{MODEL_PATH}\n\n'
                '请先运行 train.py 完成训练，再打开本程序。'
            )
            self.result_label.setText('检测结果：未加载模型，仅可浏览图片')
            return
        try:
            self.model = YOLO(str(MODEL_PATH))
            self.result_label.setText('检测结果：模型已加载，请选择图片')
        except Exception as e:
            QMessageBox.critical(self, '模型加载失败', str(e))
            self.result_label.setText('检测结果：模型加载失败')

    # ---------- 选择图片 / 文件夹 ----------
    def open_image(self):
        path, _ = QFileDialog.getOpenFileName(
            self, '选择图片', str(BASE_DIR),
            '图片文件 (*.jpg *.jpeg *.png *.bmp);;所有文件 (*)'
        )
        if not path:
            return
        self.stop_play()
        self.image_files = [path]
        self.current_index = 0
        self.show_current_image()

    def open_folder(self):
        folder = QFileDialog.getExistingDirectory(self, '选择文件夹', str(BASE_DIR))
        if not folder:
            return
        self.image_files = [
            os.path.join(folder, f) for f in os.listdir(folder)
            if f.lower().endswith(('.jpg', '.jpeg', '.png', '.bmp'))
        ]
        if not self.image_files:
            QMessageBox.information(self, '提示', '这个文件夹里没有图片')
            return
        self.current_index = 0
        self.show_current_image()
        self.timer.start(2000)          # 每 2 秒切一张
        self.btn_toggle.setText('暂停轮播')

    # ---------- 轮播控制 ----------
    def toggle_play(self):
        if not self.image_files:
            QMessageBox.information(self, '提示', '请先选择图片或文件夹')
            return
        if self.timer.isActive():
            self.timer.stop()
            self.btn_toggle.setText('继续轮播')
        else:
            self.timer.start(2000)
            self.btn_toggle.setText('暂停轮播')

    def stop_play(self):
        self.timer.stop()
        self.btn_toggle.setText('开始轮播')

    def show_next_image(self):
        if not self.image_files:
            return
        self.current_index = (self.current_index + 1) % len(self.image_files)
        self.show_current_image()

    # ---------- 显示 + 检测 ----------
    def show_current_image(self):
        if not self.image_files:
            return
        path = self.image_files[self.current_index]
        pixmap = QPixmap(path)
        if pixmap.isNull():
            self.result_label.setText(f'检测结果：图片打不开 {path}')
            return

        # 按标签大小等比缩放显示
        scaled = pixmap.scaled(
            self.image_label.width() - 10,
            self.image_label.height() - 10,
            Qt.KeepAspectRatio, Qt.SmoothTransformation
        )
        self.image_label.setPixmap(scaled)

        # 检测
        if self.model is None:
            self.result_label.setText('检测结果：未加载模型')
            return

        try:
            results = self.model(path, verbose=False)
        except Exception as e:
            self.result_label.setText(f'检测结果：推理出错 {e}')
            return

        boxes = results[0].boxes
        if boxes is None or len(boxes) == 0:
            self.current_result = '未检测到香蕉'
        else:
            texts = []
            for box in boxes:
                cls_id = int(box.cls.item())
                conf = float(box.conf.item())
                name = CLASS_ZH.get(cls_id, str(cls_id))
                texts.append(f'{name}  {conf:.0%}')
            self.current_result = '；'.join(texts)

        self.result_label.setText(
            f'检测结果：{self.current_result}   '
            f'({self.current_index + 1}/{len(self.image_files)})'
        )

        # 把检测框画到图片上
        try:
            from PIL import Image, ImageDraw
            img = Image.open(path).convert('RGB')
            # 原图 -> 显示缩放的映射
            sx = scaled.width() / img.width
            sy = scaled.height() / img.height
            draw = ImageDraw.Draw(img)
            for box in boxes:
                x1, y1, x2, y2 = [float(v) for v in box.xyxy[0]]
                cls_id = int(box.cls.item())
                draw.rectangle([x1, y1, x2, y2], outline='red', width=3)
                draw.text(
                    (x1, max(0, y1 - 20)),
                    CLASS_ZH.get(cls_id, str(cls_id)),
                    fill='red'
                )
            shown = img.resize((scaled.width(), scaled.height()))
            qimg = QImage(
                shown.tobytes(), shown.width(), shown.height(),
                shown.width() * 3, QImage.Format_RGB888
            )
            self.image_label.setPixmap(QPixmap.fromImage(qimg))
        except Exception:
            pass    # 画框失败不影响检测文字显示


if __name__ == '__main__':
    app = QApplication(sys.argv)
    window = MainWindow()
    window.show()
    sys.exit(app.exec())
