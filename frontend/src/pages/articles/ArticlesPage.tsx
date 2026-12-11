import { useEffect, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useSearchParams } from 'react-router-dom'
import { Search, Trash2, Copy, PenSquare, Wand2, Send } from 'lucide-react'
import { api, ARTICLE_STATUS, relTime } from '../../services/api'
import { useUI } from '../../stores/ui'
import { Badge, Card, ConfirmModal, Empty, Loading, PageHeader, Tabs } from '../../components/ui'

export default function ArticlesPage() {
  const [sp] = useSearchParams()
  const { toast } = useUI()
  const qc = useQueryClient()
  const [status, setStatus] = useState(sp.get('status') || '')
  const [q, setQ] = useState('')
  const [delId, setDelId] = useState<number | null>(null)

  useEffect(() => { setStatus(sp.get('status') || '') }, [sp])
  const { data: list = [], isLoading, refetch } = useQuery({ queryKey: ['articles', status, q], queryFn: () => api.get(`/api/articles?status=${status}&q=${encodeURIComponent(q)}`) })

  return (
    <div className="space-y-5">
      <PageHeader title={status === 'draft' ? '草稿箱' : '作品管理'} desc="全部创作作品、状态流转与封面预览" />
      <Card className="p-4 flex flex-wrap items-center gap-3">
        <Tabs tabs={[{ key: '', label: '全部' }, { key: 'draft', label: '草稿' }, { key: 'review', label: '待审核' }, { key: 'ready', label: '可发布' }, { key: 'published', label: '已发布' }]} value={status} onChange={setStatus} />
        <div className="relative flex-1 min-w-[200px]"><Search className="w-4 h-4 absolute left-3 top-1/2 -translate-y-1/2 text-sub" />
          <input className="input !pl-9" placeholder="搜索作品标题…" value={q} onChange={(e) => setQ(e.target.value)} /></div>
      </Card>

      {isLoading ? <Loading /> : !list.length ? <Card className="p-8"><Empty title="暂无作品" /></Card> : (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4 gap-4">
          {list.map((a: any) => {
            const st = ARTICLE_STATUS[a.status] || ARTICLE_STATUS.draft
            return (
              <Card key={a.id} className="overflow-hidden flex flex-col">
                <div className="bg-soft relative" style={{ aspectRatio: '3/4' }}>
                  {a.cover ? <img src={a.cover} className="w-full h-full object-cover" alt="" /> : <div className="w-full h-full grid place-items-center text-sub text-[12px]">未生成封面</div>}
                  <Badge tone={st.tone} className="absolute top-3 left-3">{st.label}</Badge>
                  <Badge tone="gray" className="absolute top-3 right-3">{a.image_count} 图</Badge>
                </div>
                <div className="p-4 flex-1 flex flex-col justify-between gap-3">
                  <div>
                    <div className="font-semibold text-[14px] line-clamp-2">{a.title || '（未命名草稿）'}</div>
                    <div className="text-[12px] text-sub mt-1">{a.category} · {a.word_count} 字 · {relTime(a.updated_at)}</div>
                  </div>
                  <div className="flex items-center gap-1.5 pt-2 border-t border-line/60">
                    <Link to={`/editor?article=${a.id}`} className="btn-soft !h-8 !px-2.5 text-[12px]"><PenSquare className="w-3.5 h-3.5" />编辑</Link>
                    <Link to={`/visual-studio?article=${a.id}`} className="btn-outline !h-8 !px-2.5 text-[12px]"><Wand2 className="w-3.5 h-3.5" />图片</Link>
                    <Link to={`/publishing?article=${a.id}`} className="btn-outline !h-8 !px-2.5 text-[12px]"><Send className="w-3.5 h-3.5" /></Link>
                    <button className="btn-ghost !h-8 !px-2 ml-auto" title="复制" onClick={async () => { await api.post(`/api/articles/${a.id}/duplicate`); refetch(); toast('已复制', 'ok') }}><Copy className="w-3.5 h-3.5" /></button>
                    <button className="btn-ghost !h-8 !px-2 text-risk" onClick={() => setDelId(a.id)}><Trash2 className="w-3.5 h-3.5" /></button>
                  </div>
                </div>
              </Card>
            )
          })}
        </div>
      )}
      <ConfirmModal open={!!delId} onClose={() => setDelId(null)} title="删除作品" danger confirmText="确认删除"
        onConfirm={async () => { await api.del(`/api/articles/${delId}?confirm=true`); setDelId(null); refetch(); qc.invalidateQueries({ queryKey: ['dashboard'] }) }}>将同时删除该作品的文案版本与关联图片，确定继续吗？</ConfirmModal>
    </div>
  )
}
