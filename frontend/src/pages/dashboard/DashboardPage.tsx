import { useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useNavigate, Link } from 'react-router-dom'
import { Sparkles, Flame, RefreshCw, Plus, ArrowRight, ExternalLink, Bookmark, CheckCircle2, AlertTriangle, Globe2, PenSquare, Image as ImgIcon, Send, Eye, FileText, Radar } from 'lucide-react'
import { api, ARTICLE_STATUS, CATEGORY_COLORS, fmtTime, relTime } from '../../services/api'
import { useUI } from '../../stores/ui'
import { Badge, Card, CardHead, Drawer, Empty, Loading, ScoreRing, Spinner, cn } from '../../components/ui'
import BrandLogo from '../../components/BrandLogo'

export function IntelDrawer({ id, initialItem, onClose }: { id: number | null; initialItem?: any; onClose: () => void }) {
  const nav = useNavigate()
  const { toast } = useUI()
  const qc = useQueryClient()
  const [busy, setBusy] = useState('')
  const { data, isLoading, refetch } = useQuery({
    queryKey: ['intel-detail', id],
    queryFn: () => api.get(`/api/intelligence/${id}`),
    enabled: !!id,
    placeholderData: initialItem || undefined,
    staleTime: 30_000,
    refetchInterval: (q) => (q.state.data?.analyzing ? 1500 : false),
  })
  const addTopic = async () => {
    setBusy('topic')
    try {
      const t = await api.post(`/api/intelligence/${id}/to-topic`)
      toast('已加入选题库', 'ok'); qc.invalidateQueries({ queryKey: ['topics'] }); qc.invalidateQueries({ queryKey: ['dashboard'] })
      return t
    } finally { setBusy('') }
  }
  const createNow = async () => {
    setBusy('create')
    try {
      const t = data?.topic || (await api.post(`/api/intelligence/${id}/to-topic`))
      const r = await api.post('/api/articles/generate', { topic_id: t.id, intelligence_id: id })
      onClose(); nav(`/editor?article=${r.article_id}`)
    } catch (e: any) { toast(e.message, 'err') } finally { setBusy('') }
  }
  const refreshAnalyze = async () => {
    if (!id) return
    setBusy('analyze')
    try {
      await api.post(`/api/intelligence/${id}/analyze`)
      await refetch()
      toast('已触发后台 AI 深度解读，完成后将自动刷新', 'ok')
    } catch (e: any) { toast(e.message, 'err') } finally { setBusy('') }
  }
  const a = data?.analysis || {}
  const showSkeleton = isLoading && !data
  return (
    <Drawer open={!!id} onClose={onClose} title={data?.title || '情报详情'} width={680}>
      {showSkeleton ? <Loading text="加载情报详情…" /> : data && (
        <div className="space-y-5 text-[13px]">
          {data.analyzing && (
            <div className="rounded-xl border border-brand/30 bg-brand-50/70 dark:bg-brand/15 px-3.5 py-2.5 text-[12px] text-brand flex items-center gap-2">
              <Spinner className="w-3.5 h-3.5 shrink-0" />
              <span>正在后台生成 AI 深度解读，当前先展示快速整理内容，完成后自动刷新…</span>
            </div>
          )}
          <div className="flex flex-wrap items-center gap-2">
            <Badge className={CATEGORY_COLORS[data.category]}>{data.category}</Badge>
            <Badge tone={data.is_official ? 'brand' : 'gray'}>{data.source_name}</Badge>
            <Badge tone="ok">可信度 {Math.round(data.credibility * 100)}%</Badge>
            <Badge tone="coral">传播力 {Math.round(data.virality * 100)}%</Badge>
            <a href={data.url} target="_blank" rel="noreferrer" className="ml-auto text-brand inline-flex items-center gap-1 hover:underline">查看原文<ExternalLink className="w-3.5 h-3.5" /></a>
          </div>
          <div className="grid grid-cols-2 gap-3 bg-soft/60 rounded-xl p-3 text-[12px]">
            <div><span className="text-sub">发布时间：</span>{fmtTime(data.published_at, true)}</div>
            <div><span className="text-sub">事件时间：</span>{data.event_time ? fmtTime(data.event_time, true) : '未单独标注'} <span className="text-sub">({data.event_time_note})</span></div>
          </div>
          {[
            ['1. 事件背景', a.background || data.summary],
            ['2. 核心事实', Array.isArray(a.core_facts) && a.core_facts.length ? <ul className="list-disc pl-5 space-y-1">{a.core_facts.map((f: string, i: number) => <li key={i}>{f}</li>)}</ul> : data.summary],
            ['3. 关键数据', (a.key_data?.length || data.key_data?.length) ? <div className="flex flex-wrap gap-1.5">{(a.key_data || data.key_data).map((k: string, i: number) => <Badge key={i} tone="brand">{k}</Badge>)}</div> : '原文未提供量化数据'],
            ['4. 官方信源', a.official_sources?.length ? a.official_sources.map((s: any, i: number) => <a key={i} href={s.url} target="_blank" rel="noreferrer" className="text-brand underline block">{s.name}</a>) : (data.is_official ? data.source_name : '非官方首发信源')],
            ['5. 其他可信来源', a.other_sources?.length ? a.other_sources.map((s: any, i: number) => <a key={i} href={s.url} target="_blank" rel="noreferrer" className="text-brand underline block">{s.name}</a>) : '暂无其他合并来源'],
            ['6. 技术解读', a.tech_interpretation],
            ['7. 行业影响', a.industry_impact],
            ['8. 对 AI 开发者的价值', a.dev_value],
            ['9. 小红书创作角度', a.xhs_angle],
          ].map(([label, content], idx) => (
            <div key={idx} className="border-b border-line/60 pb-3">
              <div className="font-semibold text-[13px] mb-1.5">{label}</div>
              <div className="text-ink/85 leading-relaxed">{content || (data.analyzing ? 'AI 深度解读生成中…' : '—')}</div>
            </div>
          ))}
          <div className="flex items-center gap-2 pt-2 sticky bottom-0 bg-card py-3 border-t border-line">
            <button className="btn-outline" disabled={!!busy || data.analyzing} onClick={refreshAnalyze}>
              {busy === 'analyze' || data.analyzing ? <Spinner className="w-4 h-4" /> : <RefreshCw className="w-4 h-4" />}
              {data.analyzing ? 'AI 解读中…' : '重新 AI 解读'}
            </button>
            <button className="btn-soft" disabled={!!busy} onClick={addTopic}>
              {busy === 'topic' ? <Spinner className="w-4 h-4" /> : <Bookmark className="w-4 h-4" />}加入选题库
            </button>
            <button className="btn-primary ml-auto" disabled={!!busy} onClick={createNow}>
              {busy === 'create' ? <Spinner className="w-4 h-4" /> : <PenSquare className="w-4 h-4" />}直接用它创作
            </button>
          </div>
        </div>
      )}
    </Drawer>
  )
}

export default function DashboardPage() {
  const nav = useNavigate()
  const qc = useQueryClient()
  const { toast, track } = useUI()
  const [openIntel, setOpenIntel] = useState<number | null>(null)
  const [busy, setBusy] = useState('')

  const { data: ov, isLoading } = useQuery({ queryKey: ['dashboard'], queryFn: () => api.get('/api/dashboard/overview'), refetchInterval: 10000 })
  const refresh = () => qc.invalidateQueries({ queryKey: ['dashboard'] })

  const collect = async () => {
    try {
      const r = await api.post('/api/intelligence/collect')
      toast('已启动今日情报采集…')
      track('情报采集', r.run_id, () => { refresh(); qc.invalidateQueries({ queryKey: ['intel'] }) })
    } catch (e: any) { toast(e.message, 'err') }
  }
  const recommend = async () => {
    try {
      const r = await api.post('/api/topics/recommend')
      toast('正在分析今日热点并生成选题…')
      track('AI 智能选题', r.run_id, () => { refresh(); qc.invalidateQueries({ queryKey: ['topics'] }) })
    } catch (e: any) { toast(e.message, 'err') }
  }
  const newWork = async () => { const a = await api.post('/api/articles', { title: '' }); nav(`/editor?article=${a.id}`) }

  const useBest = async (t: any) => {
    setBusy('gen')
    try {
      const r = await api.post('/api/articles/generate', { topic_id: t.id, intelligence_id: t.intelligence_id })
      nav(`/editor?article=${r.article_id}`)
    } catch (e: any) { toast(e.message, 'err') } finally { setBusy('') }
  }
  const swapBest = async () => {
    try { await api.post('/api/topics/swap-best'); refresh() } catch (e: any) { toast(e.message, 'err') }
  }
  const favBest = async (t: any) => {
    await api.patch(`/api/topics/${t.id}`, { favorite: true })
    toast('已收藏到选题库', 'ok'); refresh()
  }

  if (isLoading || !ov) return <Loading />
  const k = ov.kpis
  const best = ov.best_topic
  const kpis = [
    { label: '今日采集情报', value: k.intel_today, unit: '条', tone: 'from-[#EEF0FF] to-[#E2E5FF] dark:from-[#232650] dark:to-[#1B1D3D]', icon: Radar, color: 'text-brand', to: '/intelligence' },
    { label: '待处理热点', value: k.pending_hot, unit: '条', tone: 'from-[#FFF1F3] to-[#FFE4E8] dark:from-[#3D1D28] dark:to-[#2D1620]', icon: Flame, color: 'text-coral', to: '/intelligence' },
    { label: '今日推荐选题', value: k.recommended_topics, unit: '个', tone: 'from-[#F3EEFF] to-[#E7DCFF] dark:from-[#2B204A] dark:to-[#201838]', icon: Sparkles, color: 'text-[#8B5CF6]', to: '/topics' },
    { label: '待生成/审核作品', value: k.pending_articles, unit: '篇', tone: 'from-[#EFF6FF] to-[#DBEAFE] dark:from-[#182947] dark:to-[#132038]', icon: FileText, color: 'text-sky-600', to: '/articles' },
    { label: '已发布作品', value: k.published, unit: '篇', tone: 'from-[#ECFDF5] to-[#D1FAE5] dark:from-[#143528] dark:to-[#10291F]', icon: CheckCircle2, color: 'text-ok', to: '/articles?status=published' },
  ]

  return (
    <div className="space-y-6">
      {ov.llm?.last_error && (
        <div className="card px-4 py-3 border-warn/40 bg-amber-50/70 dark:bg-amber-950/20 flex items-center gap-3 text-[13px]">
          <AlertTriangle className="w-4 h-4 text-warn shrink-0" />
          <span className="flex-1">默认大模型「{ov.llm.name}」最近调用失败（{ov.llm.last_error.slice(0, 90)}），当前使用规则/模板回退模式。</span>
          <Link to="/settings/models" className="btn-outline !h-8">前往配置 API Key</Link>
        </div>
      )}

      {/* A. Welcome hero */}
      <Card className="p-6 bg-gradient-to-r from-[#EEF0FF] via-white to-[#FFF2F4] dark:from-[#1C1E3A] dark:via-[#17192D] dark:to-[#281A28] border-0">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-center gap-3.5">
            <BrandLogo size={44} interactive />
            <div>
              <div className="flex items-center gap-2.5">
                <h1 className="text-[22px] font-bold tracking-tight">AI Creator Studio</h1>
                <Badge tone={ov.running_workflows.length ? 'brand' : 'ok'}>{ov.running_workflows.length ? '任务运行中' : '运行正常'}</Badge>
              </div>
              <p className="text-sub text-[13px] mt-0.5">你的 AI 内容情报与创作中心 · 最近情报同步：{relTime(ov.last_sync)}（{fmtTime(ov.last_sync)}）</p>
            </div>
          </div>
          <div className="flex items-center gap-2.5 flex-wrap">
            <button className="btn-outline group" onClick={collect}><RefreshCw className="w-4 h-4 transition-transform duration-300 group-hover:rotate-180" />开始今日情报采集</button>
            <button className="btn-soft group" onClick={recommend}><Sparkles className="w-4 h-4 transition-transform duration-200 group-hover:scale-110" />AI 智能选题</button>
            <button className="btn-primary group" onClick={newWork}><Plus className="w-4 h-4 transition-transform duration-200 group-hover:rotate-90" />创建新作品</button>
          </div>
        </div>
      </Card>

      {/* B. 5 KPIs */}
      <div className="grid grid-cols-2 md:grid-cols-3 xl:grid-cols-5 gap-4">
        {kpis.map((x) => (
          <Link key={x.label} to={x.to} className={cn('group rounded-2xl p-4 bg-gradient-to-br transition-all duration-200 hover:-translate-y-1 hover:shadow-lg shadow-card border border-white/60 dark:border-line', x.tone)}>
            <div className="flex items-center justify-between text-[12px] text-sub font-medium">
              <span>{x.label}</span>
              <span className="icon-tile bg-white/80 dark:bg-card/80 shadow-sm"><x.icon className={cn('w-4 h-4', x.color)} /></span>
            </div>
            <div className="mt-2 flex items-baseline gap-1"><span className="text-[28px] font-bold tracking-tight">{x.value}</span><span className="text-[12px] text-sub">{x.unit}</span></div>
          </Link>
        ))}
      </div>

      {/* C. Today's best topic + E. Pipeline */}
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-5">
        <div className="xl:col-span-7">
          {best ? (
            <div className="rounded-2xl p-6 text-white bg-gradient-to-br from-[#2B2563] via-[#4034A6] to-[#6B46C1] shadow-xl relative overflow-hidden h-full flex flex-col justify-between">
              <div className="flex items-start justify-between gap-4">
                <div className="space-y-2 flex-1">
                  <div className="flex items-center gap-2 flex-wrap">
                    <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[11px] font-semibold bg-coral text-white"><Flame className="w-3 h-3" />今日最值得发布的选题</span>
                    {best.source && <span className="text-[12px] text-white/75">{best.source.name} · {fmtTime(best.source.event_time || best.source.published_at)}</span>}
                    <span className="text-[11px] bg-white/15 px-2 py-0.5 rounded-full">{best.score_mode === 'llm' ? 'AI 评估' : '规则评估'}</span>
                  </div>
                  <h2 className="text-[20px] font-bold leading-snug">{best.title}</h2>
                  <p className="text-[13px] text-white/85 leading-relaxed">{best.recommend_reason}</p>
                </div>
                <ScoreRing value={best.score} size={68} color="#FF7A85" label="综合分" />
              </div>
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3 my-4 text-[12px]">
                <div className="bg-white/10 rounded-xl p-3"><div className="text-white/70 mb-1">目标受众与传播价值</div><div className="text-white/95">{best.target_audience} · {best.viral_value}</div></div>
                <div className="bg-white/10 rounded-xl p-3"><div className="text-white/70 mb-1">推荐内容结构</div><div className="text-white/95 line-clamp-2">{(best.suggested_structure || []).join(' → ')}</div></div>
              </div>
              <div className="flex items-center gap-2 flex-wrap">
                <button className="btn bg-white text-[#2B2563] hover:bg-white/90 font-semibold" disabled={busy === 'gen'} onClick={() => useBest(best)}>{busy === 'gen' ? <Spinner /> : <PenSquare className="w-4 h-4" />}使用这个选题创作</button>
                {best.intelligence_id && <button className="btn bg-white/15 text-white hover:bg-white/25" onClick={() => setOpenIntel(best.intelligence_id)}>查看详细分析</button>}
                <button className="btn bg-white/15 text-white hover:bg-white/25" onClick={() => favBest(best)}><Bookmark className="w-4 h-4" />加入选题库</button>
                <button className="btn bg-white/10 text-white/85 hover:bg-white/20 ml-auto" onClick={swapBest}><RefreshCw className="w-3.5 h-3.5" />换一个选题</button>
              </div>
            </div>
          ) : (
            <Card className="p-6 h-full grid place-items-center">
              <Empty title="今日尚未生成推荐选题" desc={ov.total_intel ? '已有采集情报，点击「AI 智能选题」生成今日最优与备选选题。' : '请先点击「开始今日情报采集」获取今日 AI 行业动态。'}
                action={ov.total_intel ? <button className="btn-primary" onClick={recommend}><Sparkles className="w-4 h-4" />AI 智能选题</button> : <button className="btn-primary" onClick={collect}><RefreshCw className="w-4 h-4" />采集今日情报</button>} />
            </Card>
          )}
        </div>

        {/* E. Pipeline */}
        <Card className="xl:col-span-5 p-5 flex flex-col justify-between">
          <CardHead icon={<Send className="w-4 h-4" />} title="今日创作流水线" extra={<Link to="/tasks" className="text-[12px] text-brand hover:underline">查看任务日志 →</Link>} />
          <div className="grid grid-cols-2 sm:grid-cols-4 xl:grid-cols-2 gap-2.5">
            {ov.stages.map((s: any, idx: number) => (
              <Link key={s.key} to={s.link} className="group rounded-xl border border-line/80 p-3 hover:border-brand/50 hover:bg-soft/40 hover:-translate-y-0.5 transition-all duration-200 flex items-center justify-between">
                <div>
                  <div className="text-[11px] text-sub">{idx + 1}. {s.name}</div>
                  <div className="text-[18px] font-bold mt-0.5">{s.count}</div>
                </div>
                {s.running ? <Spinner className="text-brand w-4 h-4" /> : <ArrowRight className="w-4 h-4 text-sub/60 transition-transform duration-200 group-hover:translate-x-1 group-hover:text-brand" />}
              </Link>
            ))}
          </div>
        </Card>
      </div>

      {/* D. Global AI hot feed + F. Recent works */}
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-5">
        <Card className="xl:col-span-7 p-5">
          <CardHead icon={<Globe2 className="w-4 h-4" />} title="全球 AI 热点" extra={<Link to="/intelligence" className="text-[12px] text-brand hover:underline">全部情报（{ov.total_intel}） →</Link>} />
          {!ov.hot.length ? <Empty title="暂无情报" desc="点击右上「开始今日情报采集」拉取 Hacker News、GitHub、arXiv、官方博客动态。" /> : (
            <div className="divide-y divide-line/60">
              {ov.hot.map((it: any) => (
                <div key={it.id} onClick={() => setOpenIntel(it.id)} className="py-3 cursor-pointer hover:bg-soft/40 -mx-2 px-2 rounded-xl transition">
                  <div className="flex items-center gap-2 flex-wrap mb-1">
                    <Badge className={CATEGORY_COLORS[it.category]}>{it.category}</Badge>
                    <span className="text-[11px] text-sub">{it.source_name}</span>
                    <span className="text-[11px] text-sub">· 发布 {relTime(it.published_at)}</span>
                    {it.event_time && <span className="text-[11px] text-sub">· 事件 {fmtTime(it.event_time).slice(0, 5)}</span>}
                    <div className="ml-auto flex items-center gap-1.5">
                      {it.suitable_xhs && <Badge tone="coral">适合小红书</Badge>}
                      <Badge tone="brand">重要度 {Math.round(it.importance * 100)}</Badge>
                    </div>
                  </div>
                  <div className="font-semibold text-[14px]">{it.title}</div>
                  {it.summary && <div className="text-[12px] text-sub line-clamp-1 mt-0.5">{it.summary}</div>}
                </div>
              ))}
            </div>
          )}
        </Card>

        <Card className="xl:col-span-5 p-5">
          <CardHead icon={<ImageIconFix />} title="最近作品" extra={<Link to="/articles" className="text-[12px] text-brand hover:underline">全部作品 →</Link>} />
          {!ov.recent_articles.length ? <Empty title="还没有作品" desc="从上方推荐选题开始，或点击右上「新建作品」。" /> : (
            <div className="grid grid-cols-2 gap-3">
              {ov.recent_articles.map((a: any) => {
                const st = ARTICLE_STATUS[a.status] || ARTICLE_STATUS.draft
                return (
                  <Link key={a.id} to={`/editor?article=${a.id}`} className="rounded-xl border border-line/80 overflow-hidden hover:border-brand/50 transition group">
                    <div className="bg-soft relative" style={{ aspectRatio: '3/4' }}>
                      {a.cover ? <img src={a.cover} className="w-full h-full object-cover group-hover:scale-[1.02] transition" alt="" /> :
                        <div className="w-full h-full grid place-items-center text-sub text-[12px] p-3 text-center"><ImgIcon className="w-6 h-6 mb-1 opacity-50" />未生成封面</div>}
                      <Badge tone={st.tone} className="absolute top-2 left-2 shadow-sm">{st.label}</Badge>
                    </div>
                    <div className="p-2.5">
                      <div className="font-medium text-[13px] line-clamp-1">{a.title || '（未命名草稿）'}</div>
                      <div className="text-[11px] text-sub mt-0.5 flex justify-between"><span>{a.category}</span><span>{relTime(a.updated_at)}</span></div>
                    </div>
                  </Link>
                )
              })}
            </div>
          )}
        </Card>
      </div>
      <IntelDrawer id={openIntel} initialItem={ov.hot.find((x: any) => x.id === openIntel)} onClose={() => setOpenIntel(null)} />
    </div>
  )
}
function ImageIconFix() { return <ImgIcon className="w-4 h-4" /> }
