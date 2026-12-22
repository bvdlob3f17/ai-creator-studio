import { useEffect, useRef, useState } from 'react'
import { NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import {
  LayoutDashboard, ListChecks, CalendarDays, Globe2, Flame, Github, Wrench,
  PenSquare, FileText, Scissors, Wand2, FolderOpen, FileEdit, Send, BarChart3,
  Library, UserCircle, Cpu, Database, Settings, ChevronsLeft, ChevronsRight,
  Search, Bell, Moon, Sun, Plus, Activity, Bot, TrendingUp, LogOut, ShieldCheck, ChevronDown, Headphones, Menu, X, Smartphone
} from 'lucide-react'
import { api, authStorage, fmtTime, relTime } from '../services/api'
import { useUI } from '../stores/ui'
import { Card, cn, Spinner, ToastStack } from '../components/ui'
import TitleBar from '../components/TitleBar'
import BrandLogo from '../components/BrandLogo'
import SupportConcierge from '../components/SupportConcierge'

const NAV = [
  { group: '工作台', items: [
    { to: '/agent', label: 'AI 智能体', icon: Bot, tone: 'text-violet-600 bg-violet-100/80 dark:bg-violet-500/20 dark:text-violet-300' },
    { to: '/', label: '创作驾驶舱', icon: LayoutDashboard, end: true, tone: 'text-indigo-600 bg-indigo-100/80 dark:bg-indigo-500/20 dark:text-indigo-300' },
    { to: '/tasks', label: '今日任务', icon: ListChecks, tone: 'text-sky-600 bg-sky-100/80 dark:bg-sky-500/20 dark:text-sky-300' },
    { to: '/calendar', label: '内容日历', icon: CalendarDays, tone: 'text-emerald-600 bg-emerald-100/80 dark:bg-emerald-500/20 dark:text-emerald-300' },
  ] },
  { group: '情报中心', items: [
    { to: '/intelligence', label: '全球 AI 情报', icon: Globe2, end: true, tone: 'text-blue-600 bg-blue-100/80 dark:bg-blue-500/20 dark:text-blue-300' },
    { to: '/viral-cases', label: '爆款分析与整合', icon: TrendingUp, tone: 'text-rose-600 bg-rose-100/80 dark:bg-rose-500/20 dark:text-rose-300' },
    { to: '/topics', label: '热点发现', icon: Flame, tone: 'text-amber-600 bg-amber-100/80 dark:bg-amber-500/20 dark:text-amber-300' },
    { to: '/intelligence?source_type=github', label: 'GitHub 开源', icon: Github, tone: 'text-slate-700 bg-slate-200/80 dark:bg-slate-500/20 dark:text-slate-300' },
    { to: '/tools', label: 'AI 工具库', icon: Wrench, tone: 'text-teal-600 bg-teal-100/80 dark:bg-teal-500/20 dark:text-teal-300' },
    { to: '/knowledge', label: '知识库', icon: Database, tone: 'text-indigo-600 bg-indigo-100/80 dark:bg-indigo-500/20 dark:text-indigo-300' },
  ] },
  { group: '内容创作', items: [
    { to: '/editor', label: 'AI 创作中心', icon: PenSquare, tone: 'text-violet-600 bg-violet-100/80 dark:bg-violet-500/20 dark:text-violet-300' },
    { to: '/wechat-editor', label: '公众号创作', icon: FileText, tone: 'text-emerald-600 bg-emerald-100/80 dark:bg-emerald-500/20 dark:text-emerald-300' },
    { to: '/video-clipper', label: '视频切片工坊', icon: Scissors, tone: 'text-fuchsia-600 bg-fuchsia-100/80 dark:bg-fuchsia-500/20 dark:text-fuchsia-300' },
    { to: '/visual-studio', label: 'AI 视觉工坊', icon: Wand2, tone: 'text-pink-600 bg-pink-100/80 dark:bg-pink-500/20 dark:text-pink-300' },
    { to: '/articles', label: '作品管理', icon: FolderOpen, end: true, tone: 'text-indigo-600 bg-indigo-100/80 dark:bg-indigo-500/20 dark:text-indigo-300' },
    { to: '/articles?status=draft', label: '草稿箱', icon: FileEdit, tone: 'text-amber-600 bg-amber-100/80 dark:bg-amber-500/20 dark:text-amber-300' },
  ] },
  { group: '账号运营', items: [
    { to: '/publishing', label: '发布工作台', icon: Send, tone: 'text-rose-600 bg-rose-100/80 dark:bg-rose-500/20 dark:text-rose-300' },
    { to: '/customer-service', label: '智能客服', icon: Headphones, tone: 'text-violet-600 bg-violet-100/80 dark:bg-violet-500/20 dark:text-violet-300' },
    { to: '/analytics', label: '运营数据', icon: BarChart3, tone: 'text-sky-600 bg-sky-100/80 dark:bg-sky-500/20 dark:text-sky-300' },
    { to: '/assets', label: '内容资产库', icon: Library, tone: 'text-teal-600 bg-teal-100/80 dark:bg-teal-500/20 dark:text-teal-300' },
  ] },
  { group: '系统设置', items: [
    { to: '/settings/persona', label: 'AI 博主人设', icon: UserCircle, tone: 'text-violet-600 bg-violet-100/80 dark:bg-violet-500/20 dark:text-violet-300' },
    { to: '/settings/models', label: '模型与 API', icon: Cpu, tone: 'text-indigo-600 bg-indigo-100/80 dark:bg-indigo-500/20 dark:text-indigo-300' },
    { to: '/settings/sources', label: '数据源管理', icon: Database, tone: 'text-emerald-600 bg-emerald-100/80 dark:bg-emerald-500/20 dark:text-emerald-300' },
    { to: '/settings/system', label: '系统配置', icon: Settings, tone: 'text-slate-600 bg-slate-200/80 dark:bg-slate-500/20 dark:text-slate-300' },
  ] },
]

function Sidebar({ mobile = false, onNavigate }: { mobile?: boolean; onNavigate?: () => void }) {
  const { collapsed, toggleCollapsed } = useUI()
  const isCollapsed = mobile ? false : collapsed
  const loc = useLocation()
  const full = loc.pathname + loc.search
  return (
    <aside className={cn(
      'shrink-0 h-full border-r border-line bg-card backdrop-blur flex flex-col transition-all duration-200',
      mobile ? 'w-[264px] bg-card shadow-2xl' : cn('hidden md:flex bg-card/75', isCollapsed ? 'w-[72px]' : 'w-[244px]'),
    )}>
      <div className="h-16 flex items-center gap-2.5 px-4">
        <BrandLogo size={36} interactive />
        {!isCollapsed && (
          <div className="leading-tight min-w-0 flex-1">
            <div className="font-bold text-[15px] tracking-tight truncate">Creator Studio</div>
            <div className="text-[11px] text-sub truncate">AI 智能创作工作台</div>
          </div>
        )}
        {mobile && (
          <button type="button" onClick={onNavigate} className="icon-btn !w-8 !h-8 shrink-0" title="关闭菜单">
            <X className="w-4 h-4" />
          </button>
        )}
      </div>
      <nav className="flex-1 overflow-y-auto px-3 pb-4">
        {NAV.map((g) => (
          <div key={g.group} className="mt-3">
            {!isCollapsed && <div className="px-2.5 mb-1.5 text-[11px] font-semibold tracking-wider text-sub/70">{g.group}</div>}
            {g.items.map((it) => {
              const hasQuery = it.to.includes('?')
              const path = it.to.split('?')[0]
              const active = hasQuery ? full === it.to : (it.end ? loc.pathname === path && !loc.search : loc.pathname.startsWith(path))
              return (
                <NavLink
                  key={it.to}
                  to={it.to}
                  title={it.label}
                  onClick={() => onNavigate?.()}
                  className={cn('group nav-item', active && 'nav-item-active', isCollapsed && 'justify-center px-0')}
                >
                  {active && !isCollapsed && <span className="absolute left-0 top-2 bottom-2 w-1 rounded-r-full bg-brand" />}
                  <span className={cn('icon-tile', active ? 'bg-brand text-white shadow-[0_4px_10px_rgba(109,94,245,0.35)]' : it.tone)}>
                    <it.icon className="w-[15px] h-[15px]" />
                  </span>
                  {!isCollapsed && <span className="truncate">{it.label}</span>}
                </NavLink>
              )
            })}
          </div>
        ))}
      </nav>
      {!mobile && (
        <button onClick={toggleCollapsed} className="m-3 btn-ghost justify-start group">
          {isCollapsed
            ? <ChevronsRight className="w-4 h-4 mx-auto transition-transform group-hover:translate-x-0.5" />
            : <><ChevronsLeft className="w-4 h-4 transition-transform group-hover:-translate-x-0.5" /><span>收起侧栏</span></>}
        </button>
      )}
    </aside>
  )
}

function Clock() {
  const [t, setT] = useState(new Date())
  useEffect(() => { const i = setInterval(() => setT(new Date()), 30000); return () => clearInterval(i) }, [])
  const s = new Intl.DateTimeFormat('zh-CN', { timeZone: 'Asia/Shanghai', year: 'numeric', month: '2-digit', day: '2-digit', weekday: 'short', hour: '2-digit', minute: '2-digit', hour12: false }).format(t)
  return <div className="text-[12px] text-sub whitespace-nowrap hidden lg:block">{s} 北京时间</div>
}

function SearchBox() {
  const [q, setQ] = useState('')
  const [open, setOpen] = useState(false)
  const nav = useNavigate()
  const ref = useRef<HTMLDivElement>(null)
  const { data, isFetching } = useQuery({ queryKey: ['search', q], queryFn: () => api.get(`/api/search?q=${encodeURIComponent(q)}`), enabled: q.trim().length > 0 })
  useEffect(() => { const h = (e: MouseEvent) => !ref.current?.contains(e.target as Node) && setOpen(false); document.addEventListener('mousedown', h); return () => document.removeEventListener('mousedown', h) }, [])
  const go = (to: string) => { setOpen(false); setQ(''); nav(to) }
  const groups: [string, any[], (id: number) => string][] = data ? [
    ['情报', data.intelligence, (id) => `/intelligence?open=${id}`], ['选题', data.topics, () => '/topics'], ['作品', data.articles, (id) => `/editor?article=${id}`]] : []
  const total = data ? data.intelligence.length + data.topics.length + data.articles.length : 0
  return (
    <div ref={ref} className="relative w-[320px] max-w-full group">
      <Search className="w-4 h-4 absolute left-3 top-1/2 -translate-y-1/2 text-sub transition-colors group-focus-within:text-brand" />
      <input className="input !pl-9 !bg-soft/60 !border-transparent focus:!bg-card focus:!border-brand" placeholder="搜索情报 / 选题 / 作品" value={q} onFocus={() => setOpen(true)} onChange={(e) => { setQ(e.target.value); setOpen(true) }} />
      {open && q.trim() && (
        <div className="absolute top-11 left-0 right-0 card max-h-[420px] overflow-auto p-2 z-40">
          {isFetching && <div className="p-3 text-sub text-[12px] flex gap-2"><Spinner />搜索中</div>}
          {data && total === 0 && <div className="p-3 text-sub text-[12px]">没有匹配结果</div>}
          {groups.map(([name, rows, link]) => rows.length > 0 && (
            <div key={name}><div className="px-2 pt-2 pb-1 text-[11px] text-sub font-semibold">{name}</div>
              {rows.map((r: any) => <button key={r.id} onClick={() => go(link(r.id))} className="w-full text-left px-2 py-1.5 rounded-lg hover:bg-soft text-[13px]"><div className="truncate">{r.title}</div><div className="text-[11px] text-sub">{r.meta}</div></button>)}
            </div>))}
        </div>
      )}
    </div>
  )
}

function Bell_() {
  const [open, setOpen] = useState(false)
  const ref = useRef<HTMLDivElement>(null)
  const { data } = useQuery({ queryKey: ['wf-logs-bell'], queryFn: () => api.get('/api/workflows/logs?limit=8'), refetchInterval: 15000 })
  useEffect(() => { const h = (e: MouseEvent) => !ref.current?.contains(e.target as Node) && setOpen(false); document.addEventListener('mousedown', h); return () => document.removeEventListener('mousedown', h) }, [])
  const failed = (data || []).filter((r: any) => r.status === 'failed').length
  const names: Record<string, string> = { daily_intelligence: '情报采集', daily_topics: '智能选题', article_generation: '文案生成', image_generation: '图片生成', publish_pipeline: '发布任务' }
  return (
    <div ref={ref} className="relative">
      <button className="icon-btn relative group" onClick={() => setOpen(!open)} title="任务通知">
        <Bell className="w-[18px] h-[18px] transition-transform duration-200 group-hover:rotate-12" />
        {failed > 0 && <span className="absolute top-1.5 right-1.5 w-2 h-2 rounded-full bg-coral animate-pulse" />}
      </button>
      {open && (
        <div className="absolute right-0 top-11 w-[340px] card p-2 z-40 max-h-[420px] overflow-auto">
          <div className="px-2 py-1.5 font-semibold text-[13px]">通知 · 最近任务</div>
          {(!data || data.length === 0) && <div className="p-4 text-sub text-[12px]">暂无任务记录</div>}
          {(data || []).map((r: any) => (
            <NavLink key={r.run_id} to="/tasks" onClick={() => setOpen(false)} className="block px-2 py-2 rounded-lg hover:bg-soft">
              <div className="flex items-center justify-between text-[13px]"><span>{names[r.workflow_key] || r.workflow_key}</span>
                <span className={cn('text-[11px]', r.status === 'success' ? 'text-ok' : r.status === 'failed' ? 'text-risk' : 'text-brand')}>{r.status}</span></div>
              <div className="text-[11px] text-sub">{relTime(r.started_at)}{r.error ? ' · ' + r.error.slice(0, 50) : ''}</div>
            </NavLink>))}
        </div>
      )}
    </div>
  )
}

function UserMenu({ user, persona }: { user: any; persona: any }) {
  const nav = useNavigate()
  const qc = useQueryClient()
  const { toast } = useUI()
  const [open, setOpen] = useState(false)
  const [secOpen, setSecOpen] = useState(false)
  const [dname, setDname] = useState('')
  const [email, setEmail] = useState('')
  const [curPwd, setCurPwd] = useState('')
  const [newPwd, setNewPwd] = useState('')
  const [busy, setBusy] = useState(false)
  const [logoutAllBusy, setLogoutAllBusy] = useState(false)
  const ref = useRef<HTMLDivElement>(null)

  const { data: sessions = [], refetch: refetchSessions } = useQuery({
    queryKey: ['auth-sessions'],
    queryFn: () => api.get('/api/auth/sessions'),
    enabled: secOpen && Boolean(user),
  })

  useEffect(() => {
    const h = (e: MouseEvent) => !ref.current?.contains(e.target as Node) && setOpen(false)
    document.addEventListener('mousedown', h)
    return () => document.removeEventListener('mousedown', h)
  }, [])

  const openSecurity = () => {
    setDname(user?.display_name || '')
    setEmail(user?.email || '')
    setCurPwd('')
    setNewPwd('')
    setOpen(false)
    setSecOpen(true)
  }

  const saveSecurity = async (e: React.FormEvent) => {
    e.preventDefault()
    setBusy(true)
    try {
      const res = await api.patch('/api/auth/me', {
        display_name: dname,
        email,
        current_password: curPwd || undefined,
        new_password: newPwd || undefined,
      })
      if (res?.access_token) {
        authStorage.setTokens(res.access_token, res.refresh_token)
      }
      await qc.invalidateQueries({ queryKey: ['auth-status'] })
      if (secOpen) refetchSessions()
      setSecOpen(false)
      toast('账号信息已更新', 'ok')
    } catch (ex: any) {
      toast(ex.message || '更新失败', 'err')
    } finally {
      setBusy(false)
    }
  }

  const doLogout = async () => {
    await api.post('/api/auth/logout', {})
    authStorage.clear()
    await qc.invalidateQueries({ queryKey: ['auth-status'] })
  }

  const doLogoutAll = async () => {
    setLogoutAllBusy(true)
    try {
      await api.post('/api/auth/logout-all', {})
      authStorage.clear()
      setSecOpen(false)
      await qc.invalidateQueries({ queryKey: ['auth-status'] })
      toast('已下线全部登录设备', 'ok')
    } catch (ex: any) {
      toast(ex.message || '操作失败', 'err')
    } finally {
      setLogoutAllBusy(false)
    }
  }

  const label = user?.display_name || persona?.name || 'AI 创作者'
  const roleLabel = user?.role === 'admin' ? '管理员' : user ? '创作者' : '本地模式'
  const avatarBg = user?.avatar_color || '#6D5EF5'

  return (
    <div ref={ref} className="relative">
      <button
        onClick={() => setOpen(!open)}
        className="flex items-center gap-2 pl-1.5 pr-2.5 h-10 rounded-xl hover:bg-soft/80 transition-all duration-200 group"
      >
        <div
          className="w-8 h-8 rounded-full grid place-items-center text-white text-[12px] font-bold overflow-hidden shadow-sm transition-transform duration-200 group-hover:scale-105"
          style={{ backgroundColor: avatarBg }}
        >
          {persona?.avatar ? <img src={persona.avatar} className="w-full h-full object-cover" /> : label.slice(0, 1).toUpperCase()}
        </div>
        <div className="hidden xl:block text-[12px] leading-tight text-left">
          <div className="font-medium truncate max-w-[110px]">{label}</div>
          <div className="text-[11px] text-sub">{user?.username ? `@${user.username} · ${roleLabel}` : roleLabel}</div>
        </div>
        <ChevronDown className="w-3.5 h-3.5 text-sub transition-transform duration-200 group-hover:translate-y-0.5" />
      </button>

      {open && (
        <div className="absolute right-0 top-12 w-60 card p-2 z-50 space-y-1 text-[13px]">
          {user && (
            <div className="px-2.5 py-2 border-b border-line/70 mb-1">
              <div className="font-semibold flex items-center justify-between">
                <span className="truncate">{user.display_name}</span>
                <span className="text-[10px] px-2 py-0.5 rounded-full bg-brand-50 text-brand">{roleLabel}</span>
              </div>
              <div className="text-[11px] text-sub truncate mt-0.5">{user.email}</div>
            </div>
          )}
          <button onClick={openSecurity} className="w-full flex items-center gap-2 px-2.5 py-2 rounded-lg hover:bg-soft text-left">
            <ShieldCheck className="w-4 h-4 text-brand" />账号与安全设置
          </button>
          <button onClick={() => { setOpen(false); nav('/settings/persona') }} className="w-full flex items-center gap-2 px-2.5 py-2 rounded-lg hover:bg-soft text-left">
            <UserCircle className="w-4 h-4 text-sub" />AI 博主人设
          </button>
          {user && (
            <button onClick={doLogout} className="w-full flex items-center gap-2 px-2.5 py-2 rounded-lg hover:bg-risk/10 text-risk text-left">
              <LogOut className="w-4 h-4" />退出登录
            </button>
          )}
        </div>
      )}

      {secOpen && (
        <div className="fixed inset-0 z-50 bg-black/45 backdrop-blur-sm grid place-items-center p-4">
          <Card className="w-full max-w-md p-5 space-y-4">
            <div className="flex items-center justify-between font-semibold text-[15px]">
              <span className="flex items-center gap-2"><ShieldCheck className="w-4 h-4 text-brand" />账号与安全（JWT 认证）</span>
              <button className="btn-ghost !px-2" onClick={() => setSecOpen(false)}>关闭</button>
            </div>
            <form onSubmit={saveSecurity} className="space-y-3 text-[13px]">
              <div>
                <label className="label">显示昵称</label>
                <input className="input" value={dname} onChange={(e) => setDname(e.target.value)} />
              </div>
              <div>
                <label className="label">绑定邮箱</label>
                <input type="email" className="input" value={email} onChange={(e) => setEmail(e.target.value)} />
              </div>
              <div className="pt-2 border-t border-line/70 space-y-2.5">
                <div className="text-[12px] text-sub">修改密码（不修改请留空，修改后其他设备将自动下线）</div>
                <input type="password" className="input" value={curPwd} onChange={(e) => setCurPwd(e.target.value)} placeholder="当前密码" />
                <input type="password" className="input" value={newPwd} onChange={(e) => setNewPwd(e.target.value)} placeholder="新密码（至少 6 位）" />
              </div>
              {user && (
                <div className="pt-2 border-t border-line/70 space-y-2">
                  <div className="flex items-center justify-between text-[12px]">
                    <span className="text-sub">活跃登录会话（{(sessions as any[]).length}）</span>
                    <button
                      type="button"
                      disabled={logoutAllBusy}
                      onClick={doLogoutAll}
                      className="text-risk hover:underline disabled:opacity-50"
                    >
                      {logoutAllBusy ? '处理中…' : '下线全部设备'}
                    </button>
                  </div>
                  <div className="max-h-24 overflow-y-auto space-y-1 text-[11px] text-sub">
                    {(sessions as any[]).slice(0, 4).map((s: any) => (
                      <div key={s.id} className="flex items-center justify-between px-2 py-1 rounded bg-soft/60">
                        <span className="truncate max-w-[230px]">
                          {s.is_current ? '当前设备 · ' : ''}{s.ip_addr || '127.0.0.1'} · {(s.user_agent || 'Browser').slice(0, 28)}
                        </span>
                        <span className="shrink-0 ml-2">{fmtTime(s.last_used_at || s.created_at)}</span>
                      </div>
                    ))}
                  </div>
                </div>
              )}
              <div className="flex justify-end gap-2 pt-2">
                <button type="button" className="btn-ghost" onClick={() => setSecOpen(false)}>取消</button>
                <button type="submit" disabled={busy} className="btn-primary">
                  {busy ? <Spinner className="w-4 h-4" /> : '保存更改'}
                </button>
              </div>
            </form>
          </Card>
        </div>
      )}
    </div>
  )
}

export default function AppLayout() {
  const { theme, setTheme } = useUI()
  const nav = useNavigate()
  const [mobileNavOpen, setMobileNavOpen] = useState(false)
  const { data: authStatus } = useQuery({ queryKey: ['auth-status'], queryFn: () => api.get('/api/auth/status') })
  const { data: ov } = useQuery({ queryKey: ['dashboard'], queryFn: () => api.get('/api/dashboard/overview'), refetchInterval: 8000 })
  const { data: persona } = useQuery({ queryKey: ['persona'], queryFn: () => api.get('/api/settings/kv/persona') })
  const running: string[] = ov?.running_workflows || []
  const newWork = async () => { const a = await api.post('/api/articles', { title: '' }); nav(`/editor?article=${a.id}`) }
  return (
    <div className="flex flex-col h-screen overflow-hidden">
      <TitleBar />
      <div className="flex flex-1 min-h-0">
        <Sidebar />
        {mobileNavOpen && (
          <div className="fixed inset-0 z-50 md:hidden flex">
            <div className="fixed inset-0 bg-black/45 backdrop-blur-xs" onClick={() => setMobileNavOpen(false)} />
            <div className="relative z-10 h-full">
              <Sidebar mobile onNavigate={() => setMobileNavOpen(false)} />
            </div>
          </div>
        )}
        <div className="flex-1 min-w-0 flex flex-col overflow-auto">
          <header className="h-14 md:h-16 shrink-0 sticky top-0 z-30 flex items-center gap-2 md:gap-3 px-3 md:px-6 border-b border-line bg-bg/85 backdrop-blur">
            <button
              type="button"
              data-testid="mobile-nav-toggle"
              onClick={() => setMobileNavOpen(true)}
              className="md:hidden icon-btn !w-9 !h-9 shrink-0"
              title="打开菜单"
            >
              <Menu className="w-5 h-5" />
            </button>
            <Clock />
            <div className="hidden sm:block flex-1 min-w-0 max-w-md"><SearchBox /></div>
            <div className="flex-1" />
            <a
              href="/m/"
              className="md:hidden inline-flex items-center gap-1 text-[11px] font-medium px-2.5 h-8 rounded-lg border border-line bg-card text-ink shrink-0"
            >
              <Smartphone className="w-3.5 h-3.5 text-brand" />
              <span>移动版</span>
            </a>
            <NavLink to="/tasks" className={cn('hidden md:flex items-center gap-1.5 text-[12px] px-3 h-8 rounded-full transition-all duration-200 hover:scale-[1.03]', running.length ? 'bg-brand-50 text-brand' : 'bg-soft text-sub hover:text-ink')}>
              {running.length ? <><Spinner className="w-3.5 h-3.5" />{running.length} 个任务运行中</> : <><Activity className="w-3.5 h-3.5" />系统空闲</>}
            </NavLink>
            <Bell_ />
            <button className="icon-btn group" onClick={() => setTheme(theme === 'dark' ? 'light' : 'dark')} title="切换深色模式">
              {theme === 'dark'
                ? <Sun className="w-[18px] h-[18px] transition-transform duration-300 group-hover:rotate-45 text-amber-400" />
                : <Moon className="w-[18px] h-[18px] transition-transform duration-300 group-hover:-rotate-12" />}
            </button>
            <UserMenu user={authStatus?.user} persona={persona} />
            <button className="btn-primary group !px-2.5 md:!px-4 shrink-0" onClick={newWork}>
              <Plus className="w-4 h-4 transition-transform duration-200 group-hover:rotate-90" />
              <span className="hidden sm:inline">新建作品</span>
            </button>
          </header>
          <main className="flex-1 p-3 md:p-6 max-w-[1680px] w-full mx-auto"><Outlet /></main>
        </div>
      </div>
      <SupportConcierge />
      <ToastStack />
    </div>
  )
}
