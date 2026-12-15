import { buildApiUrl } from './env'

const ACCESS_KEY = 'acs_access_token'
const REFRESH_KEY = 'acs_refresh_token'

export function getAccessToken(): string {
  try {
    return String(uni.getStorageSync(ACCESS_KEY) || '')
  } catch {
    return ''
  }
}

export function getRefreshToken(): string {
  try {
    return String(uni.getStorageSync(REFRESH_KEY) || '')
  } catch {
    return ''
  }
}

export function saveTokens(access: string, refresh?: string): void {
  if (access) uni.setStorageSync(ACCESS_KEY, access)
  if (refresh) uni.setStorageSync(REFRESH_KEY, refresh)
}

export function clearTokens(): void {
  uni.removeStorageSync(ACCESS_KEY)
  uni.removeStorageSync(REFRESH_KEY)
}

let _refreshPromise: Promise<boolean> | null = null

async function tryRefreshToken(): Promise<boolean> {
  if (_refreshPromise) return _refreshPromise
  _refreshPromise = new Promise<boolean>((resolve) => {
    const rt = getRefreshToken()
    if (!rt) {
      _refreshPromise = null
      resolve(false)
      return
    }
    uni.request({
      url: buildApiUrl('/api/auth/refresh'),
      method: 'POST',
      header: { 'Content-Type': 'application/json' },
      data: { refresh_token: rt },
      success: (res) => {
        const d: any = res.data || {}
        if (res.statusCode === 200 && d.access_token) {
          saveTokens(d.access_token, d.refresh_token)
          resolve(true)
        } else {
          resolve(false)
        }
      },
      fail: () => resolve(false),
      complete: () => {
        _refreshPromise = null
      },
    })
  })
  return _refreshPromise
}

function redirectToLogin() {
  clearTokens()
  const pages = getCurrentPages()
  const cur = pages[pages.length - 1]?.route || ''
  if (!cur.includes('pages/login/index')) {
    uni.reLaunch({ url: '/pages/login/index' })
  }
}

export async function request<T = any>(
  method: 'GET' | 'POST' | 'PATCH' | 'PUT' | 'DELETE',
  path: string,
  data?: any,
  retried = false
): Promise<T> {
  const token = getAccessToken()
  const headers: Record<string, string> = { 'Content-Type': 'application/json' }
  if (token) headers['Authorization'] = `Bearer ${token}`

  return new Promise<T>((resolve, reject) => {
    uni.request({
      url: buildApiUrl(path),
      method,
      header: headers,
      data: data ?? undefined,
      timeout: 30000,
      success: async (res) => {
        if (res.statusCode === 401 && !retried && !path.startsWith('/api/auth/')) {
          const ok = await tryRefreshToken()
          if (ok) {
            try {
              const retryRes = await request<T>(method, path, data, true)
              resolve(retryRes)
            } catch (err) {
              reject(err)
            }
            return
          }
          redirectToLogin()
          reject(new Error('登录已过期，请重新登录'))
          return
        }
        if (res.statusCode >= 200 && res.statusCode < 300) {
          resolve(res.data as T)
          return
        }
        const d: any = res.data || {}
        const msg = typeof d.detail === 'string' ? d.detail : d.message || `请求失败 (${res.statusCode})`
        reject(new Error(msg))
      },
      fail: (err) => {
        reject(new Error(err.errMsg || '网络连接失败，请检查后端服务地址'))
      },
    })
  })
}

export const http = {
  get: <T = any>(path: string) => request<T>('GET', path),
  post: <T = any>(path: string, data?: any) => request<T>('POST', path, data ?? {}),
  patch: <T = any>(path: string, data?: any) => request<T>('PATCH', path, data ?? {}),
  del: <T = any>(path: string) => request<T>('DELETE', path),
}

export function uploadFileToApi(path: string, filePath: string): Promise<any> {
  const token = getAccessToken()
  const header: Record<string, string> = {}
  if (token) header['Authorization'] = `Bearer ${token}`
  return new Promise((resolve, reject) => {
    uni.uploadFile({
      url: buildApiUrl(path),
      filePath,
      name: 'file',
      header,
      success: (res) => {
        try {
          const parsed = typeof res.data === 'string' ? JSON.parse(res.data) : res.data
          if (res.statusCode >= 200 && res.statusCode < 300) resolve(parsed)
          else reject(new Error(parsed?.detail || `上传失败 (${res.statusCode})`))
        } catch {
          reject(new Error('解析上传响应失败'))
        }
      },
      fail: (err) => reject(new Error(err.errMsg || '文件上传失败')),
    })
  })
}
