const ACCESS_KEY = 'acs_access_token'
const REFRESH_KEY = 'acs_refresh_token'

export const authStorage = {
  getToken: () => localStorage.getItem(ACCESS_KEY) || sessionStorage.getItem(ACCESS_KEY) || '',
  getRefresh: () => localStorage.getItem(REFRESH_KEY) || sessionStorage.getItem(REFRESH_KEY) || '',
  isPersistent: () => Boolean(localStorage.getItem(REFRESH_KEY) || localStorage.getItem(ACCESS_KEY)),
  setTokens: (access: string, refresh?: string, remember?: boolean) => {
    const useLocal = remember ?? (Boolean(localStorage.getItem(REFRESH_KEY) || localStorage.getItem(ACCESS_KEY)) || !sessionStorage.getItem(ACCESS_KEY))
    const target = useLocal ? localStorage : sessionStorage
    const other = useLocal ? sessionStorage : localStorage
    if (access) {
      target.setItem(ACCESS_KEY, access)
      other.removeItem(ACCESS_KEY)
    }
    if (refresh) {
      target.setItem(REFRESH_KEY, refresh)
      other.removeItem(REFRESH_KEY)
    }
  },
  clear: () => {
    localStorage.removeItem(ACCESS_KEY)
    localStorage.removeItem(REFRESH_KEY)
    sessionStorage.removeItem(ACCESS_KEY)
    sessionStorage.removeItem(REFRESH_KEY)
  },
}

/** Append ?token=<jwt> to relative /media/* or /api/* URLs so strict mobile browsers & WebViews can load assets without cookies. */
export function withAuthToken(url?: string | null): string {
  if (!url) return ''
  const token = authStorage.getToken()
  if (!token) return url
  if (!url.startsWith('/media/') && !url.startsWith('/api/')) return url
  if (url.includes('token=')) return url
  return `${url}${url.includes('?') ? '&' : '?'}token=${encodeURIComponent(token)}`
}

export class ApiError extends Error {
  status: number
  constructor(msg: string, status: number) { super(msg); this.status = status }
}

let _refreshing: Promise<boolean> | null = null
async function tryRefreshToken(): Promise<boolean> {
  if (_refreshing) return _refreshing
  _refreshing = (async () => {
    try {
      const rt = authStorage.getRefresh()
      const res = await fetch('/api/auth/refresh', {
        method: 'POST',
        credentials: 'include',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ refresh_token: rt }),
      })
      if (!res.ok) return false
      const j = await res.json()
      if (j.access_token) authStorage.setTokens(j.access_token, j.refresh_token, authStorage.isPersistent())
      return true
    } catch {
      return false
    } finally {
      _refreshing = null
    }
  })()
  return _refreshing
}

async function req<T = any>(method: string, path: string, body?: any, isForm = false, retried = false): Promise<T> {
  const token = authStorage.getToken()
  const headers: Record<string, string> = {}
  if (body && !isForm) headers['Content-Type'] = 'application/json'
  if (token) headers['Authorization'] = `Bearer ${token}`

  const res = await fetch(path, {
    method,
    credentials: 'include',
    headers: Object.keys(headers).length ? headers : undefined,
    body: body ? (isForm ? body : JSON.stringify(body)) : undefined,
  })
  if (res.status === 401 && !retried && !path.startsWith('/api/auth/')) {
    const ok = await tryRefreshToken()
    if (ok) return req<T>(method, path, body, isForm, true)
    authStorage.clear()
    window.dispatchEvent(new Event('acs:unauthorized'))
  }
  if (!res.ok) {
    let msg = res.statusText
    try { const j = await res.json(); msg = typeof j.detail === 'string' ? j.detail : JSON.stringify(j.detail) } catch { /* ignore */ }
    throw new ApiError(msg, res.status)
  }
  const ct = res.headers.get('content-type') || ''
  return (ct.includes('json') ? res.json() : (res.text() as any))
}

export const api = {
  get: <T = any>(p: string) => req<T>('GET', p),
  post: <T = any>(p: string, b?: any) => req<T>('POST', p, b ?? {}),
  patch: <T = any>(p: string, b?: any) => req<T>('PATCH', p, b ?? {}),
  put: <T = any>(p: string, b?: any) => req<T>('PUT', p, b ?? {}),
  del: <T = any>(p: string) => req<T>('DELETE', p),
  upload: <T = any>(p: string, file: File) => { const f = new FormData(); f.append('file', file); return req<T>('POST', p, f, true) },
}

export const qs = (o: Record<string, any>) => {
  const p = new URLSearchParams()
  Object.entries(o).forEach(([k, v]) => { if (v !== undefined && v !== null && v !== '') p.set(k, String(v)) })
  const s = p.toString()
  return s ? `?${s}` : ''
}

export const CATEGORY_COLORS: Record<string, string> = {
  'AI模型': 'bg-violet-100 text-violet-700 dark:bg-violet-500/20 dark:text-violet-300',
  'AI Agent': 'bg-indigo-100 text-indigo-700 dark:bg-indigo-500/20 dark:text-indigo-300',
  'AI应用': 'bg-sky-100 text-sky-700 dark:bg-sky-500/20 dark:text-sky-300',
  'AI编程': 'bg-emerald-100 text-emerald-700 dark:bg-emerald-500/20 dark:text-emerald-300',
  '算力芯片': 'bg-amber-100 text-amber-700 dark:bg-amber-500/20 dark:text-amber-300',
  'AI商业': 'bg-orange-100 text-orange-700 dark:bg-orange-500/20 dark:text-orange-300',
  'AI政策': 'bg-rose-100 text-rose-700 dark:bg-rose-500/20 dark:text-rose-300',
  '开源工具': 'bg-teal-100 text-teal-700 dark:bg-teal-500/20 dark:text-teal-300',
  '学术论文': 'bg-fuchsia-100 text-fuchsia-700 dark:bg-fuchsia-500/20 dark:text-fuchsia-300',
}

export const STYLES: Record<string, string> = {
  news_flash: '新闻快讯', tech_deep_dive: '专业技术解读', tool_tutorial: 'AI 工具教程',
  github_recommend: 'GitHub 项目推荐', beginner_guide: '新手科普', trend_analysis: '行业趋势分析',
}

export const ARTICLE_STATUS: Record<string, { label: string; tone: string }> = {
  draft: { label: '草稿', tone: 'gray' }, review: { label: '待审核', tone: 'warn' },
  ready: { label: '可发布', tone: 'ok' }, publishing: { label: '发布中', tone: 'brand' }, published: { label: '已发布', tone: 'ok' },
}

export const PUBLISH_STATUS: Record<string, string> = {
  not_ready: '未准备', pending_upload: '待上传', uploading: '上传中', pending_review: '待审核', awaiting_confirmation: '待用户确认',
  publishing: '发布中', published: '发布成功', failed: '发布失败', paused_security: '安全验证已暂停',
}

export function fmtTime(iso?: string | null, withYear = false) {
  if (!iso) return '—'
  const d = new Date(iso)
  const p = (n: number) => String(n).padStart(2, '0')
  return `${withYear ? d.getFullYear() + '-' : ''}${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`
}

export function relTime(iso?: string | null) {
  if (!iso) return '—'
  const s = (Date.now() - new Date(iso).getTime()) / 1000
  if (s < 60) return '刚刚'
  if (s < 3600) return `${Math.floor(s / 60)} 分钟前`
  if (s < 86400) return `${Math.floor(s / 3600)} 小时前`
  return `${Math.floor(s / 86400)} 天前`
}
