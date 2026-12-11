import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { LineChart, Line, XAxis, YAxis, Tooltip, ResponsiveContainer, BarChart, Bar as RBar, CartesianGrid } from 'recharts'
import { Plus, Upload, BarChart3, Info } from 'lucide-react'
import { api } from '../../services/api'
import { useUI } from '../../stores/ui'
import { Badge, Card, CardHead, Empty, Loading, Modal, PageHeader, Tabs } from '../../components/ui'

export default function AnalyticsPage() {
  const { toast } = useUI()
  const [days, setDays] = useState('30')
  const [mOpen, setMOpen] = useState(false)
  const [f, setF] = useState({ article_id: '', views: 0, likes: 0, favorites: 0, comments: 0, shares: 0, followers_delta: '' })

  const { data, isLoading, refetch } = useQuery({ queryKey: ['analytics', days], queryFn: () => api.get(`/api/analytics/overview?days=${days}`) })
  const { data: pubArts = [] } = useQuery({ queryKey: ['pub-arts'], queryFn: () => api.get('/api/articles?status=published') })

  const submitMetric = async () => {
    try {
      await api.post('/api/analytics/metrics', { ...f, article_id: Number(f.article_id), followers_delta: f.followers_delta === '' ? null : Number(f.followers_delta) })
      setMOpen(false); refetch(); toast('已录入真实运营数据', 'ok')
    } catch (e: any) { toast(e.message, 'err') }
  }

  if (isLoading || !data) return <Loading />
  const t = data.totals

  return (
    <div className="space-y-5">
      <PageHeader title="运营数据分析" desc="严格区分数据来源：官方授权 / 手动录入 / 授权导入报表 / 尚未获得"
        actions={<>
          <Tabs tabs={[{ key: '7', label: '7天' }, { key: '30', label: '30天' }, { key: '90', label: '90天' }]} value={days} onChange={setDays} />
          <button className="btn-outline" onClick={() => setMOpen(true)}><Plus className="w-4 h-4" />录入作品数据</button>
          <label className="btn-soft cursor-pointer"><Upload className="w-4 h-4" />导入 CSV<input type="file" accept=".csv" className="hidden" onChange={async (e) => { const fl = e.target.files?.[0]; if (fl) { const r = await api.upload('/api/analytics/import-csv', fl); toast(`导入 ${r.imported} 条`, 'ok'); refetch() } }} /></label>
        </>} />

      <div className="card p-3.5 text-[12px] flex flex-wrap items-center gap-3">
        <Info className="w-4 h-4 text-brand" />
        <span>数据来源分布：</span>
        <Badge tone="brand">官方授权 {data.sources.official_api}</Badge>
        <Badge tone="ok">手动录入 {data.sources.manual}</Badge>
        <Badge tone="blue">导入报表 {data.sources.imported_csv}</Badge>
        <span className="text-sub">· 尚未获得：{data.unavailable.join('、')}</span>
      </div>

      <div className="grid grid-cols-2 md:grid-cols-3 xl:grid-cols-6 gap-3">
        {[
          ['周期发布作品', data.published_count],
          ['阅读量', t ? t.views : '—'],
          ['点赞量', t ? t.likes : '—'],
          ['收藏量', t ? t.favorites : '—'],
          ['评论量', t ? t.comments : '—'],
          ['分享 / 涨粉', t ? `${t.shares} / ${data.followers_delta ?? '—'}` : '—'],
        ].map(([l, v]) => (
          <Card key={String(l)} className="p-4"><div className="text-[12px] text-sub">{l}</div><div className="text-[22px] font-bold mt-1">{v}</div></Card>
        ))}
      </div>

      {!data.has_data ? (
        <Card className="p-10">
          <Empty icon={<BarChart3 className="w-6 h-6" />} title="暂无真实运营数据"
            desc="系统绝不使用模拟数据冒充真实运营数据。发布作品后，点击右上「录入作品数据」或「导入 CSV」即可生成趋势分析与标题互动率复盘。"
            action={<button className="btn-primary" onClick={() => setMOpen(true)}><Plus className="w-4 h-4" />录入第一条数据</button>} />
        </Card>
      ) : (
        <>
          <div className="grid grid-cols-1 xl:grid-cols-12 gap-5">
            <Card className="xl:col-span-7 p-5">
              <CardHead title="阅读与互动趋势" />
              <div className="h-64"><ResponsiveContainer width="100%" height="100%"><LineChart data={data.trend}><CartesianGrid strokeDasharray="3 3" opacity={0.2} /><XAxis dataKey="date" fontSize={12} /><YAxis fontSize={12} /><Tooltip /><Line type="monotone" dataKey="views" name="阅读" stroke="#6D5EF5" strokeWidth={2.5} /><Line type="monotone" dataKey="interactions" name="互动" stroke="#FF4D5E" strokeWidth={2} /></LineChart></ResponsiveContainer></div>
            </Card>
            <Card className="xl:col-span-5 p-5">
              <CardHead title="内容类型表现" />
              <div className="h-64"><ResponsiveContainer width="100%" height="100%"><BarChart data={data.by_category}><CartesianGrid strokeDasharray="3 3" opacity={0.2} /><XAxis dataKey="category" fontSize={12} /><YAxis fontSize={12} /><Tooltip /><RBar dataKey="views" name="阅读" fill="#6D5EF5" radius={[6, 6, 0, 0]} /></BarChart></ResponsiveContainer></div>
            </Card>
          </div>
          <Card className="p-5 space-y-3">
            <CardHead title="单篇效果与洞察" extra={<span className="text-[12px] text-brand">{data.insight}</span>} />
            <div className="overflow-auto">
              <table className="w-full text-[13px]">
                <thead><tr className="text-left text-sub border-b border-line"><th className="py-2">标题</th><th>类型</th><th>阅读</th><th>赞/藏/评</th><th>互动率</th><th>数据来源</th></tr></thead>
                <tbody className="divide-y divide-line/60">
                  {data.articles.map((r: any) => (
                    <tr key={r.article_id}><td className="py-2.5 font-medium">{r.title}</td><td>{r.category}</td><td>{r.views}</td><td>{r.likes}/{r.favorites}/{r.comments}</td><td>{r.engagement_rate !== null ? `${r.engagement_rate}%` : '样本<100'}</td><td><Badge tone="ok">{r.data_source}</Badge></td></tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>
        </>
      )}

      <Modal open={mOpen} onClose={() => setMOpen(false)} title="录入已发布作品数据"
        footer={<><button className="btn-outline" onClick={() => setMOpen(false)}>取消</button><button className="btn-primary" onClick={submitMetric}>保存</button></>}>
        {!pubArts.length ? <div className="text-[13px] text-sub">暂无「已发布」状态的作品。请先在发布工作台完成发布或标记手动发布。</div> : (
          <div className="space-y-3">
            <div><label className="label">选择已发布作品</label>
              <select className="input" value={f.article_id} onChange={(e) => setF({ ...f, article_id: e.target.value })}>
                <option value="">请选择…</option>
                {pubArts.map((a: any) => <option key={a.id} value={a.id}>#{a.id} {a.title}</option>)}
              </select></div>
            <div className="grid grid-cols-2 gap-3">
              {[['views', '阅读量'], ['likes', '点赞'], ['favorites', '收藏'], ['comments', '评论'], ['shares', '分享']].map(([k, l]) => (
                <div key={k}><label className="label">{l}</label><input type="number" min={0} className="input" value={(f as any)[k]} onChange={(e) => setF({ ...f, [k]: Number(e.target.value) })} /></div>
              ))}
              <div><label className="label">涨粉（可选）</label><input type="number" className="input" value={f.followers_delta} onChange={(e) => setF({ ...f, followers_delta: e.target.value })} /></div>
            </div>
          </div>
        )}
      </Modal>
    </div>
  )
}
