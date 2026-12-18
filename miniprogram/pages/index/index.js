const app = getApp();
const detector = require('../../utils/detector.js');

const CLASS_LABEL = { unripe: '未熟', ripe: '成熟', overripe: '过熟', rotten: '腐烂' };
const CLASS_COLOR = { unripe: '#2E9E5B', ripe: '#F5A623', overripe: '#E8590C', rotten: '#6B4F3A' };

Page({
  data: {
    apiBase: app.globalData.apiBase,
    modelOk: false,
    loadingModel: true,
    modelText: '正在加载本机模型…',
    remoteMode: false,
    health: { ok: false, text: '未连接' },
    checking: false,
    imagePath: '',
    canvasW: 0,
    canvasH: 0,
    detecting: false,
    result: null,
    detections: [],
    error: ''
  },

  onLoad() {
    const saved = wx.getStorageSync('apiBase') || app.globalData.apiBase;
    this.setData({ apiBase: saved });
    this.initModel();
  },

  initModel() {
    if (this._initing) return;
    this._initing = true;
    const devInfo = wx.getDeviceInfo ? wx.getDeviceInfo() : wx.getSystemInfoSync();
    if (devInfo.platform === 'devtools') {
      // 开发者工具模拟器不支持 wx.createInferenceSession：直接走远程服务，避免白下载 12 MB 模型
      this._initing = false;
      this.setData({
        loadingModel: false,
        modelOk: false,
        remoteMode: true,
        modelText: '开发者工具不支持本机推理：点右上角「预览」用手机扫码；模拟器已自动改用远程服务'
      });
      this.checkHealth();
      return;
    }
    if (!this.data.modelOk) detector.reset();
    const apiBase = (this.data.apiBase || '').trim().replace(/\/+$/, '');
    const urls = apiBase ? [apiBase + '/model.onnx'] : [];
    const hasLocal = wx.getFileSystemManager && wx.getStorageSync('modelCached');
    this.setData({
      loadingModel: true,
      modelOk: false,
      modelText: hasLocal ? '正在加载本机已缓存的模型…' : '正在加载本机模型：首次需下载约 12 MB 到本机，之后离线可用…'
    });
    detector.load(urls)
      .then(() => {
        wx.setStorageSync('modelCached', 1);
        this.setData({ modelOk: true, modelText: '本机模型就绪 · 离线可用（YOLOv8n ONNX）' });
      }, (e) => {
        const msg = (e && e.message) || String(e);
        const info = wx.getDeviceInfo ? wx.getDeviceInfo() : wx.getSystemInfoSync();
        if (info.platform === 'devtools') {
          // 开发者工具模拟器不支持本机 AI 推理，自动切到远程服务（需电脑上已启动 8000 服务）
          this.setData({
            modelOk: false,
            remoteMode: true,
            modelText: '开发者工具不支持本机推理：点右上角「预览」用手机扫码可离线检测；模拟器已自动改用远程服务'
          });
          this.checkHealth();
        } else {
          this.setData({
            modelOk: false,
            modelText: '本机模型加载失败：' + msg + '（点右侧重试；或改用远程服务）'
          });
        }
      })
      .then(() => {
        this._initing = false;
        this.setData({ loadingModel: false });
      });
  },

  goModelInfo() {
    wx.navigateTo({ url: '/pages/modelinfo/modelinfo' });
  },

  toggleRemote() {
    const open = !this.data.remoteMode;
    this.setData({ remoteMode: open });
    if (open && !this.data.health.ok) this.checkHealth();
  },

  onApiInput(e) {
    this.setData({ apiBase: e.detail.value });
  },

  saveApi() {
    const base = (this.data.apiBase || '').trim().replace(/\/+$/, '');
    if (!/^https?:\/\//.test(base)) {
      this.setData({ error: '服务地址要以 http:// 开头，例如 http://127.0.0.1:8000' });
      return;
    }
    app.globalData.apiBase = base;
    wx.setStorageSync('apiBase', base);
    this.setData({ apiBase: base, error: '' });
    this.checkHealth();
  },

  checkHealth() {
    const apiBase = (this.data.apiBase || '').trim().replace(/\/+$/, '');
    this.setData({ checking: true, health: { ok: false, text: '正在检查服务…' } });
    wx.request({
      url: apiBase + '/health',
      method: 'GET',
      timeout: 5000,
      success: (res) => {
        const d = res.data;
        if (res.statusCode === 200 && d && d.status === 'ok') {
          this.setData({ health: { ok: true, text: '服务正常 · 推理后端 ' + d.backend } });
        } else {
          this.setData({ health: { ok: false, text: '服务返回异常（HTTP ' + res.statusCode + '）' } });
        }
      },
      fail: (err) => {
        const why = (err && err.errMsg) || 'request:fail';
        this.setData({ health: { ok: false, text: '连不上服务（' + why + '）：电脑端要启动 8000 服务并允许局域网访问；手机把服务地址改成电脑的局域网 IP，手机和电脑在同一 Wi-Fi/热点' } });
      },
      complete: () => this.setData({ checking: false })
    });
  },

  chooseImage() {
    wx.chooseMedia({
      count: 1,
      mediaType: ['image'],
      sourceType: ['album', 'camera'],
      sizeType: ['compressed'],
      success: (res) => {
        const f = res.tempFiles && res.tempFiles[0];
        if (f) this.loadImage(f.tempFilePath);
      }
    });
  },

  useSample() {
    const fs = wx.getFileSystemManager();
    const dest = wx.env.USER_DATA_PATH + '/banana_sample.png';
    fs.copyFile({
      srcPath: 'images/sample.png',
      destPath: dest,
      success: () => this.loadImage(dest),
      fail: () => this.loadImage('images/sample.png')
    });
  },

  loadImage(path) {
    const retry = path.replace(/^\/+/, '');
    wx.getImageInfo({
      src: path,
      success: (info) => this.measure(info, path),
      fail: () => {
        // 代码包路径有时要写成相对路径
        if (retry !== path) {
          wx.getImageInfo({
            src: retry,
            success: (info) => this.measure(info, retry),
            fail: () => this.setData({ error: '读不到这张图片，换一张试试' })
          });
        } else {
          this.setData({ error: '读不到这张图片，换一张试试' });
        }
      }
    });
  },

  measure(info, path) {
    const cw = 340;
    const ch = Math.round((info.height / info.width) * cw);
    this._imgW = info.width;
    this._imgH = info.height;
    this.setData({
      imagePath: path,
      canvasW: cw,
      canvasH: ch,
      result: null,
      detections: [],
      error: ''
    }, () => this.draw());
  },

  detect() {
    const { imagePath, detecting, modelOk, remoteMode } = this.data;
    if (!imagePath || detecting) return;
    if (!modelOk && !remoteMode) {
      this.setData({ error: '本机模型还没就绪，等一下或点「重试」；也可以切到远程服务' });
      return;
    }
    this.setData({ detecting: true, error: '' });
    if (modelOk) {
      detector.run(imagePath, this._imgW, this._imgH).then((r) => {
        this.showResult(r.detections, r.ms, '端侧推理（本机）');
      }, (e) => {
        this.setData({ error: '本机推理失败：' + ((e && e.message) || e) });
      }).then(() => this.setData({ detecting: false }));
      return;
    }
    this.detectRemote();
  },

  showResult(list, ms, backend) {
    const dets = list.map((d) => ({
      class_name: d.class_name,
      label: CLASS_LABEL[d.class_name] || d.class_name,
      color: CLASS_COLOR[d.class_name] || '#333333',
      conf: (d.confidence * 100).toFixed(1),
      bbox: d.bbox_xyxy,
      bboxText: d.bbox_xyxy.join(', ')
    }));
    this.setData({
      result: {
        num: list.length,
        ms,
        backend,
        size: this._imgW + ' × ' + this._imgH
      },
      detections: dets
    }, () => this.draw());
  },

  detectRemote() {
    const { imagePath } = this.data;
    const apiBase = (this.data.apiBase || '').trim().replace(/\/+$/, '');
    wx.uploadFile({
      url: apiBase + '/predict',
      filePath: imagePath,
      name: 'file',
      timeout: 30000,
      success: (res) => {
        let body = null;
        try {
          body = JSON.parse(res.data);
        } catch (e) {
          body = null;
        }
        if (res.statusCode === 200 && body && body.detections) {
          this.showResult(body.detections.map((d) => ({
            class_name: d.class_name,
            confidence: d.confidence,
            bbox_xyxy: d.bbox_xyxy
          })), body.inference_ms, '远程服务 ' + (body.backend || ''));
        } else {
          const detail = body && body.detail && body.detail[0] && body.detail[0].msg;
          const msg = (body && (body.error || detail)) || '服务器没有返回内容';
          this.setData({ error: '检测失败（HTTP ' + res.statusCode + '）：' + msg });
        }
      },
      fail: (err) => {
        this.setData({ error: '请求没发出去：' + (err.errMsg || '未知错误') });
      },
      complete: () => this.setData({ detecting: false })
    });
  },

  draw() {
    const { canvasW, canvasH, imagePath, detections } = this.data;
    if (!canvasW || !imagePath) return;
    wx.createSelectorQuery().in(this).select('#preview').fields({ node: true }).exec((res) => {
      if (!res || !res[0] || !res[0].node) return;
      const canvas = res[0].node;
      const ctx = canvas.getContext('2d');
      const dpr = (wx.getWindowInfo ? wx.getWindowInfo() : wx.getSystemInfoSync()).pixelRatio || 2;
      canvas.width = canvasW * dpr;
      canvas.height = canvasH * dpr;
      ctx.scale(dpr, dpr);
      ctx.clearRect(0, 0, canvasW, canvasH);
      const img = canvas.createImage();
      img.onload = () => {
        ctx.drawImage(img, 0, 0, canvasW, canvasH);
        const sx = canvasW / this._imgW;
        const sy = canvasH / this._imgH;
        detections.forEach((d) => {
          const b = d.bbox;
          const x = b[0] * sx;
          const y = b[1] * sy;
          const w = (b[2] - b[0]) * sx;
          const h = (b[3] - b[1]) * sy;
          ctx.lineWidth = 2;
          ctx.strokeStyle = d.color;
          ctx.strokeRect(x, y, w, h);
          const text = d.label + ' ' + d.conf + '%';
          ctx.font = 'bold 12px sans-serif';
          const tw = ctx.measureText(text).width;
          const ly = y >= 18 ? y - 18 : y;
          ctx.fillStyle = d.color;
          ctx.fillRect(x - 1, ly, tw + 10, 18);
          ctx.fillStyle = '#ffffff';
          ctx.fillText(text, x + 4, ly + 13);
        });
      };
      img.onerror = () => {};
      img.src = imagePath;
    });
  }
});
