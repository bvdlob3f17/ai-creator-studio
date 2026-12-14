import { useRef, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import {
  Database, Plus, Upload, Search, Trash2, FileText, Image as ImageIcon,
  Video, Download, Bot, Headphones, Layers, Sparkles, CheckCircle2, ArrowRight,
} from 'lucide-react'
import { api } from '../../services/api'
import { useUI } from '../../stores/ui'
import { Badge, Card, ConfirmModal, Empty, Loading, Spinner, Tabs, cn } from '../../components/ui'

export default function KnowledgeBasePage() {
  const qc = useQueryClient()
  const { toast } = useUI()
  const fileRef = useRef<HTMLInputElement>(null)

  const { data: kbRes, isLoading, refetch: refetchBases } = useQuery({
    queryKey: ['kb-bases'],
    queryFn: () => api.get('/api/knowledge/bases'),
  })
  const bases: any[] = kbRes?.items || []
  const [selectedId, setSelectedId] = useState<number | null>(null)
  const activeKb = bases.find((b) => b.id === selectedId) || bases[0] || null
  const kbId = activeKb?.id || null

  const [tab, setTab] = useState<'ingest' | 'chunks' | 'search' | 'finetune'>('ingest')
  const [newName, setNewName] = useState('')
  const [newDesc, setNewDesc] = useState('')
  const [creating, setCreating] = useState(false)
  const [delKbId, setDelKbId] = useState<number | null>(null)

  const [docTitle, setDocTitle] = useState('')
  const [docText, setDocText] = useState('')
  const [docUrl, setDocUrl] = useState('')
  const [ingesting, setIngesting] = useState(false)
  const [lastEtl, setLastEtl] = useState<any>(null)

  const [searchQ, setSearchQ] = useState('')
  const [searchModality, setSearchModality] = useState('all')
  const [searchHits, setSearchHits] = useState<any[]>([])
  const [searching, setSearching] = useState(false)

  const [sftFormat, setSftFormat] = useState<'alpaca' | 'sharegpt' | 'multimodal_llava'>('alpaca')
  const [sftRes, setSftRes] = useState<any>(null)
  const [sftLoading, setSftLoading] = useState(false)

  const { data: docsRes, refetch: refetchDocs } = useQuery({
    queryKey: ['kb-docs', kbId],
    queryFn: () => api.get(`/api/knowledge/bases/${kbId}/documents`),
    enabled: !!kbId,
  })

  const { data: chunksRes, refetch: refetchChunks } = useQuery({
    queryKey: ['kb-chunks', kbId],
    queryFn: () => api.get(`/api/knowledge/bases/${kbId}/chunks`),
    enabled: !!kbId && tab === 'chunks',
  })

  const createKb = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!newName.trim()) return
    setCreating(true)
    try {
      const kb = await api.post('/api/knowledge/bases', { name: newName.trim(), description: newDesc.trim() })
      setNewName('')
      setNewDesc('')
      setSelectedId(kb.id)
      await refetchBases()
      toast(`知识库「${kb.name}」已创建`, 'ok')
    } finally {
      setCreating(false)
    }
  }

  const toggleKbAttach = async (kb: any, field: 'attach_to_agent' | 'attach_to_cs') => {
    await api.patch(`/api/knowledge/bases/${kb.id}`, { [field]: !kb[field] })
    refetchBases()
    toast('知识库挂载配置已更新', 'ok')
  }

  const submitTextOrUrl = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!kbId || (!docText.trim() && !docUrl.trim())) return
    setIngesting(true)
    try {
      const res = await api.post(`/api/knowledge/bases/${kbId}/ingest/text`, {
        title: docTitle.trim(),
        text: docText.trim(),
        url: docUrl.trim(),
      })
      setLastEtl(res)
      setDocTitle('')
      setDocText('')
      setDocUrl('')
      refetchDocs()
      refetchBases()
      toast(res.status === 'dedup_skipped' ? '检测到重复内容，已自动去重跳过' : `ETL 完成：入库 ${res.chunks_added} 个向量分块`, 'ok')
    } catch (ex: any) {
      toast(ex.message || '导入失败', 'err')
    } finally {
      setIngesting(false)
    }
  }

  const onFileUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const f = e.target.files?.[0]
    if (!f || !kbId) return
    setIngesting(true)
    try {
      const fd = new FormData()
      fd.append('file', f)
      const res = await fetch(`/api/knowledge/bases/${kbId}/ingest/file`, {
        method: 'POST',
        credentials: 'include',
        body: fd,
      })
      const j = await res.json()
      if (!res.ok) throw new Error(j.detail || '导入失败')
      setLastEtl(j)
      refetchDocs()
      refetchBases()
      toast(j.status === 'dedup_skipped' ? '重复文件已去重跳过' : `多模态 ETL 完成：入库 ${j.chunks_added} 个分块`, 'ok')
    } catch (ex: any) {
      toast(ex.message || '文件处理失败', 'err')
    } finally {
      setIngesting(false)
      e.target.value = ''
    }
  }

  const runSearch = async (e?: React.FormEvent) => {
    e?.preventDefault()
    if (!kbId || !searchQ.trim()) return
    setSearching(true)
    try {
      const res = await api.post('/api/knowledge/search', {
        query: searchQ.trim(),
        kb_ids: [kbId],
        top_k: 6,
        modality: searchModality === 'all' ? '' : searchModality,
      })
      setSearchHits(res.items || [])
    } finally {
      setSearching(false)
    }
  }

  const generateFinetune = async (download = false) => {
    if (!kbId) return
    setSftLoading(true)
    try {
      if (download) {
        const res = await fetch(`/api/knowledge/bases/${kbId}/export-finetune`, {
          method: 'POST',
          credentials: 'include',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ format: sftFormat, download: true }),
        })
        const blob = await res.blob()
        const url = URL.createObjectURL(blob)
        const a = document.createElement('a')
        a.href = url
        a.download = `kb_${kbId}_${sftFormat}.jsonl`
        a.click()
        URL.revokeObjectURL(url)
        toast('已导出微调训练 JSONL 文件', 'ok')
      } else {
        const res = await api.post(`/api/knowledge/bases/${kbId}/export-finetune`, { format: sftFormat, download: false })
        setSftRes(res)
      }
    } finally {
      setSftLoading(false)
    }
  }

  const docs: any[] = docsRes?.items || []
  const chunks: any[] = chunksRes?.items || []

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-[20px] font-bold tracking-tight flex items-center gap-2">
            <Database className="w-5 h-5 text-brand" />多模态 RAG 知识库与微调数据工坊
          </h1>
          <p className="text-[12.5px] text-sub mt-0.5">
            多模态导入（文本 / PDF / 图片 OCR / 视频抽帧+口播 / 网页）→ 清洗 → 去重 → 切分 → Metadata → 向量库；双出口服务 RAG 与模型微调
          </p>
        </div>
      </div>

      <div className="grid grid-cols-1 xl:grid-cols-12 gap-4">
        {/* Left: KB List & Create */}
        <Card className="xl:col-span-3 p-3.5 space-y-3 h-fit">
          <form onSubmit={createKb} className="space-y-2 pb-3 border-b border-line/70">
            <div className="text-[12px] font-semibold text-ink">新建知识库</div>
            <input
              data-testid="kb-new-name"
              className="input !h-8 text-[12px]"
              value={newName}
              onChange={(e) => setNewName(e.target.value)}
              placeholder="知识库名称（如：产品售后知识库）"
            />
            <input
              className="input !h-8 text-[12px]"
              value={newDesc}
              onChange={(e) => setNewDesc(e.target.value)}
              placeholder="用途描述（可选）"
            />
            <button type="submit" data-testid="kb-create-btn" disabled={creating || !newName.trim()} className="btn-primary w-full !h-8 text-[12px]">
              {creating ? <Spinner className="w-3.5 h-3.5" /> : <><Plus className="w-3.5 h-3.5" />创建知识库</>}
            </button>
          </form>

          <div className="text-[11px] font-semibold text-sub">已有知识库（{bases.length}）</div>
          {isLoading ? <Loading /> : bases.length === 0 ? (
            <div className="text-[12px] text-sub py-4 text-center">暂无知识库，请先在上方创建</div>
          ) : (
            <div className="space-y-1.5">
              {bases.map((kb) => (
                <div
                  key={kb.id}
                  onClick={() => setSelectedId(kb.id)}
                  className={cn(
                    'p-2.5 rounded-xl border cursor-pointer transition space-y-1.5',
                    kbId === kb.id ? 'bg-brand-50/80 border-brand/40 dark:bg-brand/20' : 'border-line/70 hover:bg-soft/60'
                  )}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold text-[13px] truncate">{kb.name}</span>
                    <button
                      type="button"
                      onClick={(e) => { e.stopPropagation(); setDelKbId(kb.id) }}
                      className="text-sub hover:text-risk p-0.5"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  </div>
                  <div className="flex items-center gap-2 text-[11px] text-sub">
                    <span>{kb.doc_count} 文档</span>
                    <span>·</span>
                    <span>{kb.chunk_count} 向量块</span>
                  </div>
                  <div className="flex items-center gap-1.5 text-[10.5px]" onClick={(e) => e.stopPropagation()}>
                    <button
                      type="button"
                      onClick={() => toggleKbAttach(kb, 'attach_to_agent')}
                      className={cn('px-1.5 py-0.5 rounded border inline-flex items-center gap-1', kb.attach_to_agent ? 'border-brand/40 text-brand bg-card' : 'border-line text-sub')}
                    >
                      <Bot className="w-2.5 h-2.5" />智能体
                    </button>
                    <button
                      type="button"
                      onClick={() => toggleKbAttach(kb, 'attach_to_cs')}
                      className={cn('px-1.5 py-0.5 rounded border inline-flex items-center gap-1', kb.attach_to_cs ? 'border-emerald-500/40 text-emerald-600 dark:text-emerald-300 bg-card' : 'border-line text-sub')}
                    >
                      <Headphones className="w-2.5 h-2.5" />智能客服
                    </button>
                  </div>
                </div>
              ))}
            </div>
          )}
        </Card>

        {/* Right: 4-Tab Workbench */}
        <Card className="xl:col-span-9 p-4 space-y-4">
          {!activeKb ? (
            <Empty icon={<Database className="w-6 h-6" />} title="请先创建或选择一个知识库" desc="支持导入图片、视频、PDF 与文本，构建多模态 RAG 知识库与微调训练集。" />
          ) : (
            <>
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line pb-3">
                <div>
                  <div className="font-bold text-[15px] flex items-center gap-2">
                    {activeKb.name}
                    <Badge tone="brand">{activeKb.embedding_model}</Badge>
                  </div>
                  <div className="text-[11.5px] text-sub mt-0.5">
                    分块 {activeKb.chunk_size} 字 / 重叠 {activeKb.chunk_overlap} 字 · 当前 {activeKb.doc_count} 篇文档 · {activeKb.chunk_count} 个向量分块
                  </div>
                </div>
                <Tabs
                  tabs={[
                    { key: 'ingest', label: '多模态导入与 ETL' },
                    { key: 'chunks', label: '分块与向量' },
                    { key: 'search', label: 'RAG 混合检索' },
                    { key: 'finetune', label: '微调数据集 (SFT)' },
                  ]}
                  value={tab}
                  onChange={(k) => { setTab(k as any); if (k === 'finetune') generateFinetune(false) }}
                />
              </div>

              {tab === 'ingest' && (
                <div className="space-y-4">
                  {/* Visual 6-Stage ETL Pipeline */}
                  <div className="rounded-xl bg-soft/60 border border-line/80 p-3 flex flex-wrap items-center justify-between gap-2 text-[11.5px]">
                    {['1.多模态解析', '2.文本清洗', '3.文档/分块去重', '4.智能切分', '5.Metadata提取', '6.384维向量入库'].map((st, idx) => (
                      <div key={st} className="flex items-center gap-1.5 font-medium text-ink">
                        <span className="px-2 py-1 rounded-lg bg-card border border-line/80">{st}</span>
                        {idx < 5 && <ArrowRight className="w-3 h-3 text-sub" />}
                      </div>
                    ))}
                  </div>

                  {lastEtl && (
                    <div className="rounded-xl border border-emerald-500/35 bg-emerald-500/10 p-3 text-[12px] flex flex-wrap items-center gap-4">
                      <span className="font-semibold text-emerald-700 dark:text-emerald-300 flex items-center gap-1.5">
                        <CheckCircle2 className="w-4 h-4" />最近入库：《{lastEtl.title}》
                      </span>
                      <span>原始 {lastEtl.pipeline_stats?.raw_chars || 0} 字 → 清洗 {lastEtl.pipeline_stats?.cleaned_chars || 0} 字</span>
                      <span>去重剔除 {lastEtl.pipeline_stats?.dedup_removed || 0} 块</span>
                      <span>入库 {lastEtl.chunks_added || 0} 个向量分块</span>
                    </div>
                  )}

                  <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
                    <form onSubmit={submitTextOrUrl} className="space-y-2.5 rounded-2xl border border-line p-3.5">
                      <div className="font-semibold text-[13px] flex items-center gap-1.5"><FileText className="w-4 h-4 text-brand" />文本 / 网页 URL 导入</div>
                      <input
                        data-testid="kb-ingest-title"
                        className="input !h-8 text-[12px]"
                        value={docTitle}
                        onChange={(e) => setDocTitle(e.target.value)}
                        placeholder="文档标题（可选，留空自动提取）"
                      />
                      <input
                        className="input !h-8 text-[12px]"
                        value={docUrl}
                        onChange={(e) => setDocUrl(e.target.value)}
                        placeholder="或输入网页 URL（https://... 自动抓取正文）"
                      />
                      <textarea
                        data-testid="kb-ingest-text"
                        className="textarea h-28 text-[12px]"
                        value={docText}
                        onChange={(e) => setDocText(e.target.value)}
                        placeholder="粘贴商品手册、FAQ、规则文档或 Markdown 内容…"
                      />
                      <button type="submit" data-testid="kb-ingest-submit" disabled={ingesting || (!docText.trim() && !docUrl.trim())} className="btn-primary w-full !h-9 text-[12px]">
                        {ingesting ? <Spinner className="w-4 h-4" /> : '执行清洗切分并向量入库'}
                      </button>
                    </form>

                    <div className="space-y-3 rounded-2xl border border-dashed border-brand/40 bg-soft/30 p-4 flex flex-col justify-center items-center text-center">
                      <input ref={fileRef} type="file" accept=".txt,.md,.pdf,.png,.jpg,.jpeg,.webp,.mp4,.mov,.mkv" className="hidden" onChange={onFileUpload} />
                      <div className="w-12 h-12 rounded-2xl bg-brand/10 text-brand grid place-items-center">
                        <Upload className="w-6 h-6" />
                      </div>
                      <div className="space-y-1">
                        <div className="font-semibold text-[13.5px]">多模态文件上传</div>
                        <div className="text-[11.5px] text-sub max-w-xs">
                          支持 <b>PDF / TXT / MD</b>、<b>PNG / JPG</b>（自动 RapidOCR 识别）、<b>MP4 / MOV</b>（FFmpeg 抽帧 + Whisper 口播转写）
                        </div>
                      </div>
                      <button type="button" data-testid="kb-upload-btn" disabled={ingesting} onClick={() => fileRef.current?.click()} className="btn-soft">
                        {ingesting ? <Spinner className="w-4 h-4" /> : '选择多模态文件并入库'}
                      </button>
                    </div>
                  </div>

                  {/* Document List */}
                  <div className="space-y-2">
                    <div className="font-semibold text-[13px]">已入库文档（{docs.length}）</div>
                    {docs.length === 0 ? (
                      <div className="text-[12px] text-sub py-6 text-center border border-line rounded-xl">暂无文档，请通过上方表单或文件上传导入数据</div>
                    ) : (
                      <div className="space-y-2">
                        {docs.map((d) => (
                          <div key={d.id} className="rounded-xl border border-line p-3 flex items-start justify-between gap-3">
                            <div className="flex items-start gap-3 min-w-0">
                              {d.modality === 'image' && d.media_url ? (
                                <img src={d.media_url} className="w-14 h-14 rounded-lg object-cover border border-line shrink-0" alt="" />
                              ) : d.modality === 'video' ? (
                                <div className="w-14 h-14 rounded-lg bg-slate-900 text-white grid place-items-center shrink-0 overflow-hidden relative">
                                  {d.thumb_url ? <img src={d.thumb_url} className="w-full h-full object-cover opacity-80" alt="" /> : <Video className="w-5 h-5" />}
                                </div>
                              ) : (
                                <div className="w-10 h-10 rounded-lg bg-soft text-brand grid place-items-center shrink-0"><FileText className="w-5 h-5" /></div>
                              )}
                              <div className="min-w-0 space-y-1">
                                <div className="font-semibold text-[13px] flex items-center gap-2">
                                  <span className="truncate">{d.title}</span>
                                  <Badge tone={d.modality === 'video' ? 'blue' : d.modality === 'image' ? 'ok' : 'gray'}>{d.modality}</Badge>
                                </div>
                                <div className="text-[11.5px] text-sub line-clamp-2">{d.cleaned_preview}</div>
                                {d.metadata?.keywords?.length > 0 && (
                                  <div className="flex flex-wrap gap-1">
                                    {d.metadata.keywords.slice(0, 5).map((kw: string) => (
                                      <span key={kw} className="text-[10px] px-1.5 py-0.5 rounded bg-soft text-sub">{kw}</span>
                                    ))}
                                  </div>
                                )}
                              </div>
                            </div>
                            <button
                              type="button"
                              onClick={async () => { await api.del(`/api/knowledge/documents/${d.id}?confirm=true`); refetchDocs(); refetchBases(); toast('已删除文档', 'ok') }}
                              className="icon-btn !w-7 !h-7 hover:!text-risk shrink-0"
                            >
                              <Trash2 className="w-3.5 h-3.5" />
                            </button>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                </div>
              )}

              {tab === 'chunks' && (
                <div className="space-y-2.5 max-h-[540px] overflow-y-auto">
                  {chunks.length === 0 ? (
                    <Empty icon={<Layers className="w-5 h-5" />} title="暂无向量分块" desc="请先在「多模态导入与 ETL」导入数据。" />
                  ) : chunks.map((c) => (
                    <div key={c.id} className="rounded-xl border border-line p-3 space-y-1.5 text-[12px]">
                      <div className="flex items-center justify-between text-[11px] text-sub">
                        <span className="flex items-center gap-2">
                          <Badge tone="brand">Chunk #{c.chunk_index}</Badge>
                          <Badge tone="gray">{c.modality}</Badge>
                          <span>{c.embedding_dim} 维向量</span>
                          <span>{c.token_count} 字符</span>
                        </span>
                        {c.timestamp_label && <span>时间轴 {c.timestamp_label}</span>}
                      </div>
                      <div className="text-ink leading-relaxed whitespace-pre-wrap">{c.content}</div>
                    </div>
                  ))}
                </div>
              )}

              {tab === 'search' && (
                <div className="space-y-3">
                  <form onSubmit={runSearch} className="flex flex-wrap gap-2">
                    <div className="relative flex-1 min-w-[220px]">
                      <Search className="w-4 h-4 absolute left-3 top-1/2 -translate-y-1/2 text-sub" />
                      <input
                        data-testid="kb-search-input"
                        className="input !pl-9"
                        value={searchQ}
                        onChange={(e) => setSearchQ(e.target.value)}
                        placeholder="输入自然语言问题测试向量 + BM25 RRF 混合召回…"
                      />
                    </div>
                    <select className="input !w-28" value={searchModality} onChange={(e) => setSearchModality(e.target.value)}>
                      <option value="all">全部模态</option>
                      <option value="text">文本</option>
                      <option value="image">图片</option>
                      <option value="video">视频</option>
                    </select>
                    <button type="submit" data-testid="kb-search-btn" disabled={searching} className="btn-primary">
                      {searching ? <Spinner className="w-4 h-4" /> : '检索测试'}
                    </button>
                  </form>

                  <div className="space-y-2.5">
                    {searchHits.map((h, i) => (
                      <div key={h.chunk_id} className="rounded-xl border border-line p-3 space-y-1.5">
                        <div className="flex items-center justify-between text-[11.5px]">
                          <span className="font-semibold text-ink flex items-center gap-2">
                            <Badge tone="brand">Top {i + 1}</Badge>
                            <span>《{h.doc_title}》</span>
                            <Badge tone="gray">{h.modality}</Badge>
                          </span>
                          <span className="text-emerald-600 dark:text-emerald-400 font-medium">
                            综合置信度 {(h.score * 100).toFixed(1)}%（向量 {h.vector_score} / 词法 {h.lexical_score}）
                          </span>
                        </div>
                        <div className="text-[12.5px] text-ink leading-relaxed">{h.content}</div>
                        {h.media_url && h.modality === 'image' && (
                          <img src={h.media_url} className="w-36 rounded-lg border border-line mt-1" alt="" />
                        )}
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {tab === 'finetune' && (
                <div className="space-y-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2 text-[12.5px]">
                      <Sparkles className="w-4 h-4 text-brand" />
                      <span>微调训练格式：</span>
                      <select className="input !h-8 !w-44" value={sftFormat} onChange={(e) => setSftFormat(e.target.value as any)}>
                        <option value="alpaca">Alpaca (LLaMA-Factory)</option>
                        <option value="sharegpt">ShareGPT 多轮对话</option>
                        <option value="multimodal_llava">Multimodal LLaVA</option>
                      </select>
                      <button type="button" onClick={() => generateFinetune(false)} className="btn-outline !h-8 text-[12px]">
                        {sftLoading ? <Spinner className="w-3.5 h-3.5" /> : '刷新预览'}
                      </button>
                    </div>
                    <button type="button" data-testid="kb-export-sft" onClick={() => generateFinetune(true)} className="btn-primary !h-8 text-[12px]">
                      <Download className="w-3.5 h-3.5" />导出 .jsonl 训练集
                    </button>
                  </div>
                  <div className="text-[11.5px] text-sub">
                    共可导出 <b>{sftRes?.count || 0}</b> 条清洗去重后的高质量 SFT 微调样本（预览前 5 条）：
                  </div>
                  <pre className="text-[11.5px] bg-soft/60 border border-line rounded-xl p-3 max-h-[380px] overflow-auto whitespace-pre-wrap font-mono">
                    {sftRes ? JSON.stringify(sftRes.preview, null, 2) : '点击刷新预览生成样本…'}
                  </pre>
                </div>
              )}
            </>
          )}
        </Card>
      </div>

      <ConfirmModal
        open={!!delKbId}
        onClose={() => setDelKbId(null)}
        title="删除知识库"
        danger
        confirmText="确认删除"
        onConfirm={async () => {
          await api.del(`/api/knowledge/bases/${delKbId}?confirm=true`)
          if (selectedId === delKbId) setSelectedId(null)
          setDelKbId(null)
          qc.invalidateQueries({ queryKey: ['kb-bases'] })
          toast('已删除知识库', 'ok')
        }}
      >
        确定删除该知识库及其全部向量分块和文档吗？
      </ConfirmModal>
    </div>
  )
}
