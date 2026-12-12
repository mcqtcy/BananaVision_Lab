# -*- coding: utf-8 -*-
"""
AutoLabel Tool —— 智能预标注与数据质检平台
==========================================
面向数据标注 / AI 训练师岗位的完整作品：
  1. YOLO 自动预标注（可换模型）
  2. 人工交互式审核（点选删除、保存）
  3. 六类质检规则（空标注/超小框/超大框/越界/重复/类别不均衡）
  4. 一键导出 COCO 标注、CSV 问题清单、HTML 可视化报告
运行环境：Fruit_env（Python 3.8 + ultralytics）
启动：双击 启动.bat
"""
import os
import sys
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from core import quality as Q
from core import exporter as EX
from core.predictor import Predictor, available_models

try:
    from PIL import Image, ImageTk
    HAS_PIL = True
except Exception:
    HAS_PIL = False

COLORS = ['#e04b4b', '#1f8f4e', '#2b6cb0', '#d69e2e', '#805ad5',
          '#dd6b20', '#00838f', '#c2185b', '#5d4037', '#3949ab']
FONT = ('Microsoft YaHei', 9)
FONT_B = ('Microsoft YaHei', 9, 'bold')


class App(object):
    def __init__(self, root):
        self.root = root
        root.title('AutoLabel Tool · 智能预标注与数据质检平台')
        sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
        w, h = min(1420, sw - 60), min(880, sh - 90)
        root.geometry('%dx%d+%d+%d' % (w, h, max(0, (sw - w) // 2), max(0, (sh - h) // 2)))
        root.minsize(min(1040, sw - 40), min(680, sh - 80))

        self.images_dir = ''
        self.data = None            # scan_dataset 结果
        self.cur = -1               # 当前图片索引
        self.tk_img = None
        self.img_w = self.img_h = 0
        self.rects = []             # canvas 矩形 id
        self.selected_box = -1
        self.dirty = False
        self.model_items = available_models()

        self._build_ui()
        self._bind_keys()

    # ---------------- 路径探测 ----------------
    def _default_dataset_dir(self):
        """自动定位演示数据集，避免把开发机的绝对路径写进程序。

        依次找：脚本同目录的 demo_dataset/images、上级的演示目录、demo_dataset 本身。
        都不存在则留空，让用户用「浏览」选择，保证换台机器也能直接跑。
        """
        here = os.path.dirname(os.path.abspath(__file__))
        candidates = [
            os.path.join(here, 'demo_dataset', 'images'),
            os.path.join(here, 'demo_dataset'),
            os.path.join(here, '..', 'dataset', 'train', 'images'),
        ]
        for c in candidates:
            c = os.path.abspath(c)
            if os.path.isdir(c):
                return c
        return ''

    # ---------------- UI ----------------
    def _build_ui(self):
        top = ttk.Frame(self.root, padding=(10, 8))
        top.pack(side=tk.TOP, fill=tk.X)

        ttk.Label(top, text='数据集图片目录：', font=FONT_B).grid(row=0, column=0, sticky='w')
        self.var_dir = tk.StringVar(value=self._default_dataset_dir())
        ttk.Entry(top, textvariable=self.var_dir, width=62, font=FONT).grid(row=0, column=1, padx=4)
        ttk.Button(top, text='浏览', command=self.choose_dir).grid(row=0, column=2)
        ttk.Button(top, text='加载并质检', command=self.load_dataset).grid(row=0, column=3, padx=4)

        ttk.Label(top, text='模型：', font=FONT_B).grid(row=1, column=0, sticky='w', pady=(8, 0))
        self.var_model = tk.StringVar(value=self.model_items[0][0] if self.model_items else '')
        cb = ttk.Combobox(top, textvariable=self.var_model, width=52, state='readonly',
                          values=[x[0] for x in self.model_items], font=FONT)
        cb.grid(row=1, column=1, padx=4, pady=(8, 0), sticky='w')

        ttk.Label(top, text='置信度：', font=FONT_B).grid(row=1, column=2, sticky='e', pady=(8, 0))
        self.var_conf = tk.DoubleVar(value=0.25)
        ttk.Scale(top, from_=0.05, to=0.90, variable=self.var_conf, length=120,
                  command=lambda v: self.lbl_conf.config(text='%.2f' % float(v))
                  ).grid(row=1, column=3, sticky='w', pady=(8, 0))
        self.lbl_conf = ttk.Label(top, text='0.25', font=FONT)
        self.lbl_conf.grid(row=1, column=4, sticky='w', pady=(8, 0))

        btns = ttk.Frame(self.root, padding=(10, 0))
        btns.pack(side=tk.TOP, fill=tk.X)
        self.btn_pred = ttk.Button(btns, text='▶ 开始预标注', command=self.run_predict)
        self.btn_pred.pack(side=tk.LEFT)
        self.var_only_empty = tk.BooleanVar(value=True)
        ttk.Checkbutton(btns, text='仅处理无标注的图片', variable=self.var_only_empty
                        ).pack(side=tk.LEFT, padx=10)
        ttk.Button(btns, text='保存本图 (Ctrl+S)', command=self.save_current).pack(side=tk.LEFT, padx=4)
        ttk.Button(btns, text='导出 COCO', command=self.export_coco).pack(side=tk.LEFT, padx=4)
        ttk.Button(btns, text='导出质检报告', command=self.export_report).pack(side=tk.LEFT, padx=4)
        ttk.Button(btns, text='打开输出目录', command=self.open_output).pack(side=tk.LEFT, padx=4)

        self.var_status = tk.StringVar(value='就绪　｜　选择目录后点「加载并质检」')
        ttk.Label(self.root, textvariable=self.var_status, font=FONT,
                  foreground='#1f4e79').pack(side=tk.TOP, anchor='w', padx=12, pady=4)

        pan = ttk.PanedWindow(self.root, orient=tk.HORIZONTAL)
        pan.pack(fill=tk.BOTH, expand=True, padx=10, pady=(0, 10))

        # 左：图片列表 + 统计
        left = ttk.Frame(pan, width=260)
        ttk.Label(left, text='图片列表（★=有质检问题）', font=FONT_B).pack(anchor='w')
        lf = ttk.Frame(left); lf.pack(fill=tk.BOTH, expand=True)
        sb = ttk.Scrollbar(lf); sb.pack(side=tk.RIGHT, fill=tk.Y)
        self.listbox = tk.Listbox(lf, font=FONT, yscrollcommand=sb.set,
                                  activestyle='none', selectbackground='#cfe3f7',
                                  selectforeground='#1f2d3d')
        self.listbox.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        sb.config(command=self.listbox.yview)
        self.listbox.bind('<<ListboxSelect>>', self.on_select)
        self.txt_stats = tk.Text(left, height=11, font=FONT, bg='#f7f9fc',
                                 relief='flat', wrap='word')
        self.txt_stats.pack(fill=tk.X, pady=(6, 0))
        pan.add(left, weight=0)

        # 中：画布
        mid = ttk.Frame(pan)
        self.canvas = tk.Canvas(mid, bg='#2b2f36', highlightthickness=0)
        self.canvas.pack(fill=tk.BOTH, expand=True)
        self.canvas.bind('<Button-1>', self.on_canvas_click)
        pan.add(mid, weight=1)

        # 右：当前图信息
        right = ttk.Frame(pan, width=340)
        ttk.Label(right, text='当前图片标注 / 问题', font=FONT_B).pack(anchor='w')
        self.txt_info = tk.Text(right, font=FONT, bg='#f7f9fc', relief='flat', wrap='word', width=44)
        self.txt_info.pack(fill=tk.BOTH, expand=True, pady=(4, 6))
        pan.add(right, weight=0)

    def _bind_keys(self):
        self.root.bind('<Control-s>', lambda e: self.save_current())
        self.root.bind('<Left>', lambda e: self.step(-1))
        self.root.bind('<Right>', lambda e: self.step(1))
        self.root.bind('<Delete>', lambda e: self.delete_selected())

    # ---------------- 数据 ----------------
    def choose_dir(self):
        p = filedialog.askdirectory(title='选择图片目录（同级或平行有 labels 目录）')
        if p:
            self.var_dir.set(p)
            self.load_dataset()

    def load_dataset(self):
        d = self.var_dir.get().strip()
        if not os.path.isdir(d):
            messagebox.showerror('路径错误', '目录不存在：\n%s' % d)
            return
        self.images_dir = d
        self.var_status.set('正在扫描数据集...')
        self.root.update_idletasks()
        try:
            self.data = Q.scan_dataset(d)
        except Exception as e:
            messagebox.showerror('扫描失败', str(e))
            return
        self._refresh_list()
        self._refresh_stats()
        if self.data['images']:
            self.show_image(0)
        self.var_status.set('已加载 %d 张图片，%d 个标注框，质检通过率 %.1f%%　｜　labels: %s' % (
            self.data['summary']['total'], self.data['summary']['boxes'],
            self.data['summary']['pass_rate'], self.data['labels_dir']))

    def _refresh_list(self):
        self.listbox.delete(0, tk.END)
        for i, it in enumerate(self.data['images']):
            mark = '★' if it['issues'] else '○'
            self.listbox.insert(tk.END, '%s %03d  %s  %d框' % (
                mark, i + 1, it['stem'][:18], len(it['boxes'])))
            self.listbox.itemconfig(i, foreground='#c0392b' if it['issues'] else '#2d3748')

    def _refresh_stats(self):
        s = self.data['summary']
        lines = [
            '【数据集概览】',
            '图片总数：%d' % s['total'],
            '有标注文件：%d' % s['with_label'],
            '质检通过率：%.1f%%' % s['pass_rate'],
            '问题图片：%d' % s['issue_imgs'],
            '标注框总数：%d' % s['boxes'],
            '平均每图：%.2f 框' % s['avg_boxes'],
            '类别数：%d' % s['class_count'],
        ]
        self.txt_stats.delete('1.0', tk.END)
        self.txt_stats.insert(tk.END, '\n'.join(lines))

    def on_select(self, _evt=None):
        sel = self.listbox.curselection()
        if sel:
            self.show_image(sel[0])

    def step(self, delta):
        if not self.data or not self.data['images']:
            return
        nxt = max(0, min(len(self.data['images']) - 1, self.cur + delta))
        self.show_image(nxt)

    # ---------------- 显示 ----------------
    def show_image(self, idx):
        if not self.data or idx < 0 or idx >= len(self.data['images']):
            return
        if self.dirty:
            self.save_current(silent=True)
        self.cur = idx
        self.selected_box = -1
        item = self.data['images'][idx]

        self.listbox.selection_clear(0, tk.END)
        self.listbox.selection_set(idx)
        self.listbox.see(idx)

        path = os.path.join(self.images_dir, item['name'])
        self.canvas.delete('all')
        self.rects = []
        if HAS_PIL:
            try:
                im = Image.open(path)
                self.img_w, self.img_h = im.width, im.height
                cw = max(300, self.canvas.winfo_width() - 8)
                ch = max(300, self.canvas.winfo_height() - 8)
                im.thumbnail((cw, ch), Image.LANCZOS)
                self.tk_img = ImageTk.PhotoImage(im)
                dx = (self.canvas.winfo_width() - im.width) // 2
                dy = (self.canvas.winfo_height() - im.height) // 2
                self.canvas.create_image(dx, dy, anchor='nw', image=self.tk_img)
                self.ox, self.oy = dx, dy
                self.dw, self.dh = im.width, im.height
            except Exception as e:
                self.canvas.create_text(20, 20, fill='white', anchor='nw', text='图片读取失败: %s' % e)
                self.ox = self.oy = 0; self.dw = self.dh = 1
        else:
            self.canvas.create_text(20, 20, fill='white', anchor='nw', text='未安装 Pillow，无法预览')
            self.ox = self.oy = 0; self.dw = self.dh = 1

        self._draw_boxes()
        self._show_info(item)
        self.dirty = False

    def _draw_boxes(self):
        if not self.data:
            return
        item = self.data['images'][self.cur]
        for i, (c, cx, cy, w, h) in enumerate(item['boxes']):
            x1 = self.ox + (cx - w / 2) * self.dw
            y1 = self.oy + (cy - h / 2) * self.dh
            x2 = self.ox + (cx + w / 2) * self.dw
            y2 = self.oy + (cy + h / 2) * self.dh
            color = COLORS[int(c) % len(COLORS)]
            lw = 3 if i == self.selected_box else 2
            rid = self.canvas.create_rectangle(x1, y1, x2, y2, outline=color, width=lw)
            self.canvas.create_text(x1 + 2, y1 - 8, anchor='w', fill=color, font=('Arial', 8),
                                    text='%d' % int(c))
            self.rects.append((rid, i))

    def on_canvas_click(self, evt):
        if not self.data:
            return
        best, best_area = -1, 1e18
        item = self.data['images'][self.cur]
        for i, (c, cx, cy, w, h) in enumerate(item['boxes']):
            x1 = self.ox + (cx - w / 2) * self.dw
            y1 = self.oy + (cy - h / 2) * self.dh
            x2 = self.ox + (cx + w / 2) * self.dw
            y2 = self.oy + (cy + h / 2) * self.dh
            if x1 <= evt.x <= x2 and y1 <= evt.y <= y2:
                area = (x2 - x1) * (y2 - y1)
                if area < best_area:
                    best, best_area = i, area
        self.selected_box = best
        self.canvas.delete('all')
        self._redraw_image_only()
        self._draw_boxes()

    def _redraw_image_only(self):
        if self.tk_img is not None:
            self.canvas.create_image(self.ox, self.oy, anchor='nw', image=self.tk_img)
        self.rects = []

    def _show_info(self, item):
        lines = ['【文件】%s' % item['name'],
                 '【标注文件】%s.txt' % item['stem'],
                 '【标注框】%d 个' % len(item['boxes'])]
        for i, (c, cx, cy, w, h) in enumerate(item['boxes']):
            tag = ' ← 选中' if i == self.selected_box else ''
            lines.append('  #%d 类别%d  中心(%.2f,%.2f) 宽高(%.3f,%.3f)%s' % (i + 1, c, cx, cy, w, h, tag))
        lines.append('')
        if item['issues']:
            lines.append('【质检问题 %d 条】' % len(item['issues']))
            for it in item['issues']:
                lines.append('  [%s] %s' % (it['level'], it['msg']))
        else:
            lines.append('【质检通过】未发现问题')
        lines.append('')
        lines.append('操作：点框选中 → Delete 删除 → Ctrl+S 保存')
        self.txt_info.delete('1.0', tk.END)
        self.txt_info.insert(tk.END, '\n'.join(lines))

    # ---------------- 编辑 ----------------
    def delete_selected(self):
        if not self.data or self.selected_box < 0:
            self.var_status.set('请先在画布上点选一个框，再按 Delete')
            return
        item = self.data['images'][self.cur]
        if 0 <= self.selected_box < len(item['boxes']):
            item['boxes'].pop(self.selected_box)
            self.selected_box = -1
            self.dirty = True
            self.canvas.delete('all')
            self._redraw_image_only()
            self._draw_boxes()
            self._show_info(item)
            self.var_status.set('已删除 1 个框（未保存，Ctrl+S 写入）')

    def save_current(self, silent=False):
        if not self.data or self.cur < 0 or not self.dirty:
            return
        item = self.data['images'][self.cur]
        lp = os.path.join(self.data['labels_dir'], item['stem'] + '.txt')
        try:
            Q.write_label(lp, item['boxes'])
            self.dirty = False
            item['issues'] = Q.check_image(item['name'], item['boxes'])
            self._refresh_list()
            if not silent:
                self.var_status.set('已保存：%s（%d 框）' % (item['stem'] + '.txt', len(item['boxes'])))
        except Exception as e:
            messagebox.showerror('保存失败', str(e))

    # ---------------- 预标注 ----------------
    def run_predict(self):
        if not self.data or not self.data['images']:
            messagebox.showinfo('提示', '请先加载数据集')
            return
        label = self.var_model.get()
        mp = None
        for name, path in self.model_items:
            if name == label:
                mp = path
                break
        if not mp:
            messagebox.showerror('错误', '未找到模型')
            return
        if not messagebox.askyesno('确认', '将对图片跑 YOLO 预标注，结果写入 labels 目录。\n'
                                            '原标注会备份到 labels_backup_时间戳。继续？'):
            return

        self.btn_pred.config(state='disabled')
        try:
            pred = Predictor(mp, conf=float(self.var_conf.get()))
            pred.load(progress=lambda m: self._status(m))
            # 备份
            import shutil, time as _t
            bk = self.data['labels_dir'] + '_backup_' + _t.strftime('%Y%m%d_%H%M%S')
            if os.path.isdir(self.data['labels_dir']):
                shutil.copytree(self.data['labels_dir'], bk)

            todo = []
            for it in self.data['images']:
                if self.var_only_empty.get() and it['boxes']:
                    continue
                todo.append(it)

            total = len(todo)
            done = 0
            for it in todo:
                img_path = os.path.join(self.images_dir, it['name'])
                try:
                    boxes, cost = pred.predict_one(img_path)
                except Exception as e:
                    self._status('预测失败 %s: %s' % (it['name'], e))
                    continue
                lp = os.path.join(self.data['labels_dir'], it['stem'] + '.txt')
                Q.write_label(lp, boxes)
                it['boxes'] = boxes
                it['has_label'] = True
                it['issues'] = Q.check_image(it['name'], boxes)
                done += 1
                self._status('预标注中 %d/%d ｜ %s ｜ %.2fs ｜ %d 框' % (
                    done, total, it['name'], cost, len(boxes)))
                self.root.update_idletasks()

            self._refresh_list()
            s = Q.scan_dataset(self.images_dir)
            self.data = s
            self._refresh_stats()
            self.show_image(min(self.cur if self.cur >= 0 else 0, len(s['images']) - 1))
            self._status('预标注完成：处理 %d 张，备份在 %s' % (done, os.path.basename(bk)))
        except Exception as e:
            messagebox.showerror('预标注失败', str(e))
        finally:
            self.btn_pred.config(state='normal')

    def _status(self, msg):
        self.var_status.set(msg)
        self.root.update_idletasks()

    # ---------------- 导出 ----------------
    def export_coco(self):
        if not self.data:
            messagebox.showinfo('提示', '请先加载数据集')
            return
        names = None
        try:
            mp = None
            for name, path in self.model_items:
                if name == self.var_model.get():
                    mp = path
                    break
            if mp:
                p = Predictor(mp); p.load()
                names = [p.class_name(i) for i in range(len(p.names))] if p.names else None
        except Exception:
            names = None
        out = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'output',
                           'annotations_coco.json')
        try:
            path, ni, na = EX.to_coco(self.data, self.images_dir, names, out)
            self.var_status.set('COCO 已导出：%s（%d 图 / %d 框）' % (os.path.basename(path), ni, na))
            messagebox.showinfo('导出成功', 'COCO 文件：\n%s\n\n图片 %d 张，标注 %d 个' % (path, ni, na))
        except Exception as e:
            messagebox.showerror('导出失败', str(e))

    def export_report(self):
        if not self.data:
            messagebox.showinfo('提示', '请先加载数据集')
            return
        base = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'output')
        try:
            c1, n1 = EX.to_csv(self.data, os.path.join(base, '质检问题清单.csv'))
            c2 = EX.to_html(self.data, self.images_dir, os.path.join(base, '质检报告.html'))
            self.var_status.set('报告已导出到 output 目录（%d 条问题）' % n1)
            if messagebox.askyesno('导出成功', '已生成：\n1. 质检问题清单.csv（%d 条）\n'
                                               '2. 质检报告.html\n\n是否打开报告？' % n1):
                os.startfile(c2)
        except Exception as e:
            messagebox.showerror('导出失败', str(e))

    def open_output(self):
        p = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'output')
        os.makedirs(p, exist_ok=True)
        os.startfile(p)


def main():
    root = tk.Tk()
    try:
        style = ttk.Style()
        style.theme_use('vista')
    except Exception:
        pass
    App(root)
    root.mainloop()


if __name__ == '__main__':
    main()
