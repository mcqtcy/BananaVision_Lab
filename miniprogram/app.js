// 开发者工具里走本机回环；手机预览要访问电脑的局域网 IP（换 Wi-Fi / 热点后改 API_LAN，或在页面顶部改地址并保存）
const API_LOCAL = 'http://127.0.0.1:8000';
const API_LAN = 'http://172.22.196.37:8000';

function defaultApiBase() {
  try {
    return wx.getSystemInfoSync().platform === 'devtools' ? API_LOCAL : API_LAN;
  } catch (e) {
    return API_LOCAL;
  }
}

App({
  globalData: {
    apiBase: defaultApiBase()
  }
});
