import { useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { ChevronLeft, ChevronRight, Copy, CalendarDays } from 'lucide-react'
import { api } from '../../services/api'
import { useUI } from '../../stores/ui'
import { Badge, Card, Loading, PageHeader, Tabs, cn } from '../../components/ui'

export default function CalendarPage() {
  const { toast } = useUI()
  const qc = useQueryClient()
  const now = new Date()
  const [ym, setYm] = useState(`${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}`)
  const [view, setView] = useState('calendar')
  const { data, isLoading, refetch } = useQuery({ queryKey: ['calendar', ym], queryFn: () => api.get(`/api/calendar?month=${ym}`) })

  const stepMonth = (d: number) => {
    const [y, m] = ym.split('-').map(Number)
    const dt = new Date(y, m - 1 + d, 1)
    setYm(`${dt.getFullYear()}-${String(dt.getMonth() + 1).padStart(2, '0')}`)
  }

  const dropTo = async (e: React.DragEvent, date: string) => {
    e.preventDefault()
    const raw = e.dataTransfer.getData('text/plain')
    if (!raw) return
    const [type, id] = raw.split(':')
    await api.patch('/api/calendar/reschedule', { type, id: Number(id), date })
    refetch(); toast(`已调整到 ${date}`, 'ok')
  }

  const [y, m] = ym.split('-').map(Number)
  const firstDow = (new Date(y, m - 1, 1).getDay() + 6) % 7
  const daysInMonth = new Date(y, m, 0).getDate()
  const cells = Array.from({ length: firstDow + daysInMonth }, (_, i) => i < firstDow ? null : i - firstDow + 1)
  const events: any[] = data?.events || []
  const byDay = (d: number) => events.filter((e) => e.date === `${ym}-${String(d).padStart(2, '0')}`)
  const stMap: Record<string, [string, string]> = { topic_pending: ['待选题', 'gray'], creating: ['创作中', 'brand'], reviewing: ['待审核', 'warn'], ready: ['待发布', 'coral'], published: ['已发布', 'ok'] }

  return (
    <div className="space-y-5">
      <PageHeader title="内容日历" desc={`每日计划目标：${data?.daily_target ?? 1} 篇（可在系统配置修改）· 支持拖拽调整日期`}
        actions={<>
          <Tabs tabs={[{ key: 'calendar', label: '日历视图' }, { key: 'list', label: '列表视图' }]} value={view} onChange={setView} />
          <div className="flex items-center gap-1"><button className="btn-outline !px-2" onClick={() => stepMonth(-1)}><ChevronLeft className="w-4 h-4" /></button>
            <span className="px-3 font-semibold">{ym}</span>
            <button className="btn-outline !px-2" onClick={() => stepMonth(1)}><ChevronRight className="w-4 h-4" /></button></div>
        </>} />

      {isLoading ? <Loading /> : view === 'calendar' ? (
        <Card className="p-4">
          <div className="grid grid-cols-7 text-center text-[12px] text-sub font-medium pb-2">
            {['周一', '周二', '周三', '周四', '周五', '周六', '周日'].map((w) => <div key={w}>{w}</div>)}
          </div>
          <div className="grid grid-cols-7 gap-2">
            {cells.map((d, i) => {
              const iso = d ? `${ym}-${String(d).padStart(2, '0')}` : ''
              return (
                <div key={i} onDragOver={(e) => d && e.preventDefault()} onDrop={(e) => d && dropTo(e, iso)}
                  className={cn('min-h-[108px] rounded-xl border border-line/70 p-2 text-[12px]', !d && 'bg-soft/30 border-transparent')}>
                  {d && <div className="font-semibold text-sub mb-1">{d}</div>}
                  <div className="space-y-1">
                    {d && byDay(d).map((ev: any) => (
                      <Link key={`${ev.type}-${ev.id}`} draggable onDragStart={(e) => e.dataTransfer.setData('text/plain', `${ev.type}:${ev.id}`)}
                        to={ev.type === 'article' ? `/editor?article=${ev.id}` : '/topics'}
                        className="block rounded-lg bg-brand-50 dark:bg-brand/20 px-1.5 py-1 truncate hover:ring-1 hover:ring-brand">
                        <span className="font-medium">{ev.title}</span>
                      </Link>
                    ))}
                  </div>
                </div>
              )
            })}
          </div>
        </Card>
      ) : (
        <Card className="p-5 divide-y divide-line/60">
          {!events.length ? <div className="py-8 text-center text-sub">本月暂无排期或作品</div> : events.map((ev: any) => {
            const [lbl, tone] = stMap[ev.status] || [ev.status, 'gray']
            return (
              <div key={`${ev.type}-${ev.id}`} className="py-3 flex items-center justify-between gap-3">
                <div className="flex items-center gap-3"><CalendarDays className="w-4 h-4 text-sub" />
                  <div><div className="font-medium">{ev.title}</div><div className="text-[12px] text-sub">{ev.date}</div></div>
                </div>
                <div className="flex items-center gap-2">
                  <Badge tone={tone}>{lbl}</Badge>
                  {ev.type === 'article' && <button className="btn-outline !h-7 text-[12px]" onClick={async () => { await api.post(`/api/articles/${ev.id}/duplicate`); refetch(); qc.invalidateQueries({ queryKey: ['articles'] }); toast('已复制为新草稿', 'ok') }}><Copy className="w-3 h-3" />复制</button>}
                </div>
              </div>
            )
          })}
        </Card>
      )}
    </div>
  )
}
