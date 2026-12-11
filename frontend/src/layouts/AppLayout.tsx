import { useEffect, useRef, useState } from 'react'
import { NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { LayoutDashboard, ListChecks, CalendarDays, Globe2, Flame, Github, Wrench, PenSquare, FileText, Scissors, Wand2, FolderOpen, FileEdit, Send, BarChart3, Library, UserCircle, Cpu, Database, Settings, ChevronsLeft, ChevronsRight, Search, Bell, Moon, Sun, Plus, Activity, Bot, TrendingUp, LogOut } from 'lucide-react'
import { api, fmtTime, relTime } from '../services/api'
import { useUI } from '../stores/ui'
import { cn, Spinner, ToastStack } from '../components/ui'
import TitleBar from '../components/TitleBar'

const NAV = [
  { group: '工作台', items: [
    { to: '/agent', label: 'AI 智能体', icon: Bot },
    { to: '/', label: '创作驾驶舱', icon: LayoutDashboard, end: true },
    { to: '/tasks', label: '今日任务', icon: ListChecks },
    { to: '/calendar', label: '内容日历', icon: CalendarDays },
  ] },
  { group: '情报中心', items: [
    { to: '/intelligence', label: '全球 AI 情报', icon: Globe2, end: true },
    { to: '/viral-cases', label: '爆款分析与整合', icon: TrendingUp },
    { to: '/topics', label: '热点发现', icon: Flame },
    { to: '/intelligence?source_type=github', label: 'GitHub 开源', icon: Github },
    { to: '/intelligence?category=AI应用', label: 'AI 工具库', icon: Wrench },
  ] },
  { group: '内容创作', items: [
    { to: '/editor', label: 'AI 创作中心', icon: PenSquare },
    { to: '/wechat-editor', label: '公众号创作', icon: FileText },
    { to: '/video-clipper', label: '视频切片工坊', icon: Scissors },
    { to: '/visual-studio', label: 'AI 视觉工坊', icon: Wand2 },
    { to: '/articles', label: '作品管理', icon: FolderOpen, end: true },
    { to: '/articles?status=draft', label: '草稿箱', icon: FileEdit },
  ] },
  { group: '账号运营', items: [
    { to: '/publishing', label: '发布工作台', icon: Send },
    { to: '/analytics', label: '运营数据', icon: BarChart3 },
    { to: '/assets', label: '内容资产库', icon: Library },
  ] },
  { group: '系统设置', items: [
    { to: '/settings/persona', label: 'AI 博主人设', icon: UserCircle },
    { to: '/settings/models', label: '模型与 API', icon: Cpu },
    { to: '/settings/sources', label: '数据源管理', icon: Database },
    { to: '/settings/system', label: '系统配置', icon: Settings },
  ] },
]

function Sidebar() {
  const { collapsed, toggleCollapsed } = useUI()
  const loc = useLocation()
  const full = loc.pathname + loc.search
  return (
    <aside className={cn('shrink-0 h-full border-r border-line bg-card/70 backdrop-blur flex flex-col transition-all', collapsed ? 'w-[68px]' : 'w-[240px]')}>
      <div className="h-16 flex items-center gap-2.5 px-4">
        <div className="w-9 h-9 rounded-xl bg-gradient-to-br from-brand to-[#9B5CF6] grid place-items-center text-white font-black text-[15px] shadow-[0_6px_16px_rgba(109,94,245,.35)] shrink-0">AI</div>
        {!collapsed && <div className="leading-tight"><div className="font-bold text-[15px]">Creator Studio</div><div className="text-[11px] text-sub">博主智能创作工作台</div></div>}
      </div>
      <nav className="flex-1 overflow-y-auto px-3 pb-4">
        {NAV.map((g) => (
          <div key={g.group} className="mt-3">
            {!collapsed && <div className="px-3 mb-1 text-[11px] font-semibold tracking-wider text-sub/70">{g.group}</div>}
            {g.items.map((it) => {
              const hasQuery = it.to.includes('?')
              const path = it.to.split('?')[0]
              const active = hasQuery ? full === it.to : (it.end ? loc.pathname === path && !loc.search : loc.pathname.startsWith(path))
              return (
                <NavLink key={it.to} to={it.to} title={it.label}
                  className={cn('flex items-center gap-2.5 h-9 px-3 rounded-xl text-[13px] font-medium mb-0.5 transition', active ? 'bg-brand-50 text-brand dark:bg-brand/20' : 'text-sub hover:bg-soft hover:text-ink', collapsed && 'justify-center px-0')}>
                  <it.icon className="w-[17px] h-[17px] shrink-0" />{!collapsed && it.label}
                </NavLink>
              )
            })}
          </div>
        ))}
      </nav>
      <button onClick={toggleCollapsed} className="m-3 btn-ghost justify-start">{collapsed ? <ChevronsRight className="w-4 h-4" /> : <><ChevronsLeft className="w-4 h-4" />收起侧栏</>}</button>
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
    <div ref={ref} className="relative w-[320px] max-w-full">
      <Search className="w-4 h-4 absolute left-3 top-1/2 -translate-y-1/2 text-sub" />
      <input className="input !pl-9 !bg-soft/60 !border-transparent" placeholder="搜索情报 / 选题 / 作品" value={q} onFocus={() => setOpen(true)} onChange={(e) => { setQ(e.target.value); setOpen(true) }} />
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
      <button className="btn-ghost !px-2 relative" onClick={() => setOpen(!open)}><Bell className="w-[18px] h-[18px]" />{failed > 0 && <span className="absolute top-1 right-1 w-2 h-2 rounded-full bg-coral" />}</button>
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

export default function AppLayout() {
  const { theme, setTheme } = useUI()
  const nav = useNavigate()
  const qc = useQueryClient()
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
        <div className="flex-1 min-w-0 flex flex-col overflow-auto">
          <header className="h-16 shrink-0 sticky top-0 z-30 flex items-center gap-4 px-6 border-b border-line bg-bg/80 backdrop-blur">
            <Clock />
            <SearchBox />
            <div className="flex-1" />
            <NavLink to="/tasks" className={cn('hidden md:flex items-center gap-1.5 text-[12px] px-2.5 h-8 rounded-full', running.length ? 'bg-brand-50 text-brand' : 'bg-soft text-sub')}>
              {running.length ? <><Spinner className="w-3.5 h-3.5" />{running.length} 个任务运行中</> : <><Activity className="w-3.5 h-3.5" />系统空闲</>}
            </NavLink>
            <Bell_ />
            <button className="btn-ghost !px-2" onClick={() => setTheme(theme === 'dark' ? 'light' : 'dark')} title="切换深色模式">{theme === 'dark' ? <Sun className="w-[18px] h-[18px]" /> : <Moon className="w-[18px] h-[18px]" />}</button>
            {authStatus?.enabled && (
              <button
                className="btn-ghost !px-2 text-sub hover:text-risk"
                title="退出登录"
                onClick={async () => {
                  await api.post('/api/auth/logout', {})
                  await qc.invalidateQueries({ queryKey: ['auth-status'] })
                }}
              >
                <LogOut className="w-[18px] h-[18px]" />
              </button>
            )}
            <NavLink to="/settings/persona" className="flex items-center gap-2 pr-1">
              <div className="w-8 h-8 rounded-full bg-gradient-to-br from-brand to-coral grid place-items-center text-white text-[12px] font-bold overflow-hidden">{persona?.avatar ? <img src={persona.avatar} className="w-full h-full object-cover" /> : (persona?.name || 'AI').slice(0, 1)}</div>
              <div className="hidden xl:block text-[12px] leading-tight"><div className="font-medium">{persona?.name || 'AI 创作者'}</div><div className="text-sub">单用户本地</div></div>
            </NavLink>
            <button className="btn-primary" onClick={newWork}><Plus className="w-4 h-4" />新建作品</button>
          </header>
          <main className="flex-1 p-6 max-w-[1680px] w-full mx-auto"><Outlet /></main>
        </div>
      </div>
      <ToastStack />
    </div>
  )
}
