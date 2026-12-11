import { useEffect, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useNavigate } from 'react-router-dom'
import { Plus, Sparkles, Wand2, Copy, RotateCcw, Trash2, ArrowRight, Eye, FileText, Palette, Save } from 'lucide-react'
import { api } from '../../services/api'
import { useUI } from '../../stores/ui'
import { Badge, Card, Drawer, Empty, Loading, Modal, PageHeader, Spinner, Tabs, cn } from '../../components/ui'

export default function AssetsPage() {
  const nav = useNavigate()
  const qc = useQueryClient()
  const { toast } = useUI()

  const { data: articles = [], isLoading } = useQuery({ queryKey: ['articles'], queryFn: () => api.get('/api/articles') })
  const { data: templates = [], refetch: refetchTpl } = useQuery({ queryKey: ['templates'], queryFn: () => api.get('/api/settings/templates') })

  const [kindFilter, setKindFilter] = useState<'all' | 'writing' | 'visual'>('all')
  const [openTpl, setOpenTpl] = useState<any>(null)
  const [drawerTab, setDrawerTab] = useState<'use' | 'edit'>('use')
  const [previewSlide, setPreviewSlide] = useState<'cover' | 'inner'>('cover')
  const [previewNonce, setPreviewNonce] = useState(0)

  // Quick-use state
  const [topicInput, setTopicInput] = useState('')
  const [targetArticleId, setTargetArticleId] = useState<string>('')

  // Edit state
  const [eName, setEName] = useState('')
  const [eDesc, setEDesc] = useState('')
  const [eSkeleton, setESkeleton] = useState('')
  const [ePromptRules, setEPromptRules] = useState('')
  const [eHashtags, setEHashtags] = useState('')
  const [eImgPrompt, setEImgPrompt] = useState('')
  const [eTypoNotes, setETypoNotes] = useState('')
  const [optGoal, setOptGoal] = useState('')
  const [optChanges, setOptChanges] = useState<string[]>([])
  const [busy, setBusy] = useState('')

  // Create custom template modal
  const [createOpen, setCreateOpen] = useState(false)
  const [newTpl, setNewTpl] = useState({
    kind: 'writing' as 'writing' | 'visual',
    name: '',
    description: '',
    skeleton_body: '',
    prompt_rules: '',
  })

  useEffect(() => {
    if (!openTpl) return
    const c = openTpl.config || {}
    setEName(openTpl.name || '')
    setEDesc(openTpl.description || '')
    setESkeleton(c.skeleton_body || '')
    setEPromptRules(c.prompt_rules || '')
    setEHashtags((c.default_hashtags || []).join(' '))
    setEImgPrompt(c.image_prompt_template || '')
    setETypoNotes(c.typography_notes || '')
    setOptChanges([])
    setOptGoal('')
    setPreviewSlide('cover')
  }, [openTpl?.id])

  const filtered = templates.filter((t: any) => kindFilter === 'all' || t.kind === kindFilter)
  const withCovers = articles.filter((a: any) => a.cover)

  const useTemplate = async (useAi: boolean) => {
    if (!openTpl) return
    setBusy(useAi ? 'use-ai' : 'use-skel')
    try {
      const r = await api.post(`/api/settings/templates/${openTpl.id}/use`, {
        topic_input: topicInput,
        use_ai: useAi,
        article_id: openTpl.kind === 'visual' && targetArticleId ? Number(targetArticleId) : null,
      })
      qc.invalidateQueries({ queryKey: ['articles'] })
      toast(
        openTpl.kind === 'visual'
          ? '已套用视觉模板，正在前往图片工坊…'
          : r.mode === 'llm'
            ? '已按此模板生成初稿，正在进入创作中心…'
            : '已套用模板骨架，正在进入创作中心…',
        'ok'
      )
      setOpenTpl(null)
      nav(r.redirect)
    } catch (e: any) {
      toast(e.message, 'err')
    } finally {
      setBusy('')
    }
  }

  const saveTemplate = async () => {
    if (!openTpl) return
    setBusy('save')
    try {
      const cfgPatch: any = openTpl.kind === 'writing'
        ? {
            skeleton_body: eSkeleton,
            prompt_rules: ePromptRules,
            default_hashtags: eHashtags.split(/[\s,，#]+/).map((s) => s.trim()).filter(Boolean),
          }
        : {
            image_prompt_template: eImgPrompt,
            typography_notes: eTypoNotes,
          }
      const updated = await api.patch(`/api/settings/templates/${openTpl.id}`, {
        name: eName,
        description: eDesc,
        config: cfgPatch,
      })
      setOpenTpl(updated)
      setPreviewNonce((n) => n + 1)
      refetchTpl()
      toast('模板内容已保存', 'ok')
    } catch (e: any) {
      toast(e.message, 'err')
    } finally {
      setBusy('')
    }
  }

  const optimizeTemplate = async () => {
    if (!openTpl) return
    setBusy('opt')
    try {
      const r = await api.post(`/api/settings/templates/${openTpl.id}/optimize`, { goal: optGoal })
      setOpenTpl(r.template)
      setESkeleton(r.template?.config?.skeleton_body || '')
      setEPromptRules(r.template?.config?.prompt_rules || '')
      setEImgPrompt(r.template?.config?.image_prompt_template || '')
      setETypoNotes(r.template?.config?.typography_notes || '')
      setOptChanges(r.changes || [])
      setPreviewNonce((n) => n + 1)
      refetchTpl()
      toast('已完成模板去 AI 味与结构优化', 'ok')
    } catch (e: any) {
      toast(e.message, 'err')
    } finally {
      setBusy('')
    }
  }

  const resetTemplate = async () => {
    if (!openTpl) return
    setBusy('reset')
    try {
      const updated = await api.post(`/api/settings/templates/${openTpl.id}/reset`)
      setOpenTpl(updated)
      setESkeleton(updated.config?.skeleton_body || '')
      setEPromptRules(updated.config?.prompt_rules || '')
      setEImgPrompt(updated.config?.image_prompt_template || '')
      setETypoNotes(updated.config?.typography_notes || '')
      setOptChanges([])
      setPreviewNonce((n) => n + 1)
      refetchTpl()
      toast('已恢复默认模板内容', 'ok')
    } catch (e: any) {
      toast(e.message, 'err')
    } finally {
      setBusy('')
    }
  }

  const deleteTemplate = async () => {
    if (!openTpl || openTpl.is_builtin) return
    setBusy('del')
    try {
      await api.del(`/api/settings/templates/${openTpl.id}`)
      setOpenTpl(null)
      refetchTpl()
      toast('已删除自定义模板', 'ok')
    } catch (e: any) {
      toast(e.message, 'err')
    } finally {
      setBusy('')
    }
  }

  const createCustom = async () => {
    if (!newTpl.name.trim()) return
    setBusy('create')
    try {
      const cfg = newTpl.kind === 'writing'
        ? {
            ...(newTpl.skeleton_body.trim() ? { skeleton_body: newTpl.skeleton_body.trim() } : {}),
            ...(newTpl.prompt_rules.trim() ? { prompt_rules: newTpl.prompt_rules.trim() } : {}),
          }
        : {
            ...(newTpl.prompt_rules.trim() ? { image_prompt_template: newTpl.prompt_rules.trim() } : {}),
          }
      const created = await api.post('/api/settings/templates', {
        kind: newTpl.kind,
        name: newTpl.name.trim(),
        description: newTpl.description.trim() || '自定义模板',
        config: cfg,
      })
      setCreateOpen(false)
      setNewTpl({ kind: 'writing', name: '', description: '', skeleton_body: '', prompt_rules: '' })
      await refetchTpl()
      setOpenTpl(created)
      setDrawerTab('use')
      toast('已创建自定义模板', 'ok')
    } catch (e: any) {
      toast(e.message, 'err')
    } finally {
      setBusy('')
    }
  }

  if (isLoading) return <Loading />

  const wCount = templates.filter((t: any) => t.kind === 'writing').length
  const vCount = templates.filter((t: any) => t.kind === 'visual').length

  return (
    <div className="space-y-5">
      <PageHeader
        title="内容资产库"
        desc="可复用的图文封面、写作模板与视觉模板 — 点击任意模板查看内容、优化提示词或一键开始创作"
        actions={
          <button className="btn-primary" onClick={() => setCreateOpen(true)}>
            <Plus className="w-4 h-4" />新建自定义模板
          </button>
        }
      />

      <Card className="p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <div className="font-semibold text-[15px]">创作与视觉模板库（{templates.length}）</div>
            <div className="text-[12px] text-sub mt-0.5">点击任意模板卡片，即可查看完整模板骨架/实时排版预览，并直接用于新建作品</div>
          </div>
          <div className="flex items-center gap-1.5">
            {[
              ['all', `全部 (${templates.length})`],
              ['writing', `写作模板 (${wCount})`],
              ['visual', `视觉模板 (${vCount})`],
            ].map(([k, lbl]) => (
              <button
                key={k}
                onClick={() => setKindFilter(k as any)}
                className={cn(
                  'px-3 h-8 rounded-full text-[12px] font-medium transition',
                  kindFilter === k ? 'bg-brand text-white' : 'bg-soft text-sub hover:text-ink'
                )}
              >
                {lbl}
              </button>
            ))}
          </div>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
          {filtered.map((t: any) => {
            const cfg = t.config || {}
            const pal = cfg.palette || {}
            return (
              <button
                key={`${t.kind}-${t.id || t.key}`}
                type="button"
                onClick={() => { setOpenTpl(t); setDrawerTab('use'); setTopicInput('') }}
                className="text-left rounded-xl border border-line p-3.5 text-[13px] hover:border-brand hover:bg-soft/40 hover:shadow-sm transition flex flex-col justify-between gap-2.5 group"
              >
                <div className="space-y-1.5">
                  <div className="flex items-center justify-between gap-2">
                    <b className="group-hover:text-brand transition truncate">{t.name}</b>
                    <div className="flex items-center gap-1 shrink-0">
                      {cfg.customized && <Badge tone="ok">已优化</Badge>}
                      <Badge tone={t.kind === 'visual' ? 'brand' : 'coral'}>{t.kind === 'visual' ? '视觉模板' : '写作模板'}</Badge>
                    </div>
                  </div>
                  <div className="text-sub text-[12px] line-clamp-2">{t.description}</div>
                </div>

                {t.kind === 'writing' ? (
                  <div className="pt-2 border-t border-line/60 flex items-center justify-between text-[11px] text-sub">
                    <span>{cfg.word_range || '400-700 字'} · {cfg.structure_steps?.length || 4} 步结构</span>
                    <span className="text-brand font-medium flex items-center gap-0.5">查看与创作 <ArrowRight className="w-3 h-3" /></span>
                  </div>
                ) : (
                  <div className="pt-2 border-t border-line/60 flex items-center justify-between text-[11px] text-sub">
                    <div className="flex items-center gap-1.5">
                      {[pal.bg, pal.fg, pal.accent, pal.accent2].filter(Boolean).map((col, idx) => (
                        <span key={idx} className="w-3.5 h-3.5 rounded-full border border-line/80" style={{ backgroundColor: col }} />
                      ))}
                      <span>{cfg.recommended_slide_count || 6} 页</span>
                    </div>
                    <span className="text-brand font-medium flex items-center gap-0.5">预览与套用 <ArrowRight className="w-3 h-3" /></span>
                  </div>
                )}
              </button>
            )
          })}
        </div>
      </Card>

      <Card className="p-5">
        <div className="font-semibold text-[15px] mb-3">已生成的作品封面（{withCovers.length}）</div>
        {!withCovers.length ? <Empty title="暂无图片资产" desc="在「AI 视觉工坊」生成图片后将自动沉淀于此。" /> : (
          <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-6 gap-3">
            {withCovers.map((a: any) => (
              <Link key={a.id} to={`/visual-studio?article=${a.id}`} className="rounded-xl border border-line overflow-hidden hover:border-brand">
                <img src={a.cover} className="w-full object-cover" style={{ aspectRatio: '3/4' }} alt="" />
                <div className="p-2 text-[12px] truncate font-medium">{a.title}</div>
              </Link>
            ))}
          </div>
        )}
      </Card>

      {/* Template Detail, Optimizer & One-Click Creation Drawer */}
      <Drawer open={!!openTpl} onClose={() => setOpenTpl(null)} title={openTpl ? `${openTpl.name} · 模板详情与创作` : ''} width={760}>
        {openTpl && (
          <div className="space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <Badge tone={openTpl.kind === 'visual' ? 'brand' : 'coral'}>{openTpl.kind === 'visual' ? '视觉排版模板' : '写作创作模板'}</Badge>
                {openTpl.config?.word_range && <Badge tone="gray">{openTpl.config.word_range}</Badge>}
                {openTpl.config?.customized && <Badge tone="ok">已自定义/优化</Badge>}
              </div>
              <Tabs
                tabs={[
                  { key: 'use', label: '模板内容与立即创作' },
                  { key: 'edit', label: '编辑与优化模板' },
                ]}
                value={drawerTab}
                onChange={(v) => setDrawerTab(v as any)}
              />
            </div>

            {drawerTab === 'use' ? (
              openTpl.kind === 'writing' ? (
                <div className="space-y-4 text-[13px]">
                  {/* One-click creation panel */}
                  <div className="rounded-2xl border border-brand/35 bg-brand-50/50 dark:bg-brand/10 p-4 space-y-3">
                    <div className="font-semibold flex items-center gap-1.5 text-brand">
                      <FileText className="w-4 h-4" />使用「{openTpl.name}」开始创作
                    </div>
                    <textarea
                      className="textarea h-20 text-[12px]"
                      value={topicInput}
                      onChange={(e) => setTopicInput(e.target.value)}
                      placeholder="输入你想写的主题或素材要点（选填），例如：Cursor 新出的规则文件功能，帮我写一篇给开发者看的实测体验…"
                    />
                    <div className="flex flex-wrap gap-2">
                      <button className="btn-primary" disabled={!!busy} onClick={() => useTemplate(false)}>
                        {busy === 'use-skel' ? <Spinner /> : <ArrowRight className="w-4 h-4" />}套用模板骨架 → 进入创作中心
                      </button>
                      <button className="btn-soft" disabled={!!busy || !topicInput.trim()} onClick={() => useTemplate(true)} title={topicInput.trim() ? '用大模型按此模板生成完整初稿' : '请先在上方填写创作主题'}>
                        {busy === 'use-ai' ? <Spinner /> : <Sparkles className="w-4 h-4" />}按此模板 AI 生成初稿
                      </button>
                    </div>
                  </div>

                  {/* Title formulas */}
                  {openTpl.config?.title_formulas?.length > 0 && (
                    <div className="space-y-1.5">
                      <div className="font-semibold text-[12px] text-sub">推荐标题公式（点击复制）</div>
                      <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                        {openTpl.config.title_formulas.map((f: string, i: number) => (
                          <button
                            key={i}
                            onClick={() => { navigator.clipboard.writeText(f); toast('已复制标题公式', 'ok') }}
                            className="text-left p-2.5 rounded-xl border border-line bg-soft/40 hover:border-brand text-[12px] flex items-center justify-between gap-2"
                          >
                            <span>{f}</span>
                            <Copy className="w-3.5 h-3.5 text-sub shrink-0" />
                          </button>
                        ))}
                      </div>
                    </div>
                  )}

                  {/* Structure steps */}
                  {openTpl.config?.structure_steps?.length > 0 && (
                    <div className="space-y-1.5">
                      <div className="font-semibold text-[12px] text-sub">正文结构拆解</div>
                      <div className="space-y-1.5">
                        {openTpl.config.structure_steps.map((s: any, i: number) => (
                          <div key={i} className="rounded-xl bg-soft/60 p-2.5 text-[12px]">
                            <b className="text-ink">{s.label}：</b>
                            <span className="text-sub">{s.guide}</span>
                          </div>
                        ))}
                      </div>
                    </div>
                  )}

                  {/* Fillable skeleton */}
                  <div className="space-y-1.5">
                    <div className="flex items-center justify-between">
                      <span className="font-semibold text-[12px] text-sub">可套用正文模板骨架</span>
                      <button className="btn-ghost !h-6 !px-2 text-[11px]" onClick={() => { navigator.clipboard.writeText(openTpl.config?.skeleton_body || ''); toast('已复制模板骨架', 'ok') }}>
                        <Copy className="w-3 h-3" />复制骨架
                      </button>
                    </div>
                    <pre className="rounded-xl border border-line bg-soft/40 p-3 text-[12px] whitespace-pre-wrap leading-relaxed font-sans">{openTpl.config?.skeleton_body}</pre>
                  </div>

                  {/* Reference example */}
                  {openTpl.config?.example_body && (
                    <div className="space-y-1.5">
                      <div className="font-semibold text-[12px] text-sub">真人去 AI 味参考范例：{openTpl.config.example_title}</div>
                      <div className="rounded-xl bg-soft/60 p-3 text-[12px] whitespace-pre-wrap leading-relaxed">{openTpl.config.example_body}</div>
                    </div>
                  )}
                </div>
              ) : (
                <div className="space-y-4 text-[13px]">
                  {/* Visual template apply panel */}
                  <div className="rounded-2xl border border-brand/35 bg-brand-50/50 dark:bg-brand/10 p-4 space-y-3">
                    <div className="font-semibold flex items-center gap-1.5 text-brand">
                      <Palette className="w-4 h-4" />套用「{openTpl.name}」生成小红书配图
                    </div>
                    <div className="flex flex-wrap items-center gap-2">
                      <select className="input flex-1 min-w-[220px]" value={targetArticleId} onChange={(e) => setTargetArticleId(e.target.value)}>
                        <option value="">新建一篇作品并套用此视觉模板</option>
                        {articles.map((a: any) => (
                          <option key={a.id} value={a.id}>套用到已有作品：#{a.id} {a.title || '（无标题）'}</option>
                        ))}
                      </select>
                      <button className="btn-primary" disabled={!!busy} onClick={() => useTemplate(false)}>
                        {busy === 'use-skel' ? <Spinner /> : <Wand2 className="w-4 h-4" />}前往图片工坊排版
                      </button>
                    </div>
                  </div>

                  {/* Live 3:4 HTML Preview */}
                  <div className="grid grid-cols-1 md:grid-cols-12 gap-4 items-start">
                    <div className="md:col-span-5 space-y-2">
                      <div className="flex items-center justify-between text-[12px]">
                        <span className="font-semibold flex items-center gap-1"><Eye className="w-3.5 h-3.5" />实时排版效果</span>
                        <div className="flex gap-1">
                          <button className={cn('px-2 py-0.5 rounded text-[11px]', previewSlide === 'cover' ? 'bg-brand text-white' : 'bg-soft text-sub')} onClick={() => setPreviewSlide('cover')}>封面</button>
                          <button className={cn('px-2 py-0.5 rounded text-[11px]', previewSlide === 'inner' ? 'bg-brand text-white' : 'bg-soft text-sub')} onClick={() => setPreviewSlide('inner')}>内页</button>
                        </div>
                      </div>
                      <div className="relative w-[270px] h-[360px] rounded-xl border border-line overflow-hidden bg-soft mx-auto">
                        <iframe
                          key={`${openTpl.id}-${previewSlide}-${previewNonce}`}
                          src={`/api/settings/templates/${openTpl.id}/preview-html?slide=${previewSlide}&v=${previewNonce}`}
                          title="模板预览"
                          className="border-0 pointer-events-none origin-top-left"
                          style={{ width: '1080px', height: '1440px', transform: 'scale(0.25)' }}
                        />
                      </div>
                    </div>

                    <div className="md:col-span-7 space-y-3 text-[12px]">
                      <div>
                        <div className="font-semibold text-sub mb-1">配色规范</div>
                        <div className="flex flex-wrap gap-2">
                          {Object.entries(openTpl.config?.palette || {}).map(([k, v]) => (
                            <div key={k} className="flex items-center gap-1.5 px-2.5 py-1 rounded-lg border border-line bg-soft/40">
                              <span className="w-3.5 h-3.5 rounded border border-line" style={{ backgroundColor: String(v) }} />
                              <span>{k}: {String(v)}</span>
                            </div>
                          ))}
                        </div>
                      </div>
                      <div>
                        <div className="font-semibold text-sub mb-1">排版说明</div>
                        <div className="rounded-xl bg-soft/60 p-2.5 leading-relaxed">{openTpl.config?.typography_notes}</div>
                      </div>
                      <div>
                        <div className="font-semibold text-sub mb-1">建议页面结构（{openTpl.config?.recommended_slide_count || 6} 页）</div>
                        <ul className="space-y-1">
                          {(openTpl.config?.slide_roles || []).map((sr: string, i: number) => (
                            <li key={i} className="rounded-lg bg-soft/40 px-2.5 py-1.5">{sr}</li>
                          ))}
                        </ul>
                      </div>
                    </div>
                  </div>
                </div>
              )
            ) : (
              /* Edit & Optimize Tab */
              <div className="space-y-3 text-[13px]">
                <div className="rounded-xl border border-amber-400/40 bg-amber-50/50 dark:bg-amber-950/15 p-3 space-y-2">
                  <div className="font-semibold text-[12px]">一键优化模板（自动去 AI 味 / 增强小红书实操感）</div>
                  <div className="flex flex-wrap gap-2">
                    <input className="input flex-1 min-w-[200px]" value={optGoal} onChange={(e) => setOptGoal(e.target.value)} placeholder="可选补充优化方向，例如：口吻更像程序员随手记，突出避坑提醒…" />
                    <button className="btn-primary" disabled={!!busy} onClick={optimizeTemplate}>
                      {busy === 'opt' ? <Spinner /> : <Sparkles className="w-4 h-4" />}一键优化模板
                    </button>
                  </div>
                  {optChanges.length > 0 && (
                    <ul className="list-disc pl-4 text-[11px] text-ink/80 space-y-0.5">
                      {optChanges.map((c, i) => <li key={i}>{c}</li>)}
                    </ul>
                  )}
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  <div><label className="label">模板名称</label><input className="input" value={eName} onChange={(e) => setEName(e.target.value)} /></div>
                  <div><label className="label">模板简介</label><input className="input" value={eDesc} onChange={(e) => setEDesc(e.target.value)} /></div>
                </div>

                {openTpl.kind === 'writing' ? (
                  <>
                    <div><label className="label">创作提示词规则（AI 按此模板生成时自动读取）</label><textarea className="textarea h-24 text-[12px]" value={ePromptRules} onChange={(e) => setEPromptRules(e.target.value)} /></div>
                    <div><label className="label">正文模板骨架（支持 {'{占位符}'}）</label><textarea className="textarea h-44 text-[12px]" value={eSkeleton} onChange={(e) => setESkeleton(e.target.value)} /></div>
                    <div><label className="label">默认话题（空格分隔）</label><input className="input text-[12px]" value={eHashtags} onChange={(e) => setEHashtags(e.target.value)} /></div>
                  </>
                ) : (
                  <>
                    <div><label className="label">排版说明与去 AI 味规范</label><textarea className="textarea h-20 text-[12px]" value={eTypoNotes} onChange={(e) => setETypoNotes(e.target.value)} /></div>
                    <div><label className="label">配套实拍风生图提示词模板（英文，用于封面配图模式）</label><textarea className="textarea h-28 text-[12px]" value={eImgPrompt} onChange={(e) => setEImgPrompt(e.target.value)} /></div>
                  </>
                )}

                <div className="flex flex-wrap items-center gap-2 pt-2 border-t border-line">
                  <button className="btn-primary" disabled={!!busy} onClick={saveTemplate}>
                    {busy === 'save' ? <Spinner /> : <Save className="w-4 h-4" />}保存模板修改
                  </button>
                  {openTpl.is_builtin ? (
                    <button className="btn-outline" disabled={!!busy} onClick={resetTemplate}>
                      <RotateCcw className="w-4 h-4" />恢复默认
                    </button>
                  ) : (
                    <button className="btn-ghost text-risk ml-auto" disabled={!!busy} onClick={deleteTemplate}>
                      <Trash2 className="w-4 h-4" />删除模板
                    </button>
                  )}
                </div>
              </div>
            )}
          </div>
        )}
      </Drawer>

      {/* Create Custom Template Modal */}
      <Modal
        open={createOpen}
        onClose={() => setCreateOpen(false)}
        title="新建自定义模板"
        width={560}
        footer={
          <>
            <button className="btn-outline" onClick={() => setCreateOpen(false)}>取消</button>
            <button className="btn-primary" disabled={!!busy || !newTpl.name.trim()} onClick={createCustom}>
              {busy === 'create' ? <Spinner /> : null}创建并打开
            </button>
          </>
        }
      >
        <div className="space-y-3 text-[13px]">
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="label">模板类型</label>
              <select className="input" value={newTpl.kind} onChange={(e) => setNewTpl({ ...newTpl, kind: e.target.value as any })}>
                <option value="writing">写作模板</option>
                <option value="visual">视觉模板</option>
              </select>
            </div>
            <div>
              <label className="label">模板名称</label>
              <input className="input" value={newTpl.name} onChange={(e) => setNewTpl({ ...newTpl, name: e.target.value })} placeholder="例如：AI 工具踩坑实测" />
            </div>
          </div>
          <div>
            <label className="label">模板简介</label>
            <input className="input" value={newTpl.description} onChange={(e) => setNewTpl({ ...newTpl, description: e.target.value })} placeholder="一句话说明适用场景和输出结构" />
          </div>
          {newTpl.kind === 'writing' && (
            <div>
              <label className="label">正文模板骨架（选填，留空将预置默认骨架）</label>
              <textarea className="textarea h-28 text-[12px]" value={newTpl.skeleton_body} onChange={(e) => setNewTpl({ ...newTpl, skeleton_body: e.target.value })} placeholder="写下你的常用分段骨架，支持 {占位符}…" />
            </div>
          )}
          <div>
            <label className="label">{newTpl.kind === 'writing' ? '创作提示词规则（选填）' : '生图提示词模板（选填）'}</label>
            <textarea className="textarea h-20 text-[12px]" value={newTpl.prompt_rules} onChange={(e) => setNewTpl({ ...newTpl, prompt_rules: e.target.value })} placeholder={newTpl.kind === 'writing' ? '例如：口语化第一人称分享，不要喊口号…' : '例如：Minimalist warm sunlit desk, 35mm film, no neon…'} />
          </div>
        </div>
      </Modal>
    </div>
  )
}
