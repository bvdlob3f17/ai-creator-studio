import { useEffect, useRef, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useNavigate } from 'react-router-dom'
import { Bot, Plus, Send, Square, FolderOpen, Terminal, ChevronDown, ChevronRight, Sparkles, Trash2, PenSquare, Wand2, Archive, CheckCircle2, AlertTriangle, Shield } from 'lucide-react'
import { api } from '../../services/api'
import { useUI } from '../../stores/ui'
import { Badge, Card, ConfirmModal, Empty, Loading, Spinner, Tabs, cn } from '../../components/ui'
import PhonePreview from '../../components/PhonePreview'

const PLAYBOOKS = [
  { key: 'daily_pipeline', title: '今日热点全流程一键成稿', desc: '采集情报 → 6维选题 → 写文案 → 生成6张1080×1440图', prompt: '请执行今日热点全流程：自动筛选今日最优选题，生成小红书专业文案，并排版渲染 6 张 1080×1440 图文。' },
  { key: '', title: '最新 GitHub 开源项目种草', desc: '让 CLI Agent 结合最新开源情报写一篇实测推荐', prompt: '结合今天情报库里的 GitHub 开源项目，挑一个最适合开发者和 AI 爱好者的项目，写一篇小红书种草文案（含标题、正文、话题）。' },
  { key: '', title: 'AI 技术深度解读', desc: '用通俗类比讲透一个硬核大模型或 Agent 技术点', prompt: '从今天的情报中选择一条大模型或 AI Agent 动态，用专业但不晦涩的语言写一篇小红书技术解读。' },
  { key: '', title: '爆款选题头脑风暴', desc: '给出 3 个差异化切入角度与封面主标题', prompt: '基于最近 AI 行业动态，帮我策划 3 个不同受众（开发者 / 产品经理 / 效率提升）的小红书选题与封面标题。' },
]

function StepEvents({ events, streaming }: { events: any[]; streaming?: boolean }) {
  const [open, setOpen] = useState(true)
  if (!events?.length) return null
  return (
    <div className="rounded-xl border border-line/80 bg-soft/40 text-[12px] overflow-hidden">
      <button onClick={() => setOpen(!open)} className="w-full px-3 py-2 flex items-center justify-between font-medium text-sub hover:text-ink">
        <span className="flex items-center gap-1.5">
          {streaming ? <Spinner className="w-3.5 h-3.5 text-brand" /> : <Terminal className="w-3.5 h-3.5 text-brand" />}
          Agent 执行步骤（{events.length}）
        </span>
        {open ? <ChevronDown className="w-3.5 h-3.5" /> : <ChevronRight className="w-3.5 h-3.5" />}
      </button>
      {open && (
        <div className="px-3 pb-2.5 space-y-1.5 border-t border-line/50 pt-2 max-h-56 overflow-auto">
          {events.map((ev, i) => (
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

  const { data: eng } = useQuery({ queryKey: ['agent-engines'], queryFn: () => api.get('/api/agent/engines') })
  const { data: sessions = [], refetch: refetchList } = useQuery({ queryKey: ['agent-sessions'], queryFn: () => api.get('/api/agent/sessions') })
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
  const [liveEvents, setLiveEvents] = useState<any[]>([])
  const [liveText, setLiveText] = useState('')
  const [rightTab, setRightTab] = useState('preview')
  const [delId, setDelId] = useState<number | null>(null)
  const endRef = useRef<HTMLDivElement>(null)

  useEffect(() => { endRef.current?.scrollIntoView({ behavior: 'smooth' }) }, [detail?.messages?.length, liveText, liveEvents.length])

  const createSession = async (title = '新建 Agent 任务') => {
    const s = await api.post('/api/agent/sessions', { title })
    setSid(s.id); refetchList()
    return s.id as number
  }

  const sendMessage = async (text: string, playbook = '') => {
    const q = text.trim()
    if (!q || streaming) return
    let targetSid = activeSid
    if (!targetSid) targetSid = await createSession(q.slice(0, 24))
    setPrompt('')
    setStreaming(true)
    setLiveEvents([])
    setLiveText('')
    try {
      const res = await fetch(`/api/agent/sessions/${targetSid}/chat`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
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
            if (ev.type === 'text') setLiveText((p) => p + (ev.delta || ''))
            else if (!['done', 'session', 'artifacts'].includes(ev.type)) setLiveEvents((p) => [...p, ev])
          } catch { /* ignore partial */ }
        }
      }
      await refetchDetail()
      refetchList()
      qc.invalidateQueries({ queryKey: ['articles'] })
      qc.invalidateQueries({ queryKey: ['dashboard'] })
    } catch (e: any) {
      toast(`Agent 执行失败：${e.message}`, 'err')
    } finally {
      setStreaming(false)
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
      if (dir) { await api.patch(`/api/agent/sessions/${activeSid}`, { workspace_dir: dir }); refetchDetail() }
    } else {
      const dir = window.prompt('输入工作区目录路径', detail?.workspace_dir || '')
      if (dir) { await api.patch(`/api/agent/sessions/${activeSid}`, { workspace_dir: dir }); refetchDetail() }
    }
  }

  const msgs: any[] = detail?.messages || []
  const latestArtMsg = [...msgs].reverse().find((m) => m.artifacts?.article_id || m.artifacts?.image_urls?.length)
  const artf = latestArtMsg?.artifacts || {}
  const lastEvents = [...msgs].reverse().find((m) => m.events?.length)?.events || []

  return (
    <div className="grid grid-cols-1 xl:grid-cols-12 gap-4 h-[calc(100vh-128px)] min-h-[600px]">
      {/* Left: Sessions & Playbooks (WorkBuddy style) */}
      <Card className="xl:col-span-3 p-3 flex flex-col overflow-hidden">
        <button className="btn-primary w-full mb-3" onClick={() => createSession()}><Plus className="w-4 h-4" />新建 Agent 任务</button>
        <div className="text-[11px] font-semibold text-sub px-1 mb-1.5">快捷创作剧本（Playbooks）</div>
        <div className="space-y-1.5 mb-4">
          {PLAYBOOKS.map((p) => (
            <button key={p.title} disabled={streaming} onClick={() => sendMessage(p.prompt, p.key)}
              className="w-full text-left p-2.5 rounded-xl border border-line/70 hover:border-brand/50 hover:bg-soft/50 transition">
              <div className="font-medium text-[12px] flex items-center gap-1.5"><Sparkles className="w-3.5 h-3.5 text-brand shrink-0" />{p.title}</div>
              <div className="text-[11px] text-sub mt-0.5 line-clamp-1">{p.desc}</div>
            </button>
          ))}
        </div>
        <div className="text-[11px] font-semibold text-sub px-1 mb-1.5">历史任务会话（{sessions.length}）</div>
        <div className="flex-1 overflow-auto space-y-1">
          {sessions.map((s: any) => (
            <div key={s.id} onClick={() => setSid(s.id)}
              className={cn('p-2.5 rounded-xl cursor-pointer flex items-center justify-between gap-2 text-[12px] transition', activeSid === s.id ? 'bg-brand-50 text-brand dark:bg-brand/20' : 'hover:bg-soft')}>
              <div className="min-w-0">
                <div className="font-medium truncate">{s.title}</div>
                <div className="text-[10px] text-sub">{s.engine}</div>
              </div>
              <button onClick={(e) => { e.stopPropagation(); setDelId(s.id) }} className="text-sub hover:text-risk p-1"><Trash2 className="w-3.5 h-3.5" /></button>
            </div>
          ))}
        </div>
      </Card>

      {/* Center: CLI Agent Stream */}
      <Card className="xl:col-span-5 flex flex-col overflow-hidden">
        {/* Top bar */}
        <div className="px-4 py-2.5 border-b border-line flex flex-wrap items-center gap-2 text-[12px]">
          <Bot className="w-4 h-4 text-brand" />
          <select className="input !h-8 !w-44 text-[12px]" value={detail?.engine || eng?.default_engine || 'claude_cli'}
            onChange={async (e) => { if (activeSid) { await api.patch(`/api/agent/sessions/${activeSid}`, { engine: e.target.value }); refetchDetail(); refetchList() } }}>
            {(eng?.cli_engines || []).map((c: any) => (
              <option key={c.provider} value={c.provider} disabled={!c.available}>{c.name} {c.available ? '✓' : '(未安装)'}</option>
            ))}
            <option value="http_llm">HTTP 大模型 ({eng?.http_llm?.name || 'API'})</option>
          </select>
          <button onClick={pickDir} className="btn-outline !h-8 !px-2.5 text-[11px] max-w-[180px]" title={detail?.workspace_dir}>
            <FolderOpen className="w-3.5 h-3.5 shrink-0" /><span className="truncate">{detail?.workspace_dir?.split(/[/\\]/).pop() || '工作区'}</span>
          </button>
          <select className="input !h-8 !w-28 text-[11px] ml-auto" value={detail?.permission_mode || 'safe_readonly'}
            onChange={async (e) => { if (activeSid) { await api.patch(`/api/agent/sessions/${activeSid}`, { permission_mode: e.target.value }); refetchDetail() } }}>
            <option value="safe_readonly">只读安全</option>
            <option value="workspace_write">工作区可写</option>
          </select>
        </div>

        {/* Message stream */}
        <div className="flex-1 overflow-auto p-4 space-y-4">
          {!activeSid && !streaming ? (
            <Empty icon={<Bot className="w-6 h-6" />} title="WorkBuddy 风格 · AI 创作智能体"
              desc="选择左侧任意创作剧本，或在下方直接输入指令。支持本地 Claude Code CLI / Codex CLI 实时推演与全流程自动出图。"
              action={<button className="btn-primary" onClick={() => sendMessage(PLAYBOOKS[0].prompt, 'daily_pipeline')}>一键运行今日热点全流程</button>} />
          ) : isLoading ? <Loading /> : (
            <>
              {msgs.map((m: any) => (
                <div key={m.id} className={cn('space-y-2', m.role === 'user' ? 'flex justify-end' : '')}>
                  {m.role === 'user' ? (
                    <div className="max-w-[85%] rounded-2xl rounded-tr-sm bg-brand text-white px-4 py-2.5 text-[13px] whitespace-pre-wrap">{m.content}</div>
                  ) : (
                    <div className="space-y-2">
                      <StepEvents events={m.events} />
                      <div className="rounded-2xl border border-line bg-card p-3.5 text-[13px] leading-relaxed whitespace-pre-wrap">{m.content || (m.status === 'error' ? '执行出错，请展开上方步骤查看详情。' : '…')}</div>
                      <div className="flex items-center gap-2 text-[11px] text-sub">
                        <Badge>{m.engine}</Badge>
                        {m.duration_ms > 0 && <span>{(m.duration_ms / 1000).toFixed(1)}s</span>}
                        {m.content && !m.artifacts?.article_id && (
                          <button className="text-brand hover:underline ml-auto flex items-center gap-1"
                            onClick={async () => { const r = await api.post(`/api/agent/sessions/${activeSid}/import-to-article`, { message_id: m.id }); toast('已导入为作品草稿', 'ok'); nav(`/editor?article=${r.article_id}`) }}>
                            <PenSquare className="w-3 h-3" />转为作品草稿
                          </button>
                        )}
                      </div>
                    </div>
                  )}
                </div>
              ))}
              {streaming && (
                <div className="space-y-2">
                  <StepEvents events={liveEvents} streaming />
                  {liveText && <div className="rounded-2xl border border-brand/30 bg-card p-3.5 text-[13px] leading-relaxed whitespace-pre-wrap">{liveText}</div>}
                </div>
              )}
              <div ref={endRef} />
            </>
          )}
        </div>

        {/* Composer */}
        <div className="p-3 border-t border-line space-y-2">
          <div className="flex items-center justify-between text-[11px] text-sub">
            <label className="flex items-center gap-1.5 cursor-pointer"><input type="checkbox" checked={includeIntel} onChange={(e) => setIncludeIntel(e.target.checked)} />自动注入今日高价值 AI 情报上下文</label>
            <span className="flex items-center gap-1"><Shield className="w-3 h-3" />{detail?.permission_mode === 'workspace_write' ? '工作区可写' : '只读安全模式'}</span>
          </div>
          <div className="flex gap-2">
            <textarea className="textarea !min-h-[44px] h-16 flex-1" placeholder="输入创作任务或技术问题，Enter 发送（Shift+Enter 换行）…"
              value={prompt} onChange={(e) => setPrompt(e.target.value)}
              onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); sendMessage(prompt) } }} />
            {streaming ? (
              <button className="btn-danger h-16 px-4" onClick={stopRun}><Square className="w-4 h-4" />停止</button>
            ) : (
              <button className="btn-primary h-16 px-4" disabled={!prompt.trim()} onClick={() => sendMessage(prompt)}><Send className="w-4 h-4" />发送</button>
            )}
          </div>
        </div>
      </Card>

      {/* Right: Deliverables & Preview */}
      <Card className="xl:col-span-4 p-4 flex flex-col overflow-hidden">
        <div className="flex items-center justify-between mb-3">
          <Tabs tabs={[{ key: 'preview', label: '图文预览' }, { key: 'files', label: '产物图片' }, { key: 'trace', label: '执行追踪' }]} value={rightTab} onChange={setRightTab} />
          {artf.article_id && <button className="btn-soft !h-8 text-[12px]" onClick={() => nav(`/publishing?article=${artf.article_id}`)}>去发布 →</button>}
        </div>

        <div className="flex-1 overflow-auto">
          {rightTab === 'preview' && (artf.article_id ? (
            <div className="space-y-3">
              <PhonePreview title={artf.title || ''} body={artf.body || ''} hashtags={artf.hashtags || []} images={artf.image_urls || []} />
              <div className="flex gap-2 justify-center">
                <button className="btn-outline !h-8 text-[12px]" onClick={() => nav(`/editor?article=${artf.article_id}`)}><PenSquare className="w-3.5 h-3.5" />编辑文案</button>
                <button className="btn-outline !h-8 text-[12px]" onClick={() => nav(`/visual-studio?article=${artf.article_id}`)}><Wand2 className="w-3.5 h-3.5" />调整排版</button>
              </div>
            </div>
          ) : <Empty title="右侧交付预览区" desc="运行「今日热点全流程一键成稿」后，生成的作品、6 张 1080×1440 图片与小红书手机预览将实时展示在这里。" />)}

          {rightTab === 'files' && (artf.image_urls?.length ? (
            <div className="space-y-3">
              <div className="flex justify-between items-center">
                <span className="text-[12px] text-sub">共 {artf.image_urls.length} 张 1080×1440 PNG</span>
                <a href={`/api/visuals/articles/${artf.article_id}/export-zip`} className="btn-outline !h-8 text-[12px]"><Archive className="w-3.5 h-3.5" />导出 ZIP</a>
              </div>
              <div className="grid grid-cols-2 gap-2.5">
                {artf.image_urls.map((u: string, i: number) => (
                  <img key={i} src={u} className="rounded-xl border border-line w-full object-cover" style={{ aspectRatio: '3/4' }} alt="" />
                ))}
              </div>
            </div>
          ) : <Empty title="暂无图片产物" desc="完成一次视觉出图任务后显示。" />)}

          {rightTab === 'trace' && (
            <pre className="text-[11px] bg-soft/60 rounded-xl p-3 overflow-auto whitespace-pre-wrap">{JSON.stringify(liveEvents.length ? liveEvents : lastEvents, null, 2)}</pre>
          )}
        </div>
      </Card>

      <ConfirmModal open={!!delId} onClose={() => setDelId(null)} title="删除任务会话" danger confirmText="确认删除"
        onConfirm={async () => { await api.del(`/api/agent/sessions/${delId}?confirm=true`); if (sid === delId) setSid(null); setDelId(null); refetchList() }}>
        确定删除此 Agent 会话及其历史消息吗？
      </ConfirmModal>
    </div>
  )
}
