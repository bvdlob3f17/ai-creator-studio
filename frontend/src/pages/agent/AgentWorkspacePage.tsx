import { useEffect, useMemo, useRef, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useNavigate } from 'react-router-dom'
import {
  Bot, Plus, Send, Square, FolderOpen, Terminal, ChevronDown, ChevronRight,
  Sparkles, Trash2, PenSquare, Wand2, Archive, CheckCircle2, AlertTriangle,
  Shield, Search, Edit3, Check, X, Copy, FileText, ListTodo, Activity,
  PanelLeftClose, PanelLeftOpen, PanelRightClose, PanelRightOpen, Clock, Layers,
} from 'lucide-react'
import { api, authStorage, relTime } from '../../services/api'
import { useUI } from '../../stores/ui'
import { Badge, Card, ConfirmModal, Empty, Loading, Spinner, cn } from '../../components/ui'
import PhonePreview from '../../components/PhonePreview'
import MarkdownRenderer from '../../components/MarkdownRenderer'

const PLAYBOOKS = [
  { key: 'daily_pipeline', title: '今日热点全流程一键成稿', tag: '全自动', desc: '采集情报 → 6维选题 → 写文案 → 生成6张1080×1440图', prompt: '请执行今日热点全流程：自动筛选今日最优选题，生成小红书专业文案，并排版渲染 6 张 1080×1440 图文。' },
  { key: '', title: '最新 GitHub 开源项目种草', tag: 'CLI 实时', desc: '结合最新开源情报写一篇实测推荐', prompt: '结合今天情报库里的 GitHub 开源项目，挑一个最适合开发者和 AI 爱好者的项目，写一篇小红书种草文案（含标题、正文、话题）。' },
  { key: '', title: 'AI 技术深度解读', tag: '深度长文', desc: '用通俗类比讲透一个硬核大模型或 Agent 技术点', prompt: '从今天的情报中选择一条大模型或 AI Agent 动态，用专业但不晦涩的语言写一篇小红书技术解读。' },
  { key: '', title: '爆款选题头脑风暴', tag: '策划', desc: '给出 3 个差异化切入角度与封面主标题', prompt: '基于最近 AI 行业动态，帮我策划 3 个不同受众（开发者 / 产品经理 / 效率提升）的小红书选题与封面标题。' },
]

const QUICK_CHIPS = [
  { label: '去 AI 味润色', text: '请把上一条输出按照小红书真人笔记口吻做「去 AI 味」润色，保留核心干货。' },
  { label: '生成 3 个爆款标题', text: '请基于上面的内容，补充 3 个高点击率的小红书封面主标题和副标题。' },
  { label: '改写为公众号长文', text: '请将上面的核心内容扩写为一篇结构完整的微信公众号深度长文（含小标题和总结）。' },
]

interface PlanStep {
  id: string
  title: string
  status: 'pending' | 'running' | 'done' | 'error'
  detail?: string
  duration_ms?: number
}

function dateBucket(iso?: string | null): '今天' | '昨天' | '更早' {
  if (!iso) return '更早'
  const d = new Date(iso)
  const now = new Date()
  const startToday = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime()
  const startYesterday = startToday - 86400 * 1000
  const t = d.getTime()
  if (t >= startToday) return '今天'
  if (t >= startYesterday) return '昨天'
  return '更早'
}

function StepIcon({ status }: { status: string }) {
  if (status === 'running') return <Spinner className="w-3.5 h-3.5 text-brand shrink-0" />
  if (status === 'done') return <CheckCircle2 className="w-3.5 h-3.5 text-emerald-500 shrink-0" />
  if (status === 'error') return <AlertTriangle className="w-3.5 h-3.5 text-risk shrink-0" />
  return <span className="w-3.5 h-3.5 rounded-full border border-sub/40 inline-block shrink-0" />
}

function StepEvents({ events, streaming }: { events: any[]; streaming?: boolean }) {
  const [open, setOpen] = useState(Boolean(streaming))
  const visible = (events || []).filter((ev) => !['phase', 'plan', 'plan_update'].includes(ev.type))
  if (!visible.length) return null
  return (
    <div className="rounded-xl border border-line/80 bg-soft/45 text-[12px] overflow-hidden">
      <button
        type="button"
        onClick={() => setOpen(!open)}
        className="w-full px-3 py-2 flex items-center justify-between font-medium text-sub hover:text-ink transition-colors"
      >
        <span className="flex items-center gap-1.5">
          {streaming ? <Spinner className="w-3.5 h-3.5 text-brand" /> : <Terminal className="w-3.5 h-3.5 text-brand" />}
          <span>执行过程与工具调用（{visible.length}）</span>
        </span>
        {open ? <ChevronDown className="w-3.5 h-3.5" /> : <ChevronRight className="w-3.5 h-3.5" />}
      </button>
      {open && (
        <div className="px-3 pb-2.5 space-y-1.5 border-t border-line/50 pt-2 max-h-52 overflow-auto">
          {visible.map((ev, i) => (
            <div key={i} className="flex items-start gap-2 leading-relaxed">
              {ev.type === 'tool_call' && <Badge tone="brand" className="shrink-0">调用 {ev.name}</Badge>}
              {ev.type === 'tool_result' && <Badge tone="ok" className="shrink-0"><CheckCircle2 className="w-3 h-3" />{ev.name}</Badge>}
              {ev.type === 'thinking' && <Badge tone="gray" className="shrink-0">思考</Badge>}
              {ev.type === 'status' && <Badge tone="blue" className="shrink-0">状态</Badge>}
              {ev.type === 'error' && <Badge tone="risk" className="shrink-0"><AlertTriangle className="w-3 h-3" />错误</Badge>}
              <span className="text-ink/80 break-all">{ev.input || ev.output || ev.text || ev.message}</span>
            </div>
          ))}
        </div>
      )}
    </div>
  )
}

export default function AgentWorkspacePage() {
  const nav = useNavigate()
  const qc = useQueryClient()
  const { toast } = useUI()

  const [leftCollapsed, setLeftCollapsed] = useState(false)
  const [rightCollapsed, setRightCollapsed] = useState(false)
  const [playbooksOpen, setPlaybooksOpen] = useState(true)
  const [sessionSearch, setSessionSearch] = useState('')
  const [sessionFilter, setSessionFilter] = useState<'all' | 'artifacts' | 'error'>('all')
  const [renamingId, setRenamingId] = useState<number | null>(null)
  const [renameText, setRenameText] = useState('')

  const { data: eng } = useQuery({ queryKey: ['agent-engines'], queryFn: () => api.get('/api/agent/engines') })
  const { data: sessions = [], refetch: refetchList } = useQuery({
    queryKey: ['agent-sessions', sessionSearch, sessionFilter],
    queryFn: () => {
      const p = new URLSearchParams()
      if (sessionSearch.trim()) p.set('q', sessionSearch.trim())
      if (sessionFilter !== 'all') p.set('status', sessionFilter)
      const qs = p.toString()
      return api.get(`/api/agent/sessions${qs ? `?${qs}` : ''}`)
    },
  })
  const [sid, setSid] = useState<number | null>(null)
  const activeSid = sid ?? sessions[0]?.id ?? null

  const { data: detail, isLoading, refetch: refetchDetail } = useQuery({
    queryKey: ['agent-session', activeSid],
    queryFn: () => api.get(`/api/agent/sessions/${activeSid}`),
    enabled: !!activeSid,
  })

  const [prompt, setPrompt] = useState('')
  const [includeIntel, setIncludeIntel] = useState(true)
  const [streaming, setStreaming] = useState(false)
  const [elapsedSec, setElapsedSec] = useState(0)
  const [livePhase, setLivePhase] = useState<{ phase: string; label: string } | null>(null)
  const [livePlan, setLivePlan] = useState<PlanStep[]>([])
  const [liveEvents, setLiveEvents] = useState<any[]>([])
  const [liveText, setLiveText] = useState('')
  const [pendingUserMsg, setPendingUserMsg] = useState<{ content: string; created_at: string } | null>(null)
  const [planBannerOpen, setPlanBannerOpen] = useState(false)
  const [rightTab, setRightTab] = useState<'plan' | 'artifacts' | 'trace'>('plan')
  const [traceFilter, setTraceFilter] = useState<'all' | 'tool' | 'thinking' | 'plan' | 'error'>('all')
  const [delId, setDelId] = useState<number | null>(null)
  const endRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [detail?.messages?.length, pendingUserMsg?.content, liveText, liveEvents.length])

  useEffect(() => {
    if (!streaming) {
      setElapsedSec(0)
      return
    }
    const t0 = Date.now()
    const timer = setInterval(() => setElapsedSec(Math.floor((Date.now() - t0) / 1000)), 500)
    return () => clearInterval(timer)
  }, [streaming])

  const createSession = async (title = '新建 Agent 任务') => {
    const s = await api.post('/api/agent/sessions', { title })
    setSid(s.id)
    refetchList()
    return s.id as number
  }

  const commitRename = async (targetId: number) => {
    const clean = renameText.trim()
    setRenamingId(null)
    if (!clean) return
    await api.patch(`/api/agent/sessions/${targetId}`, { title: clean.slice(0, 60) })
    refetchList()
    if (targetId === activeSid) refetchDetail()
    toast('已重命名任务会话', 'ok')
  }

  const sendMessage = async (text: string, playbook = '') => {
    const q = text.trim()
    if (!q || streaming) return
    setPrompt('')
    setPendingUserMsg({ content: q, created_at: new Date().toISOString() })
    setStreaming(true)
    setLivePhase({ phase: 'planning', label: '初始化任务规划' })
    setLivePlan([])
    setLiveEvents([])
    setLiveText('')
    setRightTab('plan')
    setPlanBannerOpen(true)

    let targetSid = activeSid
    try {
      if (!targetSid) targetSid = await createSession(q.slice(0, 24))
      const token = authStorage.getToken()
      const headers: Record<string, string> = { 'Content-Type': 'application/json' }
      if (token) headers['Authorization'] = `Bearer ${token}`

      const res = await fetch(`/api/agent/sessions/${targetSid}/chat`, {
        method: 'POST',
        credentials: 'include',
        headers,
        body: JSON.stringify({ prompt: q, playbook, include_intel: includeIntel }),
      })
      if (!res.ok || !res.body) throw new Error(`HTTP ${res.status}`)

      const reader = res.body.getReader()
      const dec = new TextDecoder()
      let buf = ''
      while (true) {
        const { done, value } = await reader.read()
        if (done) break
        buf += dec.decode(value, { stream: true })
        const parts = buf.split('\n\n')
        buf = parts.pop() || ''
        for (const chunk of parts) {
          const line = chunk.trim()
          if (!line.startsWith('data:')) continue
          try {
            const ev = JSON.parse(line.slice(5).trim())
            if (ev.type === 'text') {
              setLiveText((p) => p + (ev.delta || ''))
            } else if (ev.type === 'phase') {
              setLivePhase({ phase: ev.phase, label: ev.label || ev.phase })
              setLiveEvents((p) => [...p, ev])
            } else if (ev.type === 'plan') {
              setLivePlan(ev.steps || [])
              setLiveEvents((p) => [...p, ev])
            } else if (ev.type === 'plan_update') {
              setLivePlan((prev) =>
                prev.map((s) =>
                  s.id === ev.step_id
                    ? {
                        ...s,
                        status: ev.status,
                        detail: ev.detail || s.detail,
                        duration_ms: ev.duration_ms || s.duration_ms,
                      }
                    : s
                )
              )
              setLiveEvents((p) => [...p, ev])
            } else if (ev.type === 'artifacts') {
              if (ev.artifacts?.article_id || ev.artifacts?.deliverable) {
                setRightTab('artifacts')
              }
            } else if (!['done', 'session'].includes(ev.type)) {
              setLiveEvents((p) => [...p, ev])
            }
          } catch { /* ignore partial */ }
        }
      }
      await refetchDetail()
      setPendingUserMsg(null)
      refetchList()
      qc.invalidateQueries({ queryKey: ['articles'] })
      qc.invalidateQueries({ queryKey: ['dashboard'] })
    } catch (e: any) {
      if (targetSid) {
        await refetchDetail().catch(() => {})
      }
      toast(`Agent 执行失败：${e.message}`, 'err')
    } finally {
      setPendingUserMsg(null)
      setStreaming(false)
      setLivePhase(null)
      setLivePlan([])
      setLiveEvents([])
      setLiveText('')
    }
  }

  const stopRun = async () => {
    if (!activeSid) return
    await api.post(`/api/agent/sessions/${activeSid}/stop`)
    toast('已发送停止信号')
  }

  const pickDir = async () => {
    if (!activeSid) return
    if (window.desktopAPI?.selectDirectory) {
      const dir = await window.desktopAPI.selectDirectory()
      if (dir) {
        await api.patch(`/api/agent/sessions/${activeSid}`, { workspace_dir: dir })
        refetchDetail()
      }
    } else {
      const dir = window.prompt('输入工作区目录路径', detail?.workspace_dir || '')
      if (dir) {
        await api.patch(`/api/agent/sessions/${activeSid}`, { workspace_dir: dir })
        refetchDetail()
      }
    }
  }

  const copyText = async (txt: string, msg = '已复制到剪贴板') => {
    try {
      await navigator.clipboard.writeText(txt)
      toast(msg, 'ok')
    } catch {
      toast('复制失败', 'err')
    }
  }

  const importToXhs = async (messageId: number) => {
    const r = await api.post(`/api/agent/sessions/${activeSid}/import-to-article`, { message_id: messageId })
    toast('已导入小红书作品草稿', 'ok')
    nav(`/editor?article=${r.article_id}`)
  }

  const importToWechat = async (messageId: number) => {
    const r = await api.post(`/api/agent/sessions/${activeSid}/import-to-wechat`, { message_id: messageId })
    toast('已导入公众号创作中心', 'ok')
    nav(`/wechat-editor?id=${r.wechat_id}`)
  }

  const msgs: any[] = detail?.messages || []
  const lastAsstMsg = [...msgs].reverse().find((m) => m.role === 'assistant')
  const latestArtMsg = [...msgs].reverse().find((m) => m.artifacts?.article_id || m.artifacts?.image_urls?.length)
  const artf = latestArtMsg?.artifacts || lastAsstMsg?.artifacts || {}
  const deliverable = artf?.deliverable || null
  const activePlan: PlanStep[] = streaming ? livePlan : (lastAsstMsg?.artifacts?.plan || [])
  const timelineEvents: any[] = streaming
    ? liveEvents
    : (lastAsstMsg?.events || [])

  const donePlanCount = activePlan.filter((s) => s.status === 'done').length
  const planProgress = activePlan.length ? Math.round((donePlanCount / activePlan.length) * 100) : 0

  const taskStatusBadge = useMemo(() => {
    if (streaming) {
      const shortMap: Record<string, string> = {
        planning: '规划中',
        executing: '执行中',
        synthesizing: '整理中',
      }
      const shortLabel = (livePhase?.phase && shortMap[livePhase.phase]) || '执行中'
      return {
        tone: 'brand' as const,
        text: `${shortLabel} · ${elapsedSec}s`,
        pulse: true,
      }
    }
    if (lastAsstMsg?.status === 'error' || detail?.status === 'error') {
      return { tone: 'risk' as const, text: '执行失败', pulse: false }
    }
    if (lastAsstMsg?.status === 'done') {
      const sec = lastAsstMsg.duration_ms ? ` · ${(lastAsstMsg.duration_ms / 1000).toFixed(1)}s` : ''
      return { tone: 'ok' as const, text: `已完成${sec}`, pulse: false }
    }
    return { tone: 'gray' as const, text: '空闲就绪', pulse: false }
  }, [streaming, livePhase, elapsedSec, lastAsstMsg, detail?.status])

  const selectedEngineKey = detail?.engine || eng?.default_engine || 'http_llm'
  const selectedCli = (eng?.cli_engines || []).find((c: any) => c.provider === selectedEngineKey)

  const groupedSessions = useMemo(() => {
    const buckets: Record<'今天' | '昨天' | '更早', any[]> = { '今天': [], '昨天': [], '更早': [] }
    for (const s of sessions) {
      buckets[dateBucket(s.updated_at || s.created_at)].push(s)
    }
    return (['今天', '昨天', '更早'] as const)
      .map((label) => ({ label, items: buckets[label] }))
      .filter((g) => g.items.length > 0)
  }, [sessions])

  const filteredTrace = useMemo(() => {
    return timelineEvents.filter((ev) => {
      if (traceFilter === 'all') return true
      if (traceFilter === 'tool') return ev.type === 'tool_call' || ev.type === 'tool_result'
      if (traceFilter === 'thinking') return ev.type === 'thinking' || ev.type === 'status'
      if (traceFilter === 'plan') return ['phase', 'plan', 'plan_update'].includes(ev.type)
      if (traceFilter === 'error') return ev.type === 'error'
      return true
    })
  }, [timelineEvents, traceFilter])

  return (
    <div className="flex gap-3.5 h-[calc(100vh-116px)] min-h-[600px] overflow-hidden">
      {/* LEFT: Collapsible Task History & Playbooks */}
      {!leftCollapsed && (
        <Card className="w-[236px] xl:w-[264px] shrink-0 p-3 flex flex-col overflow-hidden">
          <button
            data-testid="agent-new-session"
            className="btn-primary w-full mb-2.5"
            onClick={() => createSession()}
          >
            <Plus className="w-4 h-4" />新建 Agent 任务
          </button>

          {/* Collapsible Playbooks */}
          <div className="mb-2.5 border-b border-line/70 pb-2.5">
            <button
              type="button"
              onClick={() => setPlaybooksOpen(!playbooksOpen)}
              className="w-full flex items-center justify-between px-1 py-1 text-[11px] font-semibold text-sub hover:text-ink"
            >
              <span>快捷创作剧本（Playbooks）</span>
              {playbooksOpen ? <ChevronDown className="w-3.5 h-3.5" /> : <ChevronRight className="w-3.5 h-3.5" />}
            </button>
            {playbooksOpen && (
              <div className="space-y-1.5 mt-1.5">
                {PLAYBOOKS.map((p) => (
                  <button
                    key={p.title}
                    disabled={streaming}
                    onClick={() => sendMessage(p.prompt, p.key)}
                    className="w-full text-left p-2 rounded-xl border border-line/70 hover:border-brand/50 hover:bg-soft/60 transition group"
                  >
                    <div className="flex items-center justify-between gap-1">
                      <span className="font-medium text-[11.5px] flex items-center gap-1.5 truncate group-hover:text-brand">
                        <Sparkles className="w-3 h-3 text-brand shrink-0" />
                        <span className="truncate">{p.title}</span>
                      </span>
                      <span className="text-[9.5px] px-1.5 py-0.5 rounded bg-soft text-sub shrink-0">{p.tag}</span>
                    </div>
                    <div className="text-[10.5px] text-sub mt-0.5 line-clamp-1">{p.desc}</div>
                  </button>
                ))}
              </div>
            )}
          </div>

          {/* Search & Filter */}
          <div className="space-y-1.5 mb-2">
            <div className="relative">
              <Search className="w-3.5 h-3.5 absolute left-2.5 top-1/2 -translate-y-1/2 text-sub" />
              <input
                data-testid="agent-session-search"
                value={sessionSearch}
                onChange={(e) => setSessionSearch(e.target.value)}
                placeholder="搜索历史任务…"
                className="input !h-8 !pl-8 !text-[11.5px]"
              />
            </div>
            <div className="flex items-center gap-1 text-[11px]">
              {([['all', '全部'], ['artifacts', '含产物'], ['error', '异常']] as const).map(([k, lbl]) => (
                <button
                  key={k}
                  type="button"
                  onClick={() => setSessionFilter(k)}
                  className={cn(
                    'flex-1 py-1 rounded-lg font-medium transition-colors',
                    sessionFilter === k ? 'bg-brand-50 text-brand dark:bg-brand/20' : 'text-sub hover:bg-soft'
                  )}
                >
                  {lbl}
                </button>
              ))}
            </div>
          </div>

          {/* Grouped History Sessions */}
          <div className="flex-1 overflow-y-auto space-y-2.5 pr-0.5">
            {groupedSessions.length === 0 && (
              <div className="text-center text-[11.5px] text-sub py-6">暂无匹配的历史任务</div>
            )}
            {groupedSessions.map((grp) => (
              <div key={grp.label} className="space-y-1">
                <div className="text-[10.5px] font-semibold text-sub/80 px-1.5">{grp.label}</div>
                {grp.items.map((s: any) => {
                  const isActive = activeSid === s.id
                  const isErr = s.status === 'error'
                  const isRun = s.status === 'running'
                  return (
                    <div
                      key={s.id}
                      data-testid={`agent-session-item-${s.id}`}
                      onClick={() => { if (renamingId !== s.id) setSid(s.id) }}
                      className={cn(
                        'group p-2 rounded-xl cursor-pointer transition border border-transparent',
                        isActive ? 'bg-brand-50/90 border-brand/25 text-brand dark:bg-brand/20' : 'hover:bg-soft/80'
                      )}
                    >
                      <div className="flex items-center justify-between gap-1.5">
                        <div className="flex items-center gap-1.5 min-w-0 flex-1">
                          <span
                            className={cn(
                              'w-2 h-2 rounded-full shrink-0',
                              isRun ? 'bg-brand animate-pulse' : isErr ? 'bg-risk' : s.has_artifacts ? 'bg-emerald-500' : 'bg-slate-400/70'
                            )}
                          />
                          {renamingId === s.id ? (
                            <div className="flex items-center gap-1 flex-1 min-w-0" onClick={(e) => e.stopPropagation()}>
                              <input
                                autoFocus
                                value={renameText}
                                onChange={(e) => setRenameText(e.target.value)}
                                onKeyDown={(e) => {
                                  if (e.key === 'Enter') commitRename(s.id)
                                  if (e.key === 'Escape') setRenamingId(null)
                                }}
                                className="input !h-6 !px-1.5 !text-[11.5px] flex-1 min-w-0"
                              />
                              <button type="button" onClick={() => commitRename(s.id)} className="text-emerald-600 p-0.5"><Check className="w-3 h-3" /></button>
                              <button type="button" onClick={() => setRenamingId(null)} className="text-sub p-0.5"><X className="w-3 h-3" /></button>
                            </div>
                          ) : (
                            <span className="font-medium text-[12px] truncate">{s.title}</span>
                          )}
                        </div>
                        {renamingId !== s.id && (
                          <div className="flex items-center gap-0.5 opacity-0 group-hover:opacity-100 transition-opacity shrink-0">
                            <button
                              type="button"
                              title="重命名"
                              onClick={(e) => {
                                e.stopPropagation()
                                setRenamingId(s.id)
                                setRenameText(s.title)
                              }}
                              className="p-1 text-sub hover:text-brand rounded"
                            >
                              <Edit3 className="w-3 h-3" />
                            </button>
                            <button
                              type="button"
                              title="删除会话"
                              onClick={(e) => { e.stopPropagation(); setDelId(s.id) }}
                              className="p-1 text-sub hover:text-risk rounded"
                            >
                              <Trash2 className="w-3 h-3" />
                            </button>
                          </div>
                        )}
                      </div>
                      <div className="flex items-center justify-between text-[10px] text-sub mt-1 pl-3.5">
                        <span className="flex items-center gap-1.5 truncate">
                          <span>{s.engine === 'claude_cli' ? 'Claude' : s.engine === 'codex_cli' ? 'Codex' : 'HTTP LLM'}</span>
                          {s.message_count > 0 && <span>· {s.message_count}条</span>}
                          {s.has_artifacts && <span className="px-1 rounded bg-emerald-500/15 text-emerald-600 dark:text-emerald-300">产物</span>}
                        </span>
                        <span className="shrink-0">{relTime(s.updated_at || s.created_at)}</span>
                      </div>
                    </div>
                  )
                })}
              </div>
            ))}
          </div>
        </Card>
      )}

      {/* CENTER: Single-Row Control Bar + Plan Strip + Markdown Stream + Composer */}
      <Card className="flex-1 min-w-0 flex flex-col overflow-hidden">
        {/* Overlap-Proof Two-Row Enterprise Header */}
        <div
          data-testid="agent-topbar"
          className="shrink-0 border-b border-line bg-card"
        >
          {/* Row 1: Title & Live Status */}
          <div className="h-10 px-3 flex items-center justify-between gap-2 overflow-hidden">
            <div className="flex items-center gap-2 min-w-0 flex-1 overflow-hidden">
              <button
                type="button"
                onClick={() => setLeftCollapsed(!leftCollapsed)}
                title={leftCollapsed ? '展开历史会话栏' : '收起历史会话栏'}
                className="icon-btn !w-7 !h-7 shrink-0"
              >
                {leftCollapsed ? <PanelLeftOpen className="w-4 h-4" /> : <PanelLeftClose className="w-4 h-4" />}
              </button>
              <Bot className="w-4 h-4 text-brand shrink-0" />
              <span className="font-semibold text-[13px] truncate min-w-0" title={detail?.title || 'AI 智能体工作台'}>
                {detail?.title || 'AI 智能体工作台'}
              </span>
            </div>

            <div className="flex items-center gap-1.5 shrink-0">
              <span data-testid="agent-task-status" className="shrink-0">
                <Badge
                  tone={taskStatusBadge.tone}
                  className={cn('whitespace-nowrap', taskStatusBadge.pulse && 'animate-pulse')}
                >
                  {taskStatusBadge.text}
                </Badge>
              </span>
              <button
                type="button"
                data-testid="agent-toggle-inspector"
                onClick={() => setRightCollapsed(!rightCollapsed)}
                title={rightCollapsed ? '展开任务规划与产物面板' : '收起右侧面板'}
                className="icon-btn !w-7 !h-7 shrink-0"
              >
                {rightCollapsed ? <PanelRightOpen className="w-4 h-4" /> : <PanelRightClose className="w-4 h-4" />}
              </button>
            </div>
          </div>

          {/* Row 2: Engine, Workspace & Permission Controls */}
          <div className="px-3 py-1.5 border-t border-line/60 bg-soft/30 flex items-center gap-2 overflow-hidden">
            <select
              className="input !h-7 flex-1 min-w-[120px] max-w-[230px] !px-2 text-[11.5px]"
              value={selectedEngineKey}
              title={selectedCli?.warning || ''}
              onChange={async (e) => {
                if (activeSid) {
                  await api.patch(`/api/agent/sessions/${activeSid}`, { engine: e.target.value })
                  refetchDetail()
                  refetchList()
                }
              }}
            >
              {(eng?.cli_engines || []).map((c: any) => (
                <option key={c.provider} value={c.provider} disabled={!c.available}>
                  {c.name} {!c.available ? '(未装)' : c.reachable === false ? '(代理离线·自动回退)' : '✓'}
                </option>
              ))}
              <option value="http_llm">HTTP 大模型 ({eng?.http_llm?.name || 'API'})</option>
            </select>
            {selectedCli?.reachable === false && (
              <span
                className="shrink-0 text-amber-500 inline-flex items-center"
                title={selectedCli.warning || '本地代理离线，执行时将自动回退至 HTTP 大模型'}
              >
                <AlertTriangle className="w-3.5 h-3.5" />
              </span>
            )}
            <button
              type="button"
              onClick={pickDir}
              className="btn-outline !h-7 !px-2 text-[11.5px] min-w-0 max-w-[150px] shrink"
              title={detail?.workspace_dir}
            >
              <FolderOpen className="w-3.5 h-3.5 shrink-0" />
              <span className="truncate">{detail?.workspace_dir?.split(/[/\\]/).pop() || '工作区'}</span>
            </button>
            <select
              className="input !h-7 !w-[88px] !px-2 text-[11.5px] shrink-0"
              value={detail?.permission_mode || 'safe_readonly'}
              onChange={async (e) => {
                if (activeSid) {
                  await api.patch(`/api/agent/sessions/${activeSid}`, { permission_mode: e.target.value })
                  refetchDetail()
                }
              }}
            >
              <option value="safe_readonly">只读安全</option>
              <option value="workspace_write">工作区可写</option>
            </select>
          </div>
        </div>

        {/* Pinned Live Task Plan Strip */}
        {activePlan.length > 0 && (
          <div className="shrink-0 border-b border-line bg-soft/45 px-3.5 py-2 text-[12px]">
            <div className="flex items-center justify-between gap-2">
              <button
                type="button"
                onClick={() => setPlanBannerOpen(!planBannerOpen)}
                className="flex items-center gap-2 font-medium text-ink hover:text-brand transition-colors"
              >
                <ListTodo className="w-3.5 h-3.5 text-brand" />
                <span>任务规划进度：{donePlanCount}/{activePlan.length} 步</span>
                {planBannerOpen ? <ChevronDown className="w-3.5 h-3.5 text-sub" /> : <ChevronRight className="w-3.5 h-3.5 text-sub" />}
              </button>
              <div className="flex items-center gap-2 w-40">
                <div className="flex-1 h-1.5 rounded-full bg-line overflow-hidden">
                  <div
                    className="h-full bg-gradient-to-r from-brand to-emerald-500 transition-all duration-300"
                    style={{ width: `${planProgress}%` }}
                  />
                </div>
                <span className="text-[11px] text-sub w-8 text-right">{planProgress}%</span>
              </div>
            </div>
            {planBannerOpen && (
              <div className="mt-2 grid grid-cols-1 sm:grid-cols-2 gap-1.5">
                {activePlan.map((st) => (
                  <div
                    key={st.id}
                    className={cn(
                      'flex items-center justify-between gap-2 px-2.5 py-1.5 rounded-lg border text-[11.5px]',
                      st.status === 'running' ? 'border-brand/40 bg-brand-50/60 dark:bg-brand/15' : 'border-line/70 bg-card/70'
                    )}
                  >
                    <span className="flex items-center gap-1.5 min-w-0">
                      <StepIcon status={st.status} />
                      <span className="truncate font-medium">{st.title}</span>
                    </span>
                    {st.duration_ms ? <span className="text-[10px] text-sub shrink-0">{(st.duration_ms / 1000).toFixed(1)}s</span> : null}
                  </div>
                ))}
              </div>
            )}
          </div>
        )}

        {/* Conversation Stream */}
        <div className="flex-1 overflow-y-auto p-4 space-y-4">
          {!activeSid && !streaming && !pendingUserMsg ? (
            <div className="py-6 space-y-5">
              <Empty
                icon={<Bot className="w-6 h-6" />}
                title="企业级 AI 创作智能体工作台"
                desc="支持实时任务规划（Plan）、工具执行时间线、Markdown 富文本排版与右侧产物自动提取。选择下方剧本或直接输入任务开始。"
              />
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5 max-w-2xl mx-auto">
                {PLAYBOOKS.map((p) => (
                  <button
                    key={p.title}
                    onClick={() => sendMessage(p.prompt, p.key)}
                    className="text-left p-3.5 rounded-2xl border border-line hover:border-brand/50 hover:bg-soft/60 transition group"
                  >
                    <div className="flex items-center justify-between">
                      <span className="font-semibold text-[13px] group-hover:text-brand flex items-center gap-1.5">
                        <Sparkles className="w-3.5 h-3.5 text-brand" />{p.title}
                      </span>
                      <Badge tone="brand">{p.tag}</Badge>
                    </div>
                    <div className="text-[11.5px] text-sub mt-1">{p.desc}</div>
                  </button>
                ))}
              </div>
            </div>
          ) : isLoading && !streaming && !pendingUserMsg ? <Loading /> : (
            <>
              {msgs.map((m: any) => (
                <div key={m.id} className={cn('space-y-2', m.role === 'user' ? 'flex flex-col items-end' : '')}>
                  {m.role === 'user' ? (
                    <div className="max-w-[85%] space-y-1">
                      <div className="rounded-2xl rounded-tr-sm bg-brand text-white px-4 py-2.5 text-[13px] whitespace-pre-wrap shadow-sm">
                        {m.content}
                      </div>
                      <div className="flex justify-end items-center gap-2 text-[10.5px] text-sub pr-1">
                        <span>{relTime(m.created_at)}</span>
                        <button type="button" onClick={() => copyText(m.content)} className="hover:text-brand">复制</button>
                      </div>
                    </div>
                  ) : (
                    <div className="space-y-2">
                      <StepEvents events={m.events} />
                      <div className={cn(
                        'rounded-2xl border p-4 shadow-sm',
                        m.status === 'error' ? 'border-risk/40 bg-risk/5' : 'border-line bg-card',
                      )}>
                        {m.content ? (
                          <MarkdownRenderer content={m.content} />
                        ) : (
                          <div className={cn('text-[13px]', m.status === 'error' ? 'text-risk' : 'text-sub')}>
                            {m.status === 'error'
                              ? ([...(m.events || [])].reverse().find((ev: any) => ev.type === 'error')?.message || '执行出错，请展开上方步骤或右侧「执行追踪」查看详情。')
                              : '…'}
                          </div>
                        )}
                      </div>
                      <div className="flex flex-wrap items-center gap-2 text-[11px] text-sub px-1">
                        <Badge>{m.engine}</Badge>
                        {m.duration_ms > 0 && (
                          <span className="inline-flex items-center gap-1">
                            <Clock className="w-3 h-3" />{(m.duration_ms / 1000).toFixed(1)}s
                          </span>
                        )}
                        <div className="flex items-center gap-2.5 ml-auto">
                          {m.content && (
                            <button type="button" onClick={() => copyText(m.content)} className="hover:text-ink inline-flex items-center gap-1">
                              <Copy className="w-3 h-3" />复制正文
                            </button>
                          )}
                          {m.status !== 'error' && m.content && !m.artifacts?.article_id && (
                            <>
                              <button
                                type="button"
                                onClick={() => importToXhs(m.id)}
                                className="text-brand hover:underline inline-flex items-center gap-1"
                              >
                                <PenSquare className="w-3 h-3" />导入小红书
                              </button>
                              <button
                                type="button"
                                onClick={() => importToWechat(m.id)}
                                className="text-emerald-600 dark:text-emerald-400 hover:underline inline-flex items-center gap-1"
                              >
                                <FileText className="w-3 h-3" />导入公众号
                              </button>
                            </>
                          )}
                          {m.status !== 'error' && (m.artifacts?.article_id || m.artifacts?.deliverable) && (
                            <button
                              type="button"
                              onClick={() => { setRightCollapsed(false); setRightTab('artifacts') }}
                              className="text-brand hover:underline inline-flex items-center gap-1"
                            >
                              <Layers className="w-3 h-3" />查看产物
                            </button>
                          )}
                        </div>
                      </div>
                    </div>
                  )}
                </div>
              ))}

              {pendingUserMsg && (
                <div data-testid="agent-pending-user-msg" className="space-y-2 flex flex-col items-end">
                  <div className="max-w-[85%] space-y-1">
                    <div className="rounded-2xl rounded-tr-sm bg-brand text-white px-4 py-2.5 text-[13px] whitespace-pre-wrap shadow-sm">
                      {pendingUserMsg.content}
                    </div>
                    <div className="flex justify-end items-center gap-2 text-[10.5px] text-sub pr-1">
                      <span>刚刚</span>
                      <button type="button" onClick={() => copyText(pendingUserMsg.content)} className="hover:text-brand">复制</button>
                    </div>
                  </div>
                </div>
              )}

              {streaming && (
                <div className="space-y-2">
                  <StepEvents events={liveEvents} streaming />
                  <div className="rounded-2xl border border-brand/35 bg-card p-4 shadow-sm">
                    {liveText ? (
                      <MarkdownRenderer content={liveText} />
                    ) : (
                      <div className="flex items-center gap-2 text-[13px] text-sub">
                        <Spinner className="w-4 h-4 text-brand" />
                        <span>{livePhase?.label || '智能体正在思考与执行中…'}</span>
                      </div>
                    )}
                  </div>
                </div>
              )}
              <div ref={endRef} />
            </>
          )}
        </div>

        {/* Composer */}
        <div className="p-3 border-t border-line bg-card/80 space-y-2">
          <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-sub">
            <label className="flex items-center gap-1.5 cursor-pointer">
              <input type="checkbox" checked={includeIntel} onChange={(e) => setIncludeIntel(e.target.checked)} />
              <span>自动注入今日高价值 AI 情报上下文</span>
            </label>
            <div className="flex items-center gap-1.5">
              {msgs.length > 0 && !streaming && QUICK_CHIPS.map((c) => (
                <button
                  key={c.label}
                  type="button"
                  onClick={() => sendMessage(c.text)}
                  className="px-2 py-0.5 rounded-full border border-line hover:border-brand/50 hover:text-brand transition-colors"
                >
                  {c.label}
                </button>
              ))}
              <span className="hidden sm:inline-flex items-center gap-1 pl-1">
                <Shield className="w-3 h-3" />{detail?.permission_mode === 'workspace_write' ? '工作区可写' : '只读安全'}
              </span>
            </div>
          </div>
          <div className="flex gap-2">
            <textarea
              data-testid="agent-prompt-input"
              className="textarea !min-h-[44px] h-14 flex-1"
              placeholder="输入创作任务或技术问题，Enter 发送（Shift+Enter 换行）…"
              value={prompt}
              onChange={(e) => setPrompt(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' && !e.shiftKey) {
                  e.preventDefault()
                  sendMessage(prompt)
                }
              }}
            />
            {streaming ? (
              <button data-testid="agent-send-btn" className="btn-danger h-14 px-4" onClick={stopRun}>
                <Square className="w-4 h-4" />停止
              </button>
            ) : (
              <button
                data-testid="agent-send-btn"
                className="btn-primary h-14 px-4"
                disabled={!prompt.trim()}
                onClick={() => sendMessage(prompt)}
              >
                <Send className="w-4 h-4" />发送
              </button>
            )}
          </div>
        </div>
      </Card>

      {/* RIGHT: Collapsible Enterprise Inspector (Task Plan / Deliverables / Trace) */}
      {!rightCollapsed && (
        <Card className="w-[310px] xl:w-[376px] 2xl:w-[410px] shrink-0 p-3.5 flex flex-col overflow-hidden">
          <div className="flex items-center justify-between gap-2 mb-3">
            <div data-testid="agent-inspector-tabs" className="grid grid-cols-3 bg-soft/80 p-1 rounded-xl gap-1 text-[11.5px] flex-1">
              {([
                ['plan', '任务规划', ListTodo],
                ['artifacts', '交付产物', Layers],
                ['trace', '执行追踪', Activity],
              ] as const).map(([key, label, Icon]) => (
                <button
                  key={key}
                  type="button"
                  data-testid={`agent-tab-${key}`}
                  onClick={() => setRightTab(key)}
                  className={cn(
                    'py-1.5 rounded-lg font-medium flex items-center justify-center gap-1 transition-all',
                    rightTab === key ? 'bg-card text-brand shadow-sm' : 'text-sub hover:text-ink'
                  )}
                >
                  <Icon className="w-3.5 h-3.5" />{label}
                </button>
              ))}
            </div>
            {artf?.article_id && (
              <button className="btn-soft !h-8 !px-2.5 text-[11.5px] shrink-0" onClick={() => nav(`/publishing?article=${artf.article_id}`)}>
                去发布 →
              </button>
            )}
          </div>

          <div className="flex-1 overflow-y-auto space-y-3 pr-0.5">
            {/* TAB 1: TASK PLAN & LIVE TIMELINE */}
            {rightTab === 'plan' && (
              <>
                <div className="rounded-xl border border-line bg-soft/45 p-3 space-y-2">
                  <div className="flex items-center justify-between">
                    <span className="text-[12px] font-semibold text-ink">当前任务状态</span>
                    <Badge tone={taskStatusBadge.tone}>{taskStatusBadge.text}</Badge>
                  </div>
                  <div className="grid grid-cols-2 gap-2 text-[11px] text-sub">
                    <div>执行引擎：<span className="text-ink font-medium">{detail?.engine || '—'}</span></div>
                    <div>权限模式：<span className="text-ink font-medium">{detail?.permission_mode === 'workspace_write' ? '工作区可写' : '只读安全'}</span></div>
                  </div>
                  {activePlan.length > 0 && (
                    <div className="space-y-1 pt-1">
                      <div className="flex justify-between text-[11px] text-sub">
                        <span>步骤完成度</span>
                        <span>{donePlanCount}/{activePlan.length}（{planProgress}%）</span>
                      </div>
                      <div className="h-1.5 rounded-full bg-line overflow-hidden">
                        <div className="h-full bg-gradient-to-r from-brand to-emerald-500 transition-all duration-300" style={{ width: `${planProgress}%` }} />
                      </div>
                    </div>
                  )}
                </div>

                {activePlan.length > 0 ? (
                  <div className="space-y-2">
                    <div className="text-[11.5px] font-semibold text-sub px-0.5">任务执行计划（Plan Checklist）</div>
                    {activePlan.map((st, idx) => (
                      <div
                        key={st.id}
                        className={cn(
                          'rounded-xl border p-2.5 space-y-1 transition-all',
                          st.status === 'running' ? 'border-brand/45 bg-brand-50/50 dark:bg-brand/15' : 'border-line bg-card'
                        )}
                      >
                        <div className="flex items-center justify-between gap-2 text-[12px]">
                          <span className="flex items-center gap-2 font-medium">
                            <StepIcon status={st.status} />
                            <span>{idx + 1}. {st.title}</span>
                          </span>
                          {st.duration_ms ? <span className="text-[10.5px] text-sub">{(st.duration_ms / 1000).toFixed(1)}s</span> : null}
                        </div>
                        {st.detail && <div className="text-[11px] text-sub pl-5 leading-snug">{st.detail}</div>}
                      </div>
                    ))}
                  </div>
                ) : (
                  <Empty
                    icon={<ListTodo className="w-5 h-5" />}
                    title="等待任务规划"
                    desc="发送任意任务或点击左侧剧本后，AI 的分步规划清单与实时进度将在此展示。"
                  />
                )}

                {timelineEvents.filter((e) => !['plan', 'plan_update', 'phase'].includes(e.type)).length > 0 && (
                  <div className="space-y-1.5 pt-1">
                    <div className="text-[11.5px] font-semibold text-sub px-0.5">工具与推理时间线</div>
                    {timelineEvents
                      .filter((e) => !['plan', 'plan_update', 'phase'].includes(e.type))
                      .slice(-12)
                      .map((ev, i) => (
                        <div key={i} className="rounded-xl border border-line/70 bg-soft/35 p-2 text-[11px] space-y-1">
                          <div className="flex items-center gap-1.5">
                            {ev.type === 'tool_call' && <Badge tone="brand">调用 {ev.name}</Badge>}
                            {ev.type === 'tool_result' && <Badge tone="ok">完成 {ev.name}</Badge>}
                            {ev.type === 'thinking' && <Badge tone="gray">思考</Badge>}
                            {ev.type === 'status' && <Badge tone="blue">状态</Badge>}
                            {ev.type === 'error' && <Badge tone="risk">错误</Badge>}
                          </div>
                          <div className="text-ink/85 break-all leading-snug">{ev.input || ev.output || ev.text || ev.message}</div>
                        </div>
                      ))}
                  </div>
                )}
              </>
            )}

            {/* TAB 2: DELIVERABLE ARTIFACTS */}
            {rightTab === 'artifacts' && (
              artf?.article_id ? (
                <div className="space-y-3">
                  <PhonePreview title={artf.title || ''} body={artf.body || ''} hashtags={artf.hashtags || []} images={artf.image_urls || []} />
                  <div className="flex flex-wrap gap-2 justify-center">
                    <button className="btn-outline !h-8 text-[12px]" onClick={() => nav(`/editor?article=${artf.article_id}`)}>
                      <PenSquare className="w-3.5 h-3.5" />编辑文案
                    </button>
                    <button className="btn-outline !h-8 text-[12px]" onClick={() => nav(`/visual-studio?article=${artf.article_id}`)}>
                      <Wand2 className="w-3.5 h-3.5" />调整排版
                    </button>
                    {artf.image_urls?.length ? (
                      <a href={`/api/visuals/articles/${artf.article_id}/export-zip`} className="btn-outline !h-8 text-[12px]">
                        <Archive className="w-3.5 h-3.5" />导出 ZIP
                      </a>
                    ) : null}
                  </div>
                  {artf.image_urls?.length ? (
                    <div className="grid grid-cols-3 gap-2 pt-1">
                      {artf.image_urls.map((u: string, i: number) => (
                        <img key={i} src={u} className="rounded-lg border border-line w-full object-cover" style={{ aspectRatio: '3/4' }} alt="" />
                      ))}
                    </div>
                  ) : null}
                </div>
              ) : deliverable?.clean_body || lastAsstMsg?.content ? (
                <div className="space-y-3">
                  <div className="rounded-xl border border-line bg-soft/45 p-3 space-y-2">
                    <div className="flex items-start justify-between gap-2">
                      <div className="font-semibold text-[13px] text-ink leading-snug">
                        {deliverable?.title || '智能体输出产物'}
                      </div>
                      <Badge tone="ok">{deliverable?.word_count || (lastAsstMsg?.content || '').length} 字</Badge>
                    </div>
                    {deliverable?.hashtags?.length > 0 && (
                      <div className="flex flex-wrap gap-1">
                        {deliverable.hashtags.map((t: string) => (
                          <span key={t} className="text-[10.5px] px-2 py-0.5 rounded-full bg-brand-50 text-brand dark:bg-brand/20">#{t}</span>
                        ))}
                      </div>
                    )}
                    <div className="flex flex-wrap gap-1.5 pt-1">
                      <button
                        type="button"
                        onClick={() => copyText(deliverable?.clean_body || lastAsstMsg?.content || '')}
                        className="btn-outline !h-7 !px-2.5 text-[11px]"
                      >
                        <Copy className="w-3 h-3" />复制全文
                      </button>
                      {lastAsstMsg?.id && (
                        <>
                          <button
                            type="button"
                            onClick={() => importToXhs(lastAsstMsg.id)}
                            className="btn-soft !h-7 !px-2.5 text-[11px]"
                          >
                            <PenSquare className="w-3 h-3" />导入小红书
                          </button>
                          <button
                            type="button"
                            onClick={() => importToWechat(lastAsstMsg.id)}
                            className="btn-outline !h-7 !px-2.5 text-[11px] text-emerald-600 dark:text-emerald-400"
                          >
                            <FileText className="w-3 h-3" />导入公众号
                          </button>
                        </>
                      )}
                    </div>
                  </div>
                  <div className="rounded-xl border border-line bg-card p-3 max-h-[380px] overflow-y-auto">
                    <MarkdownRenderer content={deliverable?.clean_body || lastAsstMsg?.content || ''} />
                  </div>
                </div>
              ) : (
                <Empty
                  icon={<Layers className="w-5 h-5" />}
                  title="右侧交付产物区"
                  desc="无论是全流程一键成稿，还是任意对话生成的文章方案、代码块，都会自动提取并展示在这里。"
                />
              )
            )}

            {/* TAB 3: EXECUTION TRACE */}
            {rightTab === 'trace' && (
              <div className="space-y-2.5">
                <div className="flex items-center justify-between gap-1">
                  <div className="flex flex-wrap gap-1 text-[11px]">
                    {([['all', '全部'], ['plan', '规划'], ['tool', '工具'], ['thinking', '思考'], ['error', '错误']] as const).map(([k, lbl]) => (
                      <button
                        key={k}
                        type="button"
                        onClick={() => setTraceFilter(k)}
                        className={cn(
                          'px-2 py-0.5 rounded-lg font-medium transition-colors',
                          traceFilter === k ? 'bg-brand-50 text-brand dark:bg-brand/20' : 'text-sub hover:bg-soft'
                        )}
                      >
                        {lbl}
                      </button>
                    ))}
                  </div>
                  <button
                    type="button"
                    onClick={() => copyText(JSON.stringify(filteredTrace, null, 2), '已复制追踪 JSON')}
                    className="btn-ghost !h-7 !px-2 text-[11px]"
                  >
                    <Copy className="w-3 h-3" />JSON
                  </button>
                </div>
                {filteredTrace.length === 0 ? (
                  <Empty title="暂无追踪事件" desc="当前筛选条件下没有执行事件。" />
                ) : (
                  <div className="space-y-1.5">
                    {filteredTrace.map((ev, idx) => (
                      <div key={idx} className="rounded-xl border border-line/70 bg-soft/45 p-2 text-[11px] space-y-1">
                        <div className="flex items-center justify-between">
                          <Badge tone={ev.type === 'error' ? 'risk' : ev.type === 'tool_result' ? 'ok' : 'brand'}>{ev.type}</Badge>
                          {ev.name && <span className="font-mono text-[10.5px] text-sub">{ev.name}</span>}
                        </div>
                        <div className="text-ink/85 break-all whitespace-pre-wrap">
                          {ev.input || ev.output || ev.text || ev.message || ev.label || ev.detail || JSON.stringify(ev)}
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            )}
          </div>
        </Card>
      )}

      <ConfirmModal
        open={!!delId}
        onClose={() => setDelId(null)}
        title="删除任务会话"
        danger
        confirmText="确认删除"
        onConfirm={async () => {
          await api.del(`/api/agent/sessions/${delId}?confirm=true`)
          if (sid === delId) setSid(null)
          setDelId(null)
          refetchList()
        }}
      >
        确定删除此 Agent 会话及其历史消息吗？
      </ConfirmModal>
    </div>
  )
}
