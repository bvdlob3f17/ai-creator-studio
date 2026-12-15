const SERVER_URL_KEY = 'acs_mobile_server_url'

export function getPlatformName(): string {
  let name = 'H5 移动端'
  // #ifdef MP-WEIXIN
  name = '微信小程序'
  // #endif
  // #ifdef APP-PLUS
  name = '原生 App'
  // #endif
  // #ifdef MP-ALIPAY
  name = '支付宝小程序'
  // #endif
  // #ifdef MP-TOUTIAO
  name = '抖音小程序'
  // #endif
  return name
}

export function getDefaultServerUrl(): string {
  // #ifdef H5
  return ''
  // #endif
  // #ifndef H5
  return 'http://127.0.0.1:8000'
  // #endif
}

export function getServerBaseUrl(): string {
  try {
    const saved = uni.getStorageSync(SERVER_URL_KEY)
    if (typeof saved === 'string' && saved.trim()) {
      return saved.trim().replace(/\/+$/, '')
    }
  } catch { /* ignore */ }
  return getDefaultServerUrl()
}

export function setServerBaseUrl(url: string): void {
  const clean = (url || '').trim().replace(/\/+$/, '')
  if (clean) {
    uni.setStorageSync(SERVER_URL_KEY, clean)
  } else {
    uni.removeStorageSync(SERVER_URL_KEY)
  }
}

export function buildApiUrl(path: string): string {
  if (/^https?:\/\//i.test(path)) return path
  const base = getServerBaseUrl()
  return `${base}${path.startsWith('/') ? path : `/${path}`}`
}

export function buildMediaUrl(path: string, accessToken = ''): string {
  if (!path) return ''
  const full = /^https?:\/\//i.test(path) ? path : `${getServerBaseUrl()}${path.startsWith('/') ? path : `/${path}`}`
  if (!accessToken) return full
  const sep = full.includes('?') ? '&' : '?'
  return `${full}${sep}token=${encodeURIComponent(accessToken)}`
}
