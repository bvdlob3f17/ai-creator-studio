import { useEffect, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Play, Clock, CheckCircle2, XCircle } from 'lucide-react'
import { api, fmtTime } from '../../services/api'
import { useUI } from '../../stores/ui'
import { Badge, Card, CardHead, Loading, PageHeader, Spinner, Toggle, cn } from '../../components/ui'

const fmtMs = (ms: number | null | undefined) => {
  if (ms === null || ms === undefined) return ''
  if (ms < 1000) return `${ms}ms`
  return `${(ms / 1000).toFixed(1)}s`
}

export default function TasksPage() {
  const { toast, track } = useUI()
  const [anyRunning, setAnyRunning] = useState(false)
  const { data: wfs = [], isLoading, refetch } = useQuery({
    queryKey: ['workflows'],
    queryFn: () => api.get('/api/workflows'),
    refetchInterval: anyRunning ? 1500 : 5000,
  })
  const { data: logs = [], refetch: refetchLogs } = useQuery({
    queryKey: ['wf-logs'],
    queryFn: () => api.get('/api/workflows/logs?limit=25'),
    refetchInterval: anyRunning ? 2000 : 5000,
  })
  const { data: ov } = useQuery({
    queryKey: ['dashboard'],
    queryFn: () => api.get('/api/dashboard/overview'),
    refetchInterval: anyRunning ? 3000 : 15000,
  })

  const [selWf, setSelWf] = useState('daily_intelligence')
  const [selRun, setSelRun] = useState<string | null>(null)
  const [filterCurWf, setFilterCurWf] = useState(false)

  const wf = wfs.find((w: any) => w.key === selWf) || wfs[0]

  useEffect(() => {
    setAnyRunning(wfs.some((w: any) => w.running))
  }, [wfs])

  // Auto-follow the active or latest run for the selected workflow
  useEffect(() => {
    if (!wf) return
    if (wf.active_run_id) {
      setSelRun(wf.active_run_id)
      return
    }
    const curRunBelongsToWf = logs.some((l: any) => l.run_id === selRun && l.workflow_key === wf.key)
    if (!selRun || !curRunBelongsToWf) {
      if (wf.latest_run?.run_id) setSelRun(wf.latest_run.run_id)
    }
  }, [wf?.key, wf?.active_run_id, wf?.latest_run?.run_id])

  const { data: runDetail } = useQuery({
    queryKey: ['run-detail', selRun],
    queryFn: () => api.get(`/api/workflows/runs/${selRun}`),
    enabled: !!selRun,
    refetchInterval: (q) => (q.state.data?.status === 'running' || wf?.running ? 1000 : false),
  })

  const runNow = async (key: string) => {
    try {
      const r = await api.post(`/api/workflows/${key}/run`)
      setSelWf(key)
      setSelRun(r.run_id)
      refetch()
      refetchLogs()
      track(key, r.run_id, () => { refetch(); refetchLogs() })
    } catch (e: any) { toast(e.message, 'err') }
  }

  if (isLoading) return <Loading />
  const k = ov?.kpis || {}

  // Determine the run snapshot to display in the node progress grid
  const activeSnapshot =
    (runDetail && (!wf || runDetail.workflow_key === wf.key) ? runDetail : null) ||
    wf?.latest_run ||
    null

  const stepNodes: any[] =
    activeSnapshot?.steps?.length
      ? activeSnapshot.steps
      : (wf?.steps || []).map((name: string, index: number) => ({
          index,
          name,
          status: 'pending',
          detail: '',
          duration_ms: null,
        }))

  const runStatus = activeSnapshot?.status || (wf?.running ? 'running' : 'idle')
  const progressPct = activeSnapshot?.progress_pct ?? 0
  const elapsedSec = activeSnapshot?.elapsed_sec ?? 0
  const curIdx = activeSnapshot?.current_step_index ?? -1
  const curStep = stepNodes.find((s) => s.index === curIdx) || stepNodes.find((s) => s.status === 'running')
  const visibleLogs = filterCurWf && wf ? logs.filter((l: any) => l.workflow_key === wf.key) : logs

  return (
    <div className="space-y-5">
      <PageHeader title="今日任务与 AI 工作流" desc="实时查看每个工作流节点的执行进度、耗时、日志与失败原因" />

      {/* Today checklist */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
        {[
          ['1. 今日情报采集', k.intel_today > 0, `${k.intel_today || 0} 条`],
          ['2. 今日选题筛选', k.recommended_topics > 0, `${k.recommended_topics || 0} 个推荐`],
          ['3. 今日待处理作品', k.pending_articles === 0, `${k.pending_articles || 0} 篇待处理`],
          ['4. 今日已发布', k.published_today > 0, `${k.published_today || 0} 篇`],
        ].map(([t, ok, val]) => (
          <Card key={String(t)} className="p-4 flex items-center justify-between">
            <div><div className="text-[12px] text-sub">{t}</div><div className="font-bold text-[16px] mt-0.5">{val}</div></div>
            {ok ? <CheckCircle2 className="w-5 h-5 text-ok" /> : <Clock className="w-5 h-5 text-sub/50" />}
          </Card>
        ))}
      </div>

      {/* Workflow list + live node progress */}
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-5 items-start">
        <Card className="xl:col-span-4 p-4 space-y-2">
          <CardHead title="工作流列表" />
          {wfs.map((w: any) => {
            const pct = w.latest_run?.progress_pct
            return (
              <div
                key={w.key}
                onClick={() => { setSelWf(w.key); setSelRun(w.active_run_id || w.latest_run?.run_id || null) }}
                className={cn(
                  'p-3 rounded-xl border cursor-pointer transition flex items-center justify-between gap-2',
                  wf?.key === w.key ? 'border-brand bg-brand-50/60 dark:bg-brand/15' : 'border-line hover:bg-soft/40'
                )}
              >
                <div className="min-w-0 flex-1">
                  <div className="flex items-center gap-1.5">
                    <span className="font-medium text-[13px] truncate">{w.name}</span>
                    {w.running && <span className="w-2 h-2 rounded-full bg-brand animate-pulse shrink-0" />}
                  </div>
                  <div className="text-[11px] text-sub">
                    {w.cron ? `定时：${w.cron}` : '按需触发'} · {w.running ? `运行中 ${pct ?? 0}%` : w.last_status}
                  </div>
                </div>
                <div className="flex items-center gap-2 shrink-0" onClick={(e) => e.stopPropagation()}>
                  {['daily_intelligence', 'daily_topics'].includes(w.key) && (
                    <>
                      <Toggle checked={w.enabled} onChange={async (v) => { await api.patch(`/api/workflows/${w.key}`, { enabled: v }); refetch() }} />
                      <button className="btn-soft !h-7 !px-2" disabled={w.running} onClick={() => runNow(w.key)}>
                        {w.running ? <Spinner className="w-3.5 h-3.5" /> : <Play className="w-3.5 h-3.5" />}
                      </button>
                    </>
                  )}
                </div>
              </div>
            )
          })}
        </Card>

        {wf && (
          <Card className="xl:col-span-8 p-5 space-y-4">
            <div className="flex items-center justify-between flex-wrap gap-2">
              <div>
                <h2 className="font-bold text-[16px]">{wf.name}</h2>
                <p className="text-[12px] text-sub">{wf.description}</p>
              </div>
              {['daily_intelligence', 'daily_topics'].includes(wf.key) && (
                <div className="flex items-center gap-2">
                  <input
                    className="input !w-36"
                    defaultValue={wf.cron}
                    placeholder="0 8 * * *"
                    onBlur={async (e) => {
                      if (e.target.value !== wf.cron) {
                        try {
                          await api.patch(`/api/workflows/${wf.key}`, { cron: e.target.value })
                          refetch()
                          toast('定时规则已更新', 'ok')
                        } catch (err: any) { toast(err.message, 'err') }
                      }
                    }}
                  />
                  <button className="btn-primary" disabled={wf.running} onClick={() => runNow(wf.key)}>
                    {wf.running ? <Spinner className="w-4 h-4" /> : <Play className="w-4 h-4" />}
                    {wf.running ? '执行中…' : '立即执行'}
                  </button>
                </div>
              )}
            </div>

            {/* Overall live progress bar */}
            <div className="rounded-xl border border-line bg-soft/40 p-3.5 space-y-2">
              <div className="flex flex-wrap items-center justify-between gap-2 text-[12px]">
                <div className="flex items-center gap-2 min-w-0">
                  <Badge tone={runStatus === 'success' ? 'ok' : runStatus === 'failed' ? 'risk' : runStatus === 'running' ? 'brand' : 'gray'}>
                    {runStatus === 'running' ? '执行中' : runStatus === 'success' ? '已完成' : runStatus === 'failed' ? '执行失败' : '等待执行'}
                  </Badge>
                  <span className="font-medium truncate">
                    {curStep
                      ? `${curStep.index + 1}. ${curStep.name}${curStep.detail ? ` — ${curStep.detail}` : ''}`
                      : activeSnapshot
                        ? `共 ${stepNodes.length} 个节点`
                        : '点击「立即执行」开始运行'}
                  </span>
                </div>
                <div className="flex items-center gap-3 text-sub shrink-0 font-mono">
                  {activeSnapshot && <span>已用 {elapsedSec}s</span>}
                  <span className="font-bold text-ink">{progressPct}%</span>
                </div>
              </div>
              <div className="h-2 rounded-full bg-line/70 overflow-hidden">
                <div
                  className={cn(
                    'h-full rounded-full transition-all duration-300',
                    runStatus === 'failed' ? 'bg-risk' : runStatus === 'success' ? 'bg-ok' : 'bg-brand'
                  )}
                  style={{ width: `${Math.max(runStatus === 'running' ? 6 : 0, progressPct)}%` }}
                />
              </div>
            </div>

            {/* Non-clipping responsive step node grid */}
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
              {stepNodes.map((s: any, i: number) => {
                const st = s.status || 'pending'
                const idx = s.index ?? i
                return (
                  <div
                    key={`${idx}-${s.name}`}
                    className={cn(
                      'rounded-xl border p-3.5 transition space-y-1.5',
                      st === 'running'
                        ? 'border-brand bg-brand-50/70 dark:bg-brand/15 ring-2 ring-brand/20'
                        : st === 'done'
                          ? 'border-ok/40 bg-ok/5'
                          : st === 'failed'
                            ? 'border-risk/50 bg-risk/5'
                            : 'border-line bg-soft/30 opacity-75'
                    )}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <div className="flex items-center gap-2 min-w-0">
                        {st === 'running' ? (
                          <Spinner className="w-4 h-4 text-brand shrink-0" />
                        ) : st === 'done' ? (
                          <CheckCircle2 className="w-4 h-4 text-ok shrink-0" />
                        ) : st === 'failed' ? (
                          <XCircle className="w-4 h-4 text-risk shrink-0" />
                        ) : (
                          <span className="w-4 h-4 rounded-full border border-sub/40 text-[10px] grid place-items-center text-sub shrink-0">{idx + 1}</span>
                        )}
                        <span className="font-semibold text-[13px] truncate">{idx + 1}. {s.name}</span>
                      </div>
                      <span className="text-[11px] font-mono text-sub shrink-0">
                        {st === 'running' ? '进行中…' : fmtMs(s.duration_ms)}
                      </span>
                    </div>
                    <div className={cn('text-[11px] leading-relaxed line-clamp-2 min-h-[16px]', st === 'failed' ? 'text-risk' : 'text-sub')}>
                      {s.detail || (st === 'done' ? '已完成' : st === 'running' ? '正在执行…' : '等待前置节点')}
                    </div>
                  </div>
                )
              })}
            </div>

            <div>
              <div className="flex items-center justify-between mb-2">
                <div className="font-semibold text-[13px]">最近执行记录（点击切换查看节点与日志）</div>
                <div className="flex gap-1 text-[11px]">
                  <button className={cn('px-2 py-0.5 rounded', !filterCurWf ? 'bg-brand text-white' : 'bg-soft text-sub')} onClick={() => setFilterCurWf(false)}>全部</button>
                  <button className={cn('px-2 py-0.5 rounded', filterCurWf ? 'bg-brand text-white' : 'bg-soft text-sub')} onClick={() => setFilterCurWf(true)}>仅当前</button>
                </div>
              </div>
              <div className="divide-y divide-line/60 text-[12px] max-h-56 overflow-auto">
                {visibleLogs.map((l: any) => (
                  <div
                    key={l.run_id}
                    onClick={() => { setSelWf(l.workflow_key); setSelRun(l.run_id) }}
                    className={cn('py-2 px-2 rounded-lg cursor-pointer flex items-center justify-between gap-2', selRun === l.run_id ? 'bg-soft' : 'hover:bg-soft/40')}
                  >
                    <div className="min-w-0 truncate">
                      <b>{l.workflow_key}</b> · {fmtTime(l.started_at, true)}
                      {l.elapsed_sec > 0 && <span className="text-sub"> · {l.elapsed_sec}s</span>}
                      {l.error && <span className="text-risk"> · {l.error.slice(0, 60)}</span>}
                    </div>
                    <div className="flex items-center gap-2 shrink-0">
                      <span className="text-[11px] font-mono text-sub">{l.progress_pct ?? 0}%</span>
                      <Badge tone={l.status === 'success' ? 'ok' : l.status === 'failed' ? 'risk' : 'brand'}>{l.status}</Badge>
                    </div>
                  </div>
                ))}
              </div>
            </div>

            {runDetail && (
              <div className="rounded-xl bg-[#131524] text-[#e2e4f0] p-3 text-[12px] font-mono max-h-56 overflow-auto space-y-1">
                {runDetail.log?.map((x: any, i: number) => (
                  <div key={i} className={x.level === 'error' ? 'text-rose-400' : x.level === 'warn' ? 'text-amber-300' : ''}>
                    [{x.t?.slice(11, 19)}] {x.level}: {x.msg}
                  </div>
                ))}
              </div>
            )}
          </Card>
        )}
      </div>
    </div>
  )
}
