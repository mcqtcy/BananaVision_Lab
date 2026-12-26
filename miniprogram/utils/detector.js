// 端侧推理：微信小程序 AI 推理能力 wx.createInferenceSession（基础库 2.30.0+），模型 ONNX 直接在本机跑，不依赖服务器。
// 当前模型为 923 张重训后的 YOLOv8n：输入 images [1,3,416,416]，输出 output0 [1,8,3549]
// （4 个 cx,cy,w,h + 4 类置信度；416/8=52, 26, 13 → 52²+26²+13²=3549），与 Serve_API/main.py 一致。
const SIZE = 416;
const CONF = 0.25;
const IOU = 0.45;
const CLASS_NAMES = ['unripe', 'ripe', 'overripe', 'rotten'];
const MODEL_LOCAL = wx.env.USER_DATA_PATH + '/banana_model.onnx';
const MODEL_VERSION = '716ba4dd2655';
const MODEL_VERSION_KEY = 'banana_model_version';
const DOWNLOAD_TIMEOUT = 30000;
// 公网兜底地址（开发版预览不校验域名时可用；正式版/体验版需在小程序后台配置 downloadFile 合法域名）
const MODEL_URLS = [
  'https://xj-1564159384.cos.ap-beijing.myqcloud.com/model.onnx',
  'https://cdn.jsdelivr.net/gh/mcqtcy/BananaVision_Lab@main/Serve_API/model.onnx',
  'https://raw.githubusercontent.com/mcqtcy/BananaVision_Lab/main/Serve_API/model.onnx'
];
const C_LEN = 8 * 3549;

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

function dropLocal() {
  return new Promise((resolve) => {
    try {
      wx.getFileSystemManager().unlink({ filePath: MODEL_LOCAL, complete: () => resolve() });
    } catch (e) {
      resolve();
    }
  });
}

function hasLocal() {
  return new Promise((resolve) => {
    try {
      wx.getFileSystemManager().stat({
        path: MODEL_LOCAL,
        success: (s) => {
          const size = s && (s.size !== undefined ? s.size : (s.stats && s.stats.size));
          resolve(size > 1000000);
        },
        fail: () => resolve(false)
      });
    } catch (e) {
      resolve(false);
    }
  });
}

function getCachedVersion() {
  try {
    return wx.getStorageSync(MODEL_VERSION_KEY) || '';
  } catch (e) {
    return '';
  }
}

function saveCachedVersion() {
  try {
    wx.setStorageSync(MODEL_VERSION_KEY, MODEL_VERSION);
  } catch (e) {
    // 存版本号失败不影响本次使用，下次启动会重新下载
  }
}

// 下载模型到临时文件，再复制/保存到用户目录缓存（12 MB 不能放代码包：单个分包上限 2 MB，预览还会过滤无依赖文件）
function downloadTo(url) {
  // 先清掉可能存在的旧文件，避免 copyFile 目标已存在或残留半截文件
  return dropLocal().then(() => new Promise((resolve, reject) => {
    wx.downloadFile({
      url,
      timeout: DOWNLOAD_TIMEOUT,
      success: (res) => {
        if (res.statusCode !== 200) {
          return reject(new Error('HTTP ' + res.statusCode));
        }
        const fs = wx.getFileSystemManager();
        fs.copyFile({
          srcPath: res.tempFilePath,
          destPath: MODEL_LOCAL,
          success: () => resolve(MODEL_LOCAL),
          fail: () => {
            fs.saveFile({
              tempFilePath: res.tempFilePath,
              filePath: MODEL_LOCAL,
              success: (r) => resolve((r && r.savedFilePath) || MODEL_LOCAL),
              fail: (e2) => reject(new Error('保存模型失败：' + ((e2 && e2.errMsg) || (e2 && e2.message) || String(e2))))
            });
          }
        });
      },
      fail: (e) => reject(new Error((e && e.errMsg) || 'downloadFile 失败'))
    });
  }));
}

let sessionPromise = null;
let defaultUrls = [];

function noCache() {
  const e = new Error('本机还没有模型缓存');
  e.code = 'nocache';
  return e;
}

// 加载顺序：①本机缓存 banana_model.onnx 且版本号匹配时直接建 session；
// ②缓存不存在/损坏/版本过期时依次从模型地址下载（先局域网 8000，再公网兜底），下载成功后记录 MODEL_VERSION。
// modelUrls 由页面传入（如 ['http://172.22.196.37:8000/model.onnx']）。
function load(modelUrls) {
  if (modelUrls) defaultUrls = modelUrls;
  if (sessionPromise) return sessionPromise;
  const urls = [];
  defaultUrls.concat(MODEL_URLS).forEach((u) => {
    if (u && urls.indexOf(u) < 0) urls.push(u);
  });
  const errs = [];
  const note = (label, e) => {
    if (e && e.code === 'nocache') return;
    errs.push(label + ' → ' + ((e && e.message) || e));
  };

  const fromNetwork = () => new Promise((resolve, reject) => {
    let i = 0;
    (function next() {
      if (i >= urls.length) {
        return reject(new Error('模型下载失败：' + (errs.join('；') || '没有可用地址')));
      }
      const url = urls[i++];
      downloadTo(url).then(createSession).then((session) => {
        saveCachedVersion();
        resolve(session);
      }, (e) => {
        note(url, e);
        dropLocal().then(next);
      });
    })();
  });

  sessionPromise = hasLocal().then((ok) => {
    if (!ok) return Promise.reject(noCache());
    if (getCachedVersion() !== MODEL_VERSION) {
      note('本机缓存版本过期', new Error('需要更新到 ' + MODEL_VERSION));
      return Promise.reject(noCache());
    }
    return createSession(MODEL_LOCAL).catch((e) => {
      note('本机缓存加载失败', e);
      return dropLocal().then(() => Promise.reject(noCache()));
    });
  }).catch((e) => {
    note('本机缓存', e);
    return fromNetwork();
  }).catch((e) => {
    sessionPromise = null;
    throw e;
  });
  return sessionPromise;
}

function reset() {
  sessionPromise = null;
}

// 缩放（bilinear）、贴到 416×416 的 #727272 灰底、转 NCHW float32（/255）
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

// (1, 8, N) -> 原图坐标的检测框列表（先按置信度筛，再逐类 NMS，与后端逻辑一致）；N 由输出长度动态得到
function postprocess(out, scale, padX, padY, origW, origH, confThr, iouThr) {
  const thr = confThr === undefined ? CONF : confThr;
  const iouThreshold = iouThr === undefined ? IOU : iouThr;
  const C = 8;
  const N = Math.floor(out.length / C);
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
  reset,
  run,
  preprocess,
  postprocess,
  SIZE,
  CONF,
  IOU,
  CLASS_NAMES,
  MODEL_URLS,
  MODEL_LOCAL,
  MODEL_VERSION
};
