// 本机模型说明页（模型不再放代码包，首次打开时下载到本机用户目录缓存）
Page({
  data: {
    rows: [
      { k: '模型', v: 'YOLOv8n · 训练导出的 model.onnx（约 12.3 MB）' },
      { k: '输入', v: 'images [1, 3, 640, 640] float32，letterbox 到 640×640、/255 归一化' },
      { k: '输出', v: 'output0 [1, 8, 8400]：4 个框坐标 + 4 类置信度' },
      { k: '后处理', v: '置信度阈值 0.25，逐类 NMS（IoU 0.45），坐标按 letterbox 比例还原到原图' },
      { k: '模型存放', v: '首次打开时下载到本机用户目录（wx.env.USER_DATA_PATH/banana_model.onnx），之后直接读本地文件，不再需要网络' },
      { k: '推理方式', v: '微信小程序 AI 推理 wx.createInferenceSession（基础库 2.30.0+，仅真机支持，开发者工具模拟器不支持）' }
    ]
  }
});
