import { useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useNavigate } from 'react-router-dom'
import { Sparkles, Plus, Star, PenSquare, Trash2, Send, Calendar, Flame } from 'lucide-react'
import { api, STYLES } from '../../services/api'
import { useUI } from '../../stores/ui'
import { Badge, Bar, Card, ConfirmModal, Empty, Loading, Modal, ModeBadge, PageHeader, ScoreRing, Spinner, Tabs } from '../../components/ui'

const DIMS = [
  ['truth', '真实性', '25%'], ['timeliness', '时间敏感性', '20%'], ['tech', 'AI 技术价值', '20%'],
  ['user_value', '目标用户价值', '15%'], ['viral', '内容传播潜力', '15%'], ['visual', '图片表达能力', '5%'],
]

export default function TopicsPage() {
  const nav = useNavigate()
  const qc = useQueryClient()
  const { toast, track } = useUI()
  const [tab, setTab] = useState('all')
  const [selId, setSelId] = useState<number | null>(null)
  const [prompt, setPrompt] = useState('')
  const [assistRes, setAssistRes] = useState<any>(null)
  const [assisting, setAssisting] = useState(false)
  const [newOpen, setNewOpen] = useState(false)
  const [mTitle, setMTitle] = useState('')
  const [mAngle, setMAngle] = useState('tech_deep_dive')
  const [mNote, setMNote] = useState('')
  const [delId, setDelId] = useState<number | null>(null)
  const [busyGen, setBusyGen] = useState(false)

  const { data: list = [], isLoading, refetch } = useQuery({ queryKey: ['topics'], queryFn: () => api.get('/api/topics') })
  const filtered = list.filter((t: any) => tab === 'all' ? true : tab === 'fav' ? t.favorite : t.status === tab)
  const sel = list.find((t: any) => t.id === selId) || filtered[0]

  const recommend = async () => {
    try {
      const r = await api.post('/api/topics/recommend')
      toast('正在评分并筛选最优选题…')
      track('AI 智能选题', r.run_id, () => { refetch(); qc.invalidateQueries({ queryKey: ['dashboard'] }) })
    } catch (e: any) { toast(e.message, 'err') }
  }
  const askAssistant = async () => {
    if (!prompt.trim()) return
    setAssisting(true)
    try { setAssistRes(await api.post('/api/topics/assistant', { prompt })) }
    catch (e: any) { toast(e.message, 'err') } finally { setAssisting(false) }
  }
  const createManual = async () => {
    try {
      const t = await api.post('/api/topics', { title: mTitle, angle: mAngle, note: mNote })
      setNewOpen(false); setMTitle(''); setMNote(''); setSelId(t.id); refetch()
    } catch (e: any) { toast(e.message, 'err') }
  }
  const goCreate = async (t: any) => {
    setBusyGen(true)
    try {
      const r = await api.post('/api/articles/generate', { topic_id: t.id, intelligence_id: t.intelligence_id, style: t.angle })
      nav(`/editor?article=${r.article_id}`)
    } catch (e: any) { toast(e.message, 'err') } finally { setBusyGen(false) }
  }
  const patch = async (id: number, body: any) => { await api.patch(`/api/topics/${id}`, body); refetch() }

  return (
    <div className="space-y-5">
      <PageHeader title="热点选题中心" desc="6 维加权评分 · 每项得分均可溯源解释"
        actions={<>
          <button className="btn-outline" onClick={() => setNewOpen(true)}><Plus className="w-4 h-4" />手动新建选题</button>
          <button className="btn-primary" onClick={recommend}><Sparkles className="w-4 h-4" />AI 智能推荐选题</button>
        </>} />

      {/* AI Topic Assistant */}
      <Card className="p-4">
        <div className="flex items-center gap-2">
          <Sparkles className="w-4 h-4 text-brand shrink-0" />
          <input className="input flex-1" placeholder="AI 选题助手：例如「今天帮我找一个值得发的小红书 AI 技术热点」或「找一个 GitHub 开源 Agent 项目」"
            value={prompt} onChange={(e) => setPrompt(e.target.value)} onKeyDown={(e) => e.key === 'Enter' && askAssistant()} />
          <button className="btn-soft" disabled={assisting} onClick={askAssistant}>{assisting ? <Spinner /> : <Send className="w-4 h-4" />}询问助手</button>
        </div>
        {assistRes && (
          <div className="mt-3 pt-3 border-t border-line/60 space-y-2">
            <div className="text-[13px] font-medium">{assistRes.message}</div>
            <div className="grid grid-cols-1 md:grid-cols-3 gap-2.5">
              {(assistRes.items || []).map((it: any) => (
                <div key={it.intelligence_id} className="rounded-xl bg-soft/60 p-3 text-[12px] flex flex-col justify-between gap-2">
                  <div>
                    <div className="flex justify-between font-semibold"><span>{it.title}</span><Badge tone="brand">{it.score}</Badge></div>
                    <div className="text-sub mt-1">{it.recommend_reason}</div>
                  </div>
                  <button className="btn-soft !h-7 text-[12px]" onClick={async () => { const t = await api.post(`/api/intelligence/${it.intelligence_id}/to-topic`); setSelId(t.id); refetch() }}>加入选题库</button>
                </div>
              ))}
            </div>
          </div>
        )}
      </Card>

      <Tabs tabs={[
        { key: 'all', label: '全部', count: list.length },
        { key: 'recommended', label: '今日最优' },
        { key: 'backup', label: '备选' },
        { key: 'fav', label: '收藏' },
        { key: 'created', label: '已创作' },
        { key: 'published', label: '已发布' },
      ]} value={tab} onChange={setTab} />

      {isLoading ? <Loading /> : !filtered.length ? (
        <Card className="p-8"><Empty title="暂无选题" desc="可点击右上「AI 智能推荐选题」从今日情报中自动筛选。" /></Card>
      ) : (
        <div className="grid grid-cols-1 xl:grid-cols-12 gap-5">
          <div className="xl:col-span-5 space-y-2.5">
            {filtered.map((t: any) => (
              <Card key={t.id} onClick={() => setSelId(t.id)} className={`p-4 cursor-pointer transition ${sel?.id === t.id ? 'border-brand ring-2 ring-brand/15' : 'hover:border-brand/40'}`}>
                <div className="flex items-start justify-between gap-3">
                  <div className="flex-1 min-w-0">
                    <div className="flex items-center gap-1.5 flex-wrap mb-1">
                      {t.status === 'recommended' && <Badge tone="coral"><Flame className="w-3 h-3" />今日最优</Badge>}
                      {t.status === 'backup' && <Badge tone="brand">备选</Badge>}
                      {t.status === 'created' && <Badge tone="ok">已创作</Badge>}
                      {t.status === 'published' && <Badge tone="ok">已发布</Badge>}
                      <ModeBadge mode={t.score_mode} kind="score" />
                      {t.source && <span className="text-[11px] text-sub">{t.source.name}</span>}
                    </div>
                    <div className="font-semibold text-[14px] leading-snug">{t.title}</div>
                  </div>
                  <div className="text-right shrink-0">
                    <div className="text-[20px] font-bold text-brand">{t.score}</div>
                    <button onClick={(e) => { e.stopPropagation(); patch(t.id, { favorite: !t.favorite }) }} className="text-sub hover:text-warn">
                      <Star className={`w-4 h-4 ${t.favorite ? 'fill-warn text-warn' : ''}`} />
                    </button>
                  </div>
                </div>
              </Card>
            ))}
          </div>

          {sel && (
            <Card className="xl:col-span-7 p-6 space-y-5 h-fit sticky top-20">
              <div className="flex items-start justify-between gap-4">
                <div>
                  <div className="flex items-center gap-2 mb-1">
                    <Badge tone="brand">{STYLES[sel.angle] || sel.angle}</Badge>
                    <ModeBadge mode={sel.score_mode} kind="score" />
                    {sel.source && <a href={sel.source.url} target="_blank" rel="noreferrer" className="text-[12px] text-brand hover:underline">{sel.source.name} ↗</a>}
                  </div>
                  <h2 className="text-[19px] font-bold">{sel.title}</h2>
                </div>
                <ScoreRing value={sel.score} size={64} />
              </div>

              {sel.recommend_reason && <div className="rounded-xl bg-soft/60 p-3.5 text-[13px] leading-relaxed"><b>推荐理由：</b>{sel.recommend_reason}</div>}

              <div>
                <div className="font-semibold text-[13px] mb-2.5">6 维加权评分拆解</div>
                <div className="space-y-2.5">
                  {DIMS.map(([k, name, w]) => {
                    const d = sel.score_detail?.[k]
                    return (
                      <div key={k} className="text-[12px]">
                        <div className="flex justify-between mb-1"><span><b>{name}</b> <span className="text-sub">（权重 {w}）</span></span><span className="font-semibold">{d?.score ?? '—'}</span></div>
                        <Bar value={d?.score || 0} />
                        {d?.why && <div className="text-sub mt-0.5">{d.why}</div>}
                      </div>
                    )
                  })}
                </div>
              </div>

              <div className="grid grid-cols-2 gap-3 text-[12px]">
                <div className="rounded-xl border border-line p-3"><div className="text-sub mb-1">目标受众</div>{sel.target_audience || '—'}</div>
                <div className="rounded-xl border border-line p-3"><div className="text-sub mb-1">传播价值</div>{sel.viral_value || '—'}</div>
              </div>

              <div className="flex items-center gap-2 flex-wrap pt-2 border-t border-line">
                <button className="btn-primary" disabled={busyGen} onClick={() => goCreate(sel)}>{busyGen ? <Spinner /> : <PenSquare className="w-4 h-4" />}进入 AI 创作中心</button>
                <div className="flex items-center gap-1.5 text-[12px]"><Calendar className="w-4 h-4 text-sub" />
                  <input type="date" className="input !w-36 !h-9" value={sel.scheduled_date || ''} onChange={(e) => patch(sel.id, { scheduled_date: e.target.value })} />
                </div>
                <select className="input !w-28" value={sel.priority} onChange={(e) => patch(sel.id, { priority: Number(e.target.value) })}>
                  <option value={0}>普通优先级</option><option value={1}>高优先级</option><option value={2}>置顶</option>
                </select>
                <button className="btn-danger ml-auto" onClick={() => setDelId(sel.id)}><Trash2 className="w-4 h-4" /></button>
              </div>
            </Card>
          )}
        </div>
      )}

      <Modal open={newOpen} onClose={() => setNewOpen(false)} title="手动新建选题"
        footer={<><button className="btn-outline" onClick={() => setNewOpen(false)}>取消</button><button className="btn-primary" onClick={createManual}>创建</button></>}>
        <div className="space-y-3">
          <div><label className="label">选题标题</label><input className="input" value={mTitle} onChange={(e) => setMTitle(e.target.value)} placeholder="例如：Claude MCP 实战：3 个高频开发工作流" /></div>
          <div><label className="label">推荐内容风格</label>
            <select className="input" value={mAngle} onChange={(e) => setMAngle(e.target.value)}>
              {Object.entries(STYLES).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </select></div>
          <div><label className="label">备注 / 切入角度</label><textarea className="textarea h-20" value={mNote} onChange={(e) => setMNote(e.target.value)} /></div>
        </div>
      </Modal>
      <ConfirmModal open={!!delId} onClose={() => setDelId(null)} title="删除选题" danger confirmText="确认删除"
        onConfirm={async () => { await api.del(`/api/topics/${delId}?confirm=true`); setDelId(null); setSelId(null); refetch() }}>确定要删除这条选题吗？此操作不可撤销。</ConfirmModal>
    </div>
  )
}
