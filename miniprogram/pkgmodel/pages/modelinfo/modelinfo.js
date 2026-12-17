// 本分包只放端侧模型与说明页：模型文件位于 pkgmodel/model.onnx
Page({
  data: {
    rows: [
      { k: '模型', v: 'YOLOv8n · 训练导出的 model.onnx（12.3 MB）' },
      { k: '输入', v: 'images [1, 3, 640, 640] float32，letterbox 到 640×640、/255 归一化' },
      { k: '输出', v: 'output0 [1, 8, 8400]：4 个框坐标 + 4 类置信度' },
      { k: '后处理', v: '置信度阈值 0.25，逐类 NMS（IoU 0.45），坐标按 letterbox 比例还原到原图' },
      { k: '大小', v: '约 12.3 MB，放在分包里（主包 < 2 MB，总包 < 20 MB）' }
    ]
  }
});
