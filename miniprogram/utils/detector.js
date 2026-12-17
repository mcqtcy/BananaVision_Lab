// 端侧推理：微信小程序 AI 推理能力 wx.createInferenceSession（基础库 2.30.0+），模型 ONNX 直接在本机跑，不依赖服务器。
// 模型输入 images [1,3,640,640]，输出 output0 [1,8,8400]（4 个 cx,cy,w,h + 4 类置信度），与 Serve_API/main.py 的预处理/后处理一致。
const SIZE = 640;
const CONF = 0.25;
const IOU = 0.45;
const CLASS_NAMES = ['unripe', 'ripe', 'overripe', 'rotten'];
const SUBPKG = 'pkgmodel';
const MODEL_IN_PKG = SUBPKG + '/model.onnx';
const MODEL_LOCAL = wx.env.USER_DATA_PATH + '/banana_model.onnx';
const C_LEN = 8 * 8400;

function loadSubpackage() {
  return new Promise((resolve) => {
    if (!wx.loadSubpackage) return resolve();
    wx.loadSubpackage({ name: SUBPKG, complete: () => resolve() });
  });
}

function createSession(modelPath) {
  return new Promise((resolve, reject) => {
    if (typeof wx.createInferenceSession !== 'function') {
      return reject(new Error('当前微信基础库不支持本机推理（需 2.30.0 及以上）'));
    }
    let settled = false;
    const timer = setTimeout(() => {
      if (!settled) {
        settled = true;
        reject(new Error('模型加载超时'));
      }
    }, 30000);
    let session;
    try {
      session = wx.createInferenceSession({
        model: modelPath,
        precisionLevel: 0,
        allowNPU: false,
        allowQuantize: false,
        typicalShape: { images: [1, 3, SIZE, SIZE] }
      });
    } catch (e) {
      clearTimeout(timer);
      return reject(new Error((e && e.errMsg) || (e && e.message) || String(e)));
    }
    session.onError((err) => {
      if (!settled) {
        settled = true;
        clearTimeout(timer);
        reject(new Error((err && (err.errMsg || err.message)) || JSON.stringify(err)));
      }
    });
    session.onLoad(() => {
      if (!settled) {
        settled = true;
        clearTimeout(timer);
        resolve(session);
      }
    });
  });
}

function copyToLocal() {
  return new Promise((resolve, reject) => {
    wx.getFileSystemManager().copyFile({
      srcPath: MODEL_IN_PKG,
      destPath: MODEL_LOCAL,
      success: () => resolve(MODEL_LOCAL),
      fail: (e) => reject(new Error('复制模型失败：' + ((e && e.errMsg) || '')))
    });
  });
}

let sessionPromise = null;

// 加载模型：优先直接用分包里的路径；该路径不被支持时复制到用户目录再加载。
function load() {
  if (!sessionPromise) {
    sessionPromise = loadSubpackage()
      .then(() => createSession(MODEL_IN_PKG))
      .catch(() => copyToLocal().then((p) => createSession(p)))
      .catch((e) => {
        sessionPromise = null;
        throw e;
      });
  }
  return sessionPromise;
}

// 缩放（bilinear）、贴到 640×640 的 #727272 灰底、转 NCHW float32（/255）
function preprocess(imagePath, imgW, imgH) {
  return new Promise((resolve, reject) => {
    const canvas = wx.createOffscreenCanvas({ type: '2d', width: SIZE, height: SIZE });
    const ctx = canvas.getContext('2d');
    const scale = Math.min(SIZE / imgW, SIZE / imgH);
    const nw = Math.floor(imgW * scale);
    const nh = Math.floor(imgH * scale);
    const padX = Math.floor((SIZE - nw) / 2);
    const padY = Math.floor((SIZE - nh) / 2);
    ctx.fillStyle = '#727272';
    ctx.fillRect(0, 0, SIZE, SIZE);
    const img = canvas.createImage();
    img.onload = () => {
      try {
        ctx.drawImage(img, padX, padY, nw, nh);
        const rgba = ctx.getImageData(0, 0, SIZE, SIZE).data;
        const px = SIZE * SIZE;
        const input = new Float32Array(3 * px);
        for (let i = 0, j = 0; i < px; i++, j += 4) {
          input[i] = rgba[j] / 255;
          input[px + i] = rgba[j + 1] / 255;
          input[2 * px + i] = rgba[j + 2] / 255;
        }
        resolve({ input, scale, padX, padY });
      } catch (e) {
        reject(new Error('像素读取失败：' + ((e && e.message) || e)));
      }
    };
    img.onerror = () => reject(new Error('图片解码失败'));
    img.src = imagePath;
  });
}

function iou(a, b) {
  const ix1 = Math.max(a[0], b[0]);
  const iy1 = Math.max(a[1], b[1]);
  const ix2 = Math.min(a[2], b[2]);
  const iy2 = Math.min(a[3], b[3]);
  const inter = Math.max(0, ix2 - ix1) * Math.max(0, iy2 - iy1);
  const union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter;
  return union > 0 ? inter / union : 0;
}

function round1(v) {
  return Math.round(v * 10) / 10;
}

// (1, 8, 8400) -> 原图坐标的检测框列表（先按置信度筛，再逐类 NMS，与后端逻辑一致）
function postprocess(out, scale, padX, padY, origW, origH, confThr, iouThr) {
  const thr = confThr === undefined ? CONF : confThr;
  const iouThreshold = iouThr === undefined ? IOU : iouThr;
  const N = 8400;
  const C = 8;
  const cand = [];
  for (let i = 0; i < N; i++) {
    let best = -1;
    let cid = 0;
    for (let c = 4; c < C; c++) {
      const s = out[c * N + i];
      if (s > best) {
        best = s;
        cid = c - 4;
      }
    }
    if (best < thr) continue;
    const cx = out[i];
    const cy = out[N + i];
    const w = out[2 * N + i];
    const h = out[3 * N + i];
    let x1 = (cx - w / 2 - padX) / scale;
    let y1 = (cy - h / 2 - padY) / scale;
    let x2 = (cx + w / 2 - padX) / scale;
    let y2 = (cy + h / 2 - padY) / scale;
    x1 = Math.max(0, x1);
    y1 = Math.max(0, y1);
    x2 = Math.min(origW, x2);
    y2 = Math.min(origH, y2);
    cand.push({
      class_id: cid,
      class_name: CLASS_NAMES[cid] || String(cid),
      confidence: Math.round(best * 10000) / 10000,
      bbox_xyxy: [round1(x1), round1(y1), round1(x2), round1(y2)]
    });
  }
  const kept = [];
  const ids = {};
  cand.forEach((d) => { ids[d.class_id] = true; });
  Object.keys(ids).map(Number).sort((a, b) => a - b).forEach((cid) => {
    let pool = cand.filter((d) => d.class_id === cid).sort((a, b) => b.confidence - a.confidence);
    while (pool.length) {
      const best = pool.shift();
      kept.push(best);
      pool = pool.filter((d) => iou(best.bbox_xyxy, d.bbox_xyxy) <= iouThreshold);
    }
  });
  kept.sort((a, b) => b.confidence - a.confidence);
  return kept;
}

// 完整流程：前处理 -> 本机推理 -> 后处理
function run(imagePath, imgW, imgH) {
  return load().then((session) => preprocess(imagePath, imgW, imgH).then((pre) => new Promise((resolve, reject) => {
    const t0 = Date.now();
    session.run({
      images: { type: 'float32', data: pre.input.buffer, shape: [1, 3, SIZE, SIZE] }
    }).then((res) => {
      const ms = Date.now() - t0;
      const tensor = res && res.output0;
      if (!tensor || !tensor.data) return reject(new Error('模型没有返回 output0'));
      const out = new Float32Array(tensor.data);
      if (out.length !== C_LEN) return reject(new Error('输出长度异常：' + out.length));
      resolve({ detections: postprocess(out, pre.scale, pre.padX, pre.padY, imgW, imgH), ms });
    }).catch((e) => {
      reject(new Error((e && (e.errMsg || e.message)) || String(e)));
    });
  })));
}

module.exports = {
  load,
  run,
  preprocess,
  postprocess,
  SIZE,
  CONF,
  IOU,
  CLASS_NAMES
};
