import { useEffect, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useSearchParams } from 'react-router-dom'
import { RefreshCw, Search, ExternalLink, Bookmark, CheckCircle2, Flame } from 'lucide-react'
import { api, CATEGORY_COLORS, fmtTime, qs, relTime } from '../../services/api'
import { useUI } from '../../stores/ui'
import { Badge, Card, Empty, Loading, ModeBadge, PageHeader, Tabs } from '../../components/ui'
import { IntelDrawer } from '../dashboard/DashboardPage'

export default function IntelligencePage() {
  const [sp, setSp] = useSearchParams()
  const qc = useQueryClient()
  const { toast, track } = useUI()

  const [range, setRange] = useState('24h')
  const [start, setStart] = useState('')
  const [end, setEnd] = useState('')
  const [cat, setCat] = useState(sp.get('category') || '')
  const [srcType, setSrcType] = useState(sp.get('source_type') || '')
  const [qInput, setQInput] = useState('')
  const [q, setQ] = useState('')
  const [sort, setSort] = useState('importance')
  const [openId, setOpenId] = useState<number | null>(sp.get('open') ? Number(sp.get('open')) : null)

  useEffect(() => {
    const t = setTimeout(() => setQ(qInput), 250)
    return () => clearTimeout(t)
  }, [qInput])

  useEffect(() => {
    setCat(sp.get('category') || '')
    setSrcType(sp.get('source_type') || '')
    if (sp.get('open')) setOpenId(Number(sp.get('open')))
  }, [sp])

  const { data: meta } = useQuery({ queryKey: ['intel-meta'], queryFn: () => api.get('/api/intelligence/meta'), staleTime: 60_000 })
  const { data, isLoading, refetch } = useQuery({
    queryKey: ['intel', range, start, end, cat, srcType, q, sort],
    queryFn: () => api.get(`/api/intelligence${qs({ range, start_date: start, end_date: end, category: cat, source_type: srcType, q, sort, limit: 80 })}`),
    placeholderData: (prev: any) => prev,
  })

  const collect = async () => {
    try {
      const r = await api.post('/api/intelligence/collect')
      toast('正在采集全球 AI 情报…')
      track('情报采集', r.run_id, () => { refetch(); qc.invalidateQueries({ queryKey: ['dashboard'] }) })
    } catch (e: any) { toast(e.message, 'err') }
  }
  const toTopic = async (e: any, id: number) => {
    e.stopPropagation()
    await api.post(`/api/intelligence/${id}/to-topic`)
    toast('已加入选题库', 'ok')
    qc.invalidateQueries({ queryKey: ['topics'] })
  }

  return (
    <div className="space-y-5">
      <PageHeader
        title={srcType === 'github' ? 'GitHub 开源项目' : cat === 'AI应用' ? 'AI 工具库' : '全球 AI 情报中心'}
        desc="多信源聚合 · 去重合并 · 发布时间与事件时间分离标注"
        actions={<button className="btn-primary" onClick={collect}><RefreshCw className="w-4 h-4" />立即采集情报</button>}
      />

      <Card className="p-4 flex flex-wrap items-center gap-3">
        <Tabs tabs={[{ key: '24h', label: '最近24小时' }, { key: '7d', label: '最近7天' }, { key: '30d', label: '最近30天' }, { key: 'custom', label: '自定义' }]} value={range} onChange={setRange} />
        {range === 'custom' && (
          <div className="flex items-center gap-1.5">
            <input type="date" className="input !w-36" value={start} onChange={(e) => setStart(e.target.value)} />
            <span className="text-sub">至</span>
            <input type="date" className="input !w-36" value={end} onChange={(e) => setEnd(e.target.value)} />
          </div>
        )}
        <select className="input !w-32" value={cat} onChange={(e) => setCat(e.target.value)}>
          <option value="">全部分类</option>
          {(meta?.categories || []).map((c: string) => <option key={c} value={c}>{c}</option>)}
        </select>
        <select className="input !w-36" value={srcType} onChange={(e) => setSrcType(e.target.value)}>
          <option value="">全部信源</option>
          <option value="hackernews">Hacker News</option>
          <option value="github">GitHub</option>
          <option value="arxiv">arXiv</option>
          <option value="rss">官方/媒体 RSS</option>
          <option value="tavily">Tavily</option>
        </select>
        <select className="input !w-32" value={sort} onChange={(e) => setSort(e.target.value)}>
          <option value="importance">按重要性</option>
          <option value="viral">按传播潜力</option>
          <option value="heat">按原始热度</option>
          <option value="published_at">按最新发布</option>
        </select>
        <div className="relative flex-1 min-w-[180px]">
          <Search className="w-4 h-4 absolute left-3 top-1/2 -translate-y-1/2 text-sub" />
          <input className="input !pl-9" placeholder="关键词筛选…" value={qInput} onChange={(e) => setQInput(e.target.value)} />
        </div>
        <div className="text-[12px] text-sub">共 {data?.total ?? 0} 条</div>
      </Card>

      {isLoading ? <Loading /> : !data?.items?.length ? (
        <Card className="p-8"><Empty title="当前筛选下暂无情报" desc="可尝试切换时间范围，或点击右上「立即采集情报」。" action={<button className="btn-primary" onClick={collect}>采集情报</button>} /></Card>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          {data.items.map((it: any) => (
            <Card key={it.id} onClick={() => setOpenId(it.id)} className="p-4 cursor-pointer hover:border-brand/50 transition flex flex-col justify-between gap-3">
              <div>
                <div className="flex items-center gap-1.5 flex-wrap mb-2">
                  <Badge className={CATEGORY_COLORS[it.category]}>{it.category}</Badge>
                  <Badge tone={it.is_official ? 'brand' : 'gray'}>{it.source_name}</Badge>
                  {it.other_sources_count > 0 && <Badge tone="blue">+{it.other_sources_count} 佐证</Badge>}
                  <ModeBadge mode={it.enrich_mode} kind="enrich" />
                  {it.used_in_article && <Badge tone="ok"><CheckCircle2 className="w-3 h-3" />已创作</Badge>}
                </div>
                <div className="font-semibold text-[15px] leading-snug">{it.title}</div>
                {it.summary && <p className="text-[13px] text-sub mt-1.5 line-clamp-2">{it.summary}</p>}
                {it.key_data?.length > 0 && <div className="flex flex-wrap gap-1.5 mt-2">{it.key_data.slice(0, 4).map((k: string, i: number) => <Badge key={i} tone="gray">{k}</Badge>)}</div>}
              </div>
              <div className="flex items-center justify-between pt-2.5 border-t border-line/60 text-[12px] text-sub">
                <div className="space-x-2">
                  <span>发布：{relTime(it.published_at)}</span>
                  {it.event_time && <span>· 事件：{fmtTime(it.event_time).slice(0, 10)}</span>}
                  <span>· 可信 {Math.round(it.credibility * 100)}%</span>
                  <span>· 传播 {Math.round(it.virality * 100)}%</span>
                </div>
                <div className="flex items-center gap-1">
                  <a href={it.url} target="_blank" rel="noreferrer" onClick={(e) => e.stopPropagation()} className="btn-ghost !h-7 !px-2"><ExternalLink className="w-3.5 h-3.5" /></a>
                  <button className="btn-soft !h-7 !px-2.5 text-[12px]" onClick={(e) => toTopic(e, it.id)}><Bookmark className="w-3 h-3" />加入选题库</button>
                </div>
              </div>
            </Card>
          ))}
        </div>
      )}
      <IntelDrawer
        id={openId}
        initialItem={(data?.items || []).find((x: any) => x.id === openId)}
        onClose={() => { setOpenId(null); if (sp.get('open')) { sp.delete('open'); setSp(sp) } }}
      />
    </div>
  )
}
