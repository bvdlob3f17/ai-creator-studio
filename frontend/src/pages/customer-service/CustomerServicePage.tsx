import { useRef, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import {
  Headphones, Send, Upload, Plus, Globe2, Award, Play, CheckCircle2,
  AlertTriangle, Copy, Database, Video, Image as ImageIcon, UserCheck, MessageSquare,
} from 'lucide-react'
import { api, relTime } from '../../services/api'
import { useUI } from '../../stores/ui'
import { Badge, Card, Empty, Loading, Spinner, Tabs, cn } from '../../components/ui'

const PLATFORM_LABELS: Record<string, string> = {
  web_sandbox: '本地模拟台',
  xiaohongshu: '小红书',
  douyin: '抖音',
  xianyu: '闲鱼',
  wechat: '公众号',
  webhook: 'Webhook',
}

export default function CustomerServicePage() {
  const qc = useQueryClient()
  const { toast } = useUI()
  const fileRef = useRef<HTMLInputElement>(null)

  const [tab, setTab] = useState<'desk' | 'channels' | 'eval'>('desk')
  const [selectedCid, setSelectedCid] = useState<number | null>(null)
  const [platformFilter, setPlatformFilter] = useState('all')
  const [input, setInput] = useState('')
  const [pendingAttachments, setPendingAttachments] = useState<{ url: string; filename: string }[]>([])
  const [sending, setSending] = useState(false)
  const [runningEval, setRunningEval] = useState(false)

  const { data: convRes, refetch: refetchConvs } = useQuery({
    queryKey: ['cs-convs', platformFilter],
    queryFn: () => api.get(`/api/cs/conversations?platform=${platformFilter}`),
  })
  const convs: any[] = convRes?.items || []
  const activeConv = convs.find((c) => c.id === selectedCid) || convs[0] || null
  const cid = activeConv?.id || null

  const { data: msgRes, refetch: refetchMsgs } = useQuery({
    queryKey: ['cs-msgs', cid],
    queryFn: () => api.get(`/api/cs/conversations/${cid}/messages`),
    enabled: !!cid,
  })

  const { data: kbRes } = useQuery({
    queryKey: ['kb-bases'],
    queryFn: () => api.get('/api/knowledge/bases'),
  })

  const { data: chanRes, refetch: refetchChans } = useQuery({
    queryKey: ['cs-channels'],
    queryFn: () => api.get('/api/cs/channels'),
    enabled: tab === 'channels',
  })

  const { data: evalRes, refetch: refetchEval } = useQuery({
    queryKey: ['cs-eval-runs'],
    queryFn: () => api.get('/api/cs/eval/runs'),
    enabled: tab === 'eval',
  })

  const createConv = async () => {
    const c = await api.post('/api/cs/conversations', { platform: 'web_sandbox', customer_name: `访客 #${convs.length + 1}` })
    setSelectedCid(c.id)
    refetchConvs()
  }

  const toggleConvKb = async (kbId: number) => {
    if (!activeConv) return
    const cur: number[] = activeConv.kb_ids || []
    const next = cur.includes(kbId) ? cur.filter((x) => x !== kbId) : [...cur, kbId]
    await api.patch(`/api/cs/conversations/${activeConv.id}`, { kb_ids: next })
    refetchConvs()
    toast('会话关联知识库已更新', 'ok')
  }

  const onUploadAttachment = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const f = e.target.files?.[0]
    if (!f) return
    const fd = new FormData()
    fd.append('file', f)
    const r = await fetch('/api/cs/upload-media', { method: 'POST', credentials: 'include', body: fd })
    const j = await r.json()
    if (r.ok && j.url) {
      setPendingAttachments((p) => [...p, { url: j.url, filename: f.name }])
      toast(`已附加客户媒体：${f.name}`, 'ok')
    } else {
      toast('媒体上传失败', 'err')
    }
    e.target.value = ''
  }

  const sendMsg = async (e?: React.FormEvent) => {
    e?.preventDefault()
    if ((!input.trim() && pendingAttachments.length === 0) || sending) return
    setSending(true)
    try {
      const res = await api.post('/api/cs/chat', {
        message: input.trim(),
        conversation_id: cid,
        platform: activeConv?.platform || 'web_sandbox',
        kb_ids: activeConv?.kb_ids || [],
        attachment_urls: pendingAttachments.map((a) => a.url),
        use_llm: true,
      })
      setInput('')
      setPendingAttachments([])
      setSelectedCid(res.conversation_id)
      await refetchConvs()
      await refetchMsgs()
    } catch (ex: any) {
      toast(ex.message || '发送失败', 'err')
    } finally {
      setSending(false)
    }
  }

  const runBenchmark = async () => {
    setRunningEval(true)
    try {
      const res = await api.post('/api/cs/eval/run', {})
      await refetchEval()
      qc.invalidateQueries({ queryKey: ['kb-bases'] })
      toast(`多模态评测完成：综合得分 ${res.overall_score} 分`, 'ok')
    } catch (ex: any) {
      toast(ex.message || '评测执行失败', 'err')
    } finally {
      setRunningEval(false)
    }
  }

  const msgs: any[] = msgRes?.items || []
  const kbs: any[] = kbRes?.items || []
  const chans: any[] = chanRes?.items || []
  const evalRuns: any[] = evalRes?.items || []
  const latestEval = evalRuns[0] || null

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-[20px] font-bold tracking-tight flex items-center gap-2">
            <Headphones className="w-5 h-5 text-brand" />全渠道多模态智能客服中心
          </h1>
          <p className="text-[12.5px] text-sub mt-0.5">
            接入企业知识库 RAG 与大模型，支持客户图片/视频识别与图文视频卡片回复，可扩展小红书、抖音、闲鱼、公众号与 Webhook
          </p>
        </div>
        <Tabs
          tabs={[
            { key: 'desk', label: '多模态客服工作台' },
            { key: 'channels', label: '多平台渠道接入' },
            { key: 'eval', label: '多模态评测中心' },
          ]}
          value={tab}
          onChange={(k) => setTab(k as any)}
        />
      </div>

      {/* TAB 1: MULTIMODAL WORKBENCH */}
      {tab === 'desk' && (
        <div className="grid grid-cols-1 xl:grid-cols-12 gap-4 h-[calc(100vh-185px)] min-h-[560px]">
          {/* Left: Conversations */}
          <Card className="xl:col-span-3 p-3 flex flex-col overflow-hidden">
            <button data-testid="cs-new-conv" className="btn-primary w-full !h-9 mb-2.5" onClick={createConv}>
              <Plus className="w-4 h-4" />新建客服测试会话
            </button>
            <select className="input !h-8 text-[12px] mb-2.5" value={platformFilter} onChange={(e) => setPlatformFilter(e.target.value)}>
              <option value="all">全部接入平台</option>
              {Object.entries(PLATFORM_LABELS).map(([k, v]) => (
                <option key={k} value={k}>{v}</option>
              ))}
            </select>
            <div className="flex-1 overflow-y-auto space-y-1.5">
              {convs.length === 0 ? (
                <div className="text-[12px] text-sub text-center py-6">暂无会话，点击上方新建或直接发消息</div>
              ) : convs.map((c) => (
                <div
                  key={c.id}
                  onClick={() => setSelectedCid(c.id)}
                  className={cn(
                    'p-2.5 rounded-xl border cursor-pointer transition space-y-1',
                    cid === c.id ? 'bg-brand-50/80 border-brand/40 dark:bg-brand/20' : 'border-line/70 hover:bg-soft/60'
                  )}
                >
                  <div className="flex items-center justify-between gap-1.5">
                    <span className="font-semibold text-[12.5px] truncate">{c.customer_name}</span>
                    <Badge tone={c.status === 'handoff_human' ? 'warn' : 'ok'}>
                      {c.status === 'handoff_human' ? '转人工' : 'AI托管'}
                    </Badge>
                  </div>
                  <div className="text-[11px] text-sub truncate">{c.last_message || '新会话'}</div>
                  <div className="flex items-center justify-between text-[10px] text-sub">
                    <span>{PLATFORM_LABELS[c.platform] || c.platform}</span>
                    <span>{relTime(c.updated_at)}</span>
                  </div>
                </div>
              ))}
            </div>
          </Card>

          {/* Center: Multimodal Chat */}
          <Card className="xl:col-span-6 flex flex-col overflow-hidden">
            <div className="px-4 py-2.5 border-b border-line flex items-center justify-between text-[12.5px]">
              <div className="flex items-center gap-2 font-semibold">
                <MessageSquare className="w-4 h-4 text-brand" />
                <span>{activeConv?.customer_name || '多模态客服模拟窗口'}</span>
                {activeConv && <Badge tone="blue">{PLATFORM_LABELS[activeConv.platform] || activeConv.platform}</Badge>}
              </div>
              {activeConv?.status === 'handoff_human' && (
                <Badge tone="warn"><UserCheck className="w-3 h-3" />已触发人工接管</Badge>
              )}
            </div>

            <div className="flex-1 overflow-y-auto p-4 space-y-3.5">
              {msgs.length === 0 ? (
                <Empty
                  icon={<Headphones className="w-6 h-6" />}
                  title="多模态智能客服已就绪"
                  desc="在下方输入客户问题，或上传商品截图 / 故障视频。智能客服将结合知识库 RAG 给出文本、图片或视频卡片回复。"
                />
              ) : msgs.map((m) => (
                <div key={m.id} className={cn('flex flex-col', m.role === 'customer' ? 'items-end' : 'items-start')}>
                  <div
                    className={cn(
                      'max-w-[88%] rounded-2xl px-3.5 py-2.5 text-[13px] space-y-2',
                      m.role === 'customer'
                        ? 'bg-brand text-white rounded-br-sm'
                        : 'bg-soft/75 border border-line text-ink rounded-bl-sm'
                    )}
                  >
                    <div className="whitespace-pre-wrap leading-relaxed">{m.content}</div>

                    {/* Multimodal Cards */}
                    {m.media_urls?.length > 0 && (
                      <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 pt-1">
                        {m.media_urls.map((mc: any, idx: number) => (
                          <div key={idx} className="rounded-xl border border-line bg-card p-1.5 space-y-1 text-ink">
                            {mc.type === 'video' ? (
                              <video src={mc.url} controls className="w-full rounded-lg max-h-40 bg-black" />
                            ) : (
                              <img src={mc.url} className="w-full rounded-lg max-h-40 object-cover" alt="" />
                            )}
                            {mc.caption && <div className="text-[10.5px] text-sub truncate px-1">{mc.caption}</div>}
                          </div>
                        ))}
                      </div>
                    )}

                    {/* Citations & Confidence */}
                    {m.role === 'assistant' && (
                      <div className="pt-1 border-t border-line/60 flex flex-wrap items-center gap-2 text-[10.5px] text-sub">
                        <span>置信度 {(m.confidence * 100).toFixed(1)}%</span>
                        {m.latency_ms > 0 && <span>· {m.latency_ms}ms</span>}
                        {m.handoff_triggered && <Badge tone="warn">建议转人工</Badge>}
                        {m.citations?.slice(0, 2).map((ct: any, ci: number) => (
                          <span key={ci} className="px-1.5 py-0.5 rounded bg-card border border-line text-ink/80">
                            引用：《{ct.doc_title}》({ct.modality})
                          </span>
                        ))}
                      </div>
                    )}
                  </div>
                </div>
              ))}
            </div>

            <form onSubmit={sendMsg} className="p-3 border-t border-line space-y-2">
              {pendingAttachments.length > 0 && (
                <div className="flex flex-wrap gap-1.5 text-[11px]">
                  {pendingAttachments.map((a, i) => (
                    <span key={i} className="px-2 py-1 rounded-lg bg-brand-50 text-brand border border-brand/30 flex items-center gap-1">
                      <ImageIcon className="w-3 h-3" />{a.filename}
                    </span>
                  ))}
                </div>
              )}
              <div className="flex gap-2">
                <input ref={fileRef} type="file" accept=".png,.jpg,.jpeg,.webp,.mp4,.mov" className="hidden" onChange={onUploadAttachment} />
                <button type="button" onClick={() => fileRef.current?.click()} className="btn-outline h-10 px-3 shrink-0" title="上传客户图片或视频">
                  <Upload className="w-4 h-4" />
                </button>
                <input
                  data-testid="cs-chat-input"
                  className="input h-10 flex-1"
                  value={input}
                  onChange={(e) => setInput(e.target.value)}
                  placeholder="模拟客户提问（支持文本或先上传图片/视频）…"
                />
                <button type="submit" data-testid="cs-chat-send" disabled={sending} className="btn-primary h-10 px-4 shrink-0">
                  {sending ? <Spinner className="w-4 h-4" /> : <><Send className="w-4 h-4" />回复</>}
                </button>
              </div>
            </form>
          </Card>

          {/* Right: KB Binding */}
          <Card className="xl:col-span-3 p-3.5 space-y-3 overflow-y-auto">
            <div className="font-semibold text-[13px] flex items-center gap-1.5">
              <Database className="w-4 h-4 text-brand" />绑定检索知识库
            </div>
            <p className="text-[11.5px] text-sub leading-relaxed">
              勾选当前会话优先检索的知识库；未勾选时默认使用所有开启「智能客服」挂载的知识库。
            </p>
            <div className="space-y-1.5">
              {kbs.length === 0 ? (
                <div className="text-[12px] text-sub py-4">暂无知识库，请先前往「情报中心 → 知识库」创建。</div>
              ) : kbs.map((kb) => {
                const checked = (activeConv?.kb_ids || []).includes(kb.id)
                return (
                  <label key={kb.id} className="flex items-start gap-2 p-2.5 rounded-xl border border-line hover:bg-soft/50 cursor-pointer text-[12px]">
                    <input type="checkbox" checked={checked} onChange={() => toggleConvKb(kb.id)} className="mt-0.5 accent-brand" />
                    <div className="min-w-0">
                      <div className="font-medium truncate">{kb.name}</div>
                      <div className="text-[10.5px] text-sub">{kb.doc_count} 文档 · {kb.chunk_count} 分块</div>
                    </div>
                  </label>
                )
              })}
            </div>
          </Card>
        </div>
      )}

      {/* TAB 2: OMNICHANNEL ADAPTERS */}
      {tab === 'channels' && (
        <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">
          {chans.map((ch) => (
            <Card key={ch.platform} className="enterprise-card p-4 space-y-3">
              <div className="flex items-start justify-between gap-2">
                <div>
                  <div className="font-bold text-[14.5px] flex items-center gap-2">
                    <Globe2 className="w-4 h-4 text-brand" />{ch.name}
                  </div>
                  <div className="text-[11px] text-sub mt-0.5">平台标识：{ch.platform}</div>
                </div>
                <label className="inline-flex items-center gap-1.5 text-[12px] cursor-pointer">
                  <input
                    type="checkbox"
                    checked={ch.enabled}
                    onChange={async () => {
                      await api.patch(`/api/cs/channels/${ch.platform}`, { enabled: !ch.enabled })
                      refetchChans()
                      toast('渠道状态已更新', 'ok')
                    }}
                    className="accent-brand"
                  />
                  <span>{ch.enabled ? '已启用' : '已停用'}</span>
                </label>
              </div>

              <div className="rounded-xl bg-soft/60 p-2.5 space-y-1 text-[11px]">
                <div className="text-sub">标准入站 Webhook 回调地址：</div>
                <div className="flex items-center justify-between gap-2 font-mono text-ink">
                  <span className="truncate">{ch.webhook_url}</span>
                  <button
                    type="button"
                    onClick={() => { navigator.clipboard.writeText(`${window.location.origin}${ch.webhook_url}`); toast('已复制 Webhook 地址', 'ok') }}
                    className="text-brand hover:underline shrink-0 inline-flex items-center gap-1"
                  >
                    <Copy className="w-3 h-3" />复制
                  </button>
                </div>
              </div>

              <div className="flex items-center justify-between text-[12px]">
                <label className="flex items-center gap-1.5 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={ch.auto_reply}
                    onChange={async () => {
                      await api.patch(`/api/cs/channels/${ch.platform}`, { auto_reply: !ch.auto_reply })
                      refetchChans()
                    }}
                  />
                  <span>AI 自动回复</span>
                </label>
                <span className="text-sub">转人工阈值：{(ch.confidence_threshold * 100).toFixed(0)}%</span>
              </div>
            </Card>
          ))}
        </div>
      )}

      {/* TAB 3: MULTIMODAL EVALUATION BENCHMARK */}
      {tab === 'eval' && (
        <div className="space-y-4">
          <Card className="p-4 flex flex-wrap items-center justify-between gap-3">
            <div>
              <div className="font-bold text-[15px] flex items-center gap-2">
                <Award className="w-5 h-5 text-brand" />智能客服多模态自动化评测中心（12 用例基准）
              </div>
              <div className="text-[12px] text-sub mt-0.5">
                内置真实多模态评测集：4 篇文本政策 + 2 张中文海报 PNG（RapidOCR 识别）+ 1 个 FFmpeg 视频教程 MP4 + 2 条越界转人工防线测试
              </div>
            </div>
            <button data-testid="cs-run-eval" disabled={runningEval} onClick={runBenchmark} className="btn-primary">
              {runningEval ? <><Spinner className="w-4 h-4" />评测运行中…</> : <><Play className="w-4 h-4" />一键运行多模态评测</>}
            </button>
          </Card>

          {!latestEval ? (
            <Empty icon={<Award className="w-6 h-6" />} title="暂无评测报告" desc="点击右上角「一键运行多模态评测」，生成量化评估得分与逐题明细。" />
          ) : (
            <>
              <div className="grid grid-cols-2 md:grid-cols-3 xl:grid-cols-6 gap-3">
                {[
                  { label: '综合评测得分', val: `${latestEval.overall_score} 分`, tone: 'text-brand' },
                  { label: 'Recall@4 召回率', val: `${(latestEval.recall_at_k * 100).toFixed(1)}%`, tone: 'text-emerald-600' },
                  { label: 'MRR 排序均值', val: `${latestEval.mrr}`, tone: 'text-ink' },
                  { label: '多模态命中率', val: `${(latestEval.multimodal_hit_rate * 100).toFixed(1)}%`, tone: 'text-indigo-600' },
                  { label: '关键词准确率', val: `${(latestEval.keyword_accuracy * 100).toFixed(1)}%`, tone: 'text-sky-600' },
                  { label: '拒答转人工率', val: `${(latestEval.refusal_accuracy * 100).toFixed(1)}%`, tone: 'text-amber-600' },
                ].map((m) => (
                  <Card key={m.label} className="p-3.5">
                    <div className="text-[11.5px] text-sub">{m.label}</div>
                    <div className={cn('text-[22px] font-bold mt-1', m.tone)}>{m.val}</div>
                  </Card>
                ))}
              </div>

              <Card className="p-4 overflow-x-auto">
                <div className="flex items-center justify-between mb-3 text-[13px]">
                  <span className="font-semibold">逐用例评测明细（P50={latestEval.p50_ms}ms · P95={latestEval.p95_ms}ms）</span>
                  <span className="text-sub text-[12px]">共 {latestEval.total_cases} 条多模态用例</span>
                </div>
                <table className="w-full text-[12px]">
                  <thead>
                    <tr className="text-left text-sub border-b border-line">
                      <th className="py-2 pr-3">ID</th>
                      <th className="py-2 pr-3">模态</th>
                      <th className="py-2 pr-3">测试提问</th>
                      <th className="py-2 pr-3">命中排名</th>
                      <th className="py-2 pr-3">置信度</th>
                      <th className="py-2 pr-3">转人工</th>
                      <th className="py-2 pr-3">耗时</th>
                      <th className="py-2">结论</th>
                    </tr>
                  </thead>
                  <tbody>
                    {(latestEval.results || []).map((r: any) => (
                      <tr key={r.id} className="border-b border-line/50 last:border-0">
                        <td className="py-2 pr-3 font-mono font-semibold">{r.id}</td>
                        <td className="py-2 pr-3"><Badge tone={r.modality === 'video' ? 'blue' : r.modality === 'image' ? 'ok' : r.modality === 'boundary' ? 'warn' : 'gray'}>{r.modality}</Badge></td>
                        <td className="py-2 pr-3 max-w-md truncate">{r.query}</td>
                        <td className="py-2 pr-3">{r.hit_rank ? `#${r.hit_rank}` : '—'}</td>
                        <td className="py-2 pr-3">{(r.confidence * 100).toFixed(1)}%</td>
                        <td className="py-2 pr-3">{r.handoff_triggered ? '是' : '否'}</td>
                        <td className="py-2 pr-3">{r.latency_ms}ms</td>
                        <td className="py-2">
                          {r.passed ? (
                            <span className="inline-flex items-center gap-1 text-emerald-600 dark:text-emerald-400 font-medium"><CheckCircle2 className="w-3.5 h-3.5" />通过</span>
                          ) : (
                            <span className="inline-flex items-center gap-1 text-risk font-medium"><AlertTriangle className="w-3.5 h-3.5" />未通过</span>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </Card>
            </>
          )}
        </div>
      )}
    </div>
  )
}
