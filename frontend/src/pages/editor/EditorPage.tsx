import { useEffect, useRef, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useNavigate, useSearchParams, Link } from 'react-router-dom'
import { Sparkles, Save, Copy, Undo2, Redo2, History, CheckCircle2, AlertTriangle, Wand2, ExternalLink, ShieldCheck } from 'lucide-react'
import { api, STYLES, fmtTime } from '../../services/api'
import { useUI } from '../../stores/ui'
import { Badge, Card, Drawer, Empty, Loading, ModeBadge, Spinner, Stepper, cn } from '../../components/ui'

export default function EditorPage() {
  const [sp, setSp] = useSearchParams()
  const nav = useNavigate()
  const qc = useQueryClient()
  const { toast } = useUI()

  const { data: list = [] } = useQuery({ queryKey: ['articles'], queryFn: () => api.get('/api/articles') })
  const aid = sp.get('article') ? Number(sp.get('article')) : (list[0]?.id || null)

  const { data: art, isLoading, refetch } = useQuery({ queryKey: ['article', aid], queryFn: () => api.get(`/api/articles/${aid}`), enabled: !!aid })
  const { data: versions = [], refetch: refetchVer } = useQuery({ queryKey: ['versions', aid], queryFn: () => api.get(`/api/articles/${aid}/versions`), enabled: !!aid })

  const [title, setTitle] = useState('')
  const [body, setBody] = useState('')
  const [tags, setTags] = useState<string[]>([])
  const [newTag, setNewTag] = useState('')
  const [style, setStyle] = useState('tech_deep_dive')
  const [saveState, setSaveState] = useState<'idle' | 'saving' | 'saved'>('idle')
  const [histOpen, setHistOpen] = useState(false)
  const [assistOut, setAssistOut] = useState<any>(null)
  const [busy, setBusy] = useState('')
  const undoStack = useRef<{ title: string; body: string }[]>([])
  const redoStack = useRef<{ title: string; body: string }[]>([])
  const timer = useRef<any>(null)
  const loadedId = useRef<number | null>(null)

  useEffect(() => {
    if (art && loadedId.current !== art.id) {
      loadedId.current = art.id
      setTitle(art.title || '')
      setBody(art.body || '')
      setTags(art.hashtags || [])
      setStyle(art.style || 'tech_deep_dive')
      undoStack.current = []; redoStack.current = []; setAssistOut(null)
    }
  }, [art])

  const pushUndo = () => {
    undoStack.current.push({ title, body })
    if (undoStack.current.length > 30) undoStack.current.shift()
    redoStack.current = []
  }

  const scheduleSave = (nt: string, nb: string, ntags: string[], ns: string) => {
    if (!aid) return
    setSaveState('saving')
    clearTimeout(timer.current)
    timer.current = setTimeout(async () => {
      await api.patch(`/api/articles/${aid}`, { title: nt, body: nb, hashtags: ntags, style: ns })
      setSaveState('saved')
    }, 800)
  }

  const updateTitle = (v: string) => { pushUndo(); setTitle(v); scheduleSave(v, body, tags, style) }
  const updateBody = (v: string) => { pushUndo(); setBody(v); scheduleSave(title, v, tags, style) }
  const undo = () => {
    const prev = undoStack.current.pop(); if (!prev) return
    redoStack.current.push({ title, body }); setTitle(prev.title); setBody(prev.body); scheduleSave(prev.title, prev.body, tags, style)
  }
  const redo = () => {
    const nxt = redoStack.current.pop(); if (!nxt) return
    undoStack.current.push({ title, body }); setTitle(nxt.title); setBody(nxt.body); scheduleSave(nxt.title, nxt.body, tags, style)
  }

  const saveVersion = async () => {
    if (!aid) return
    await api.patch(`/api/articles/${aid}`, { title, body, hashtags: tags, style, save_version: true, note: '手动保存版本' })
    setSaveState('saved'); refetchVer(); toast('已保存为新版本', 'ok')
  }

  const regenStyle = async (st: string) => {
    setStyle(st)
    if (!art?.topic_id && !art?.references?.length) { scheduleSave(title, body, tags, st); return }
    setBusy('regen')
    try {
      await api.post('/api/articles/generate', { article_id: aid, topic_id: art.topic_id, style: st })
      loadedId.current = null; await refetch(); refetchVer(); toast(`已按「${STYLES[st]}」重新生成（原稿已自动备份到历史版本）`, 'ok')
    } catch (e: any) { toast(e.message, 'err') } finally { setBusy('') }
  }

  const runAssist = async (action: string) => {
    if (!aid) return
    setBusy(action)
    try {
      const r = await api.post(`/api/articles/${aid}/assist`, { action })
      setAssistOut(r)
      if (action === 'quality_check') refetch()
    } catch (e: any) { toast(e.message, 'err') } finally { setBusy('') }
  }

  const applyTitle = (t: string) => { updateTitle(t); toast('已应用推荐标题', 'ok') }
  const applyBody = async (nb: string) => {
    await api.patch(`/api/articles/${aid}`, { title, body, hashtags: tags, save_version: true, note: 'AI 润色前备份' })
    updateBody(nb); refetchVer(); toast('已应用润色正文（原稿已存为历史版本）', 'ok')
  }

  const copyAll = () => {
    const txt = `${title}\n\n${body}\n\n${tags.map((t) => `#${t}`).join(' ')}`
    navigator.clipboard.writeText(txt); toast('已复制标题、正文与话题', 'ok')
  }

  if (!aid) return (
    <Card className="p-10"><Empty title="还没有可编辑的作品" desc="先去「热点选题」挑一个选题，或点击右上「新建作品」。"
      action={<button className="btn-primary" onClick={async () => { const a = await api.post('/api/articles', { title: '' }); setSp({ article: String(a.id) }) }}>新建空白作品</button>} /></Card>
  )
  if (isLoading || !art) return <Loading />
  const q = art.quality || {}

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between gap-4 flex-wrap">
        <Stepper steps={['选题分析', '文案生成', '图片生成', '内容审核', '待发布']} current={1}
          onClick={(i) => i === 0 ? nav('/topics') : i === 2 ? nav(`/visual-studio?article=${aid}`) : i >= 3 ? nav(`/publishing?article=${aid}`) : undefined} />
        <div className="flex items-center gap-2">
          <select className="input !w-60" value={aid} onChange={(e) => setSp({ article: e.target.value })}>
            {list.map((a: any) => <option key={a.id} value={a.id}>#{a.id} {a.title || '（无标题）'}</option>)}
          </select>
          <button className="btn-ghost border border-line" disabled={!!busy} onClick={async () => {
            setBusy('to_wechat')
            try {
              const r = await api.post('/api/wechat/articles/generate', { source_article_id: aid })
              nav(`/wechat-editor?id=${r.id}`)
              toast('已扩写为公众号长文', 'ok')
            } catch (e: any) { toast(e.message, 'err') } finally { setBusy('') }
          }}>
            {busy === 'to_wechat' ? <Spinner className="w-4 h-4" /> : '转公众号长文'}
          </button>
          <button className="btn-primary" onClick={() => nav(`/visual-studio?article=${aid}`)}><Wand2 className="w-4 h-4" />下一步：生成图片</button>
        </div>
      </div>

      {/* 3-column studio */}
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-4 items-start">
        {/* Left: Materials & References */}
        <Card className="xl:col-span-3 p-4 space-y-4">
          <div className="font-semibold text-[14px] flex items-center justify-between"><span>内容资料与信源</span><ModeBadge mode={art.gen_mode} kind="article" /></div>
          {art.topic ? (
            <div className="rounded-xl bg-soft/60 p-3 text-[12px]">
              <div className="text-sub">关联选题（评分 {art.topic.score}）</div>
              <div className="font-medium mt-0.5">{art.topic.title}</div>
            </div>
          ) : <div className="text-[12px] text-sub">未关联选题（自由创作）</div>}
          <div>
            <div className="label">可溯源信源（{art.references?.length || 0}）</div>
            <div className="space-y-1.5">
              {(art.references || []).map((r: any, i: number) => (
                <a key={i} href={r.url} target="_blank" rel="noreferrer" className="block rounded-xl border border-line/70 p-2 text-[12px] hover:border-brand">
                  <div className="flex items-center justify-between font-medium"><span>{r.name}</span><ExternalLink className="w-3 h-3 text-sub" /></div>
                  {r.published_at && <div className="text-[11px] text-sub mt-0.5">{String(r.published_at).slice(0, 16)}</div>}
                </a>
              ))}
              {!art.references?.length && <div className="text-[12px] text-sub">暂无参考信源</div>}
            </div>
          </div>
          {art.sections?._viral_meta && (
            <div className="rounded-xl bg-brand-50/70 dark:bg-brand/15 border border-brand/25 p-3 text-[12px] space-y-1.5">
              <div className="font-semibold text-brand flex items-center justify-between">
                <span>爆款整合洞察</span>
                <Badge tone="ok">{art.sections._slide_plan?.length || 6} 页配图大纲已就绪</Badge>
              </div>
              <div className="text-sub">
                整合模式：{art.sections._viral_meta.angle_name || '爆款精华提纯'} · 对标累计赞 {art.sections._viral_meta.diagnostics?.total_likes || 0}
                {art.sections._viral_meta.diagnostics?.avg_collect_pct ? ` · 藏赞比 ${art.sections._viral_meta.diagnostics.avg_collect_pct}%` : ''}
              </div>
              {art.sections._viral_meta.llm_warning && (
                <div className="text-[11px] text-amber-700 dark:text-amber-300 bg-warn/10 rounded-lg p-2 leading-relaxed">
                  {art.sections._viral_meta.llm_warning}
                </div>
              )}
            </div>
          )}
          <div>
            <div className="label">正文分段结构参考</div>
            <div className="text-[12px] text-sub space-y-1">
              {Object.entries(art.sections || {})
                .filter(([k, v]) => !k.startsWith('_') && typeof v === 'string' && v.trim())
                .map(([k, v]) => {
                  const labels: Record<string, string> = {
                    hook: '开头钩子',
                    viral_common: '流量密码与共性',
                    core: '核心精华提纯',
                    tech: '方法论与工具',
                    practice: '实操落地 SOP',
                    cta: '互动结尾',
                  }
                  return (
                    <div key={k} className="bg-soft/40 rounded-lg p-2">
                      <b className="text-ink">{labels[k] || k}：</b>
                      <span className="line-clamp-2">{String(v)}</span>
                    </div>
                  )
                })}
            </div>
          </div>
          <button className="btn-outline w-full" onClick={() => setHistOpen(true)}><History className="w-4 h-4" />修改历史（{versions.length}）</button>
        </Card>

        {/* Center: Editor */}
        <Card className="xl:col-span-6 p-5 space-y-4">
          <div className="flex items-center gap-1.5 flex-wrap">
            {Object.entries(STYLES).map(([k, v]) => (
              <button key={k} disabled={busy === 'regen'} onClick={() => regenStyle(k)}
                className={cn('px-3 h-8 rounded-full text-[12px] font-medium transition', style === k ? 'bg-brand text-white' : 'bg-soft text-sub hover:text-ink')}>
                {busy === 'regen' && style === k ? <Spinner className="inline w-3 h-3 mr-1" /> : null}{v}
              </button>
            ))}
          </div>

          {art.title_candidates?.length > 1 && (
            <div className="flex flex-wrap gap-1.5 items-center text-[12px]">
              <span className="text-sub">备选标题：</span>
              {art.title_candidates.map((t: string, i: number) => (
                <button key={i} onClick={() => updateTitle(t)} className={cn('px-2.5 py-1 rounded-lg border text-left', t === title ? 'border-brand bg-brand-50 text-brand' : 'border-line hover:bg-soft')}>{t}</button>
              ))}
            </div>
          )}

          <div>
            <div className="flex justify-between text-[12px] text-sub mb-1"><span>小红书标题</span><span className={title.length > 20 ? 'text-risk font-medium' : ''}>{title.length} / 20 字</span></div>
            <input className="input text-[15px] font-semibold !h-11" value={title} onChange={(e) => updateTitle(e.target.value)} placeholder="输入不超过 20 字的小红书标题…" />
          </div>

          <div>
            <div className="flex justify-between text-[12px] text-sub mb-1">
              <span>正文（支持 Markdown · 自动保存：{saveState === 'saving' ? '保存中…' : saveState === 'saved' ? '已自动保存' : '就绪'}）</span>
              <span className={body.length > 1000 ? 'text-risk font-medium' : ''}>{body.length} / 1000 字</span>
            </div>
            <textarea className="textarea min-h-[380px] text-[14px]" value={body} onChange={(e) => updateBody(e.target.value)} placeholder="正文内容…" />
          </div>

          <div>
            <div className="label">Hashtag 话题（点击删除，回车添加）</div>
            <div className="flex flex-wrap gap-1.5 items-center">
              {tags.map((t, i) => (
                <Badge key={i} tone="brand" className="cursor-pointer" >
                  <span onClick={() => { const nt = tags.filter((_, k) => k !== i); setTags(nt); scheduleSave(title, body, nt, style) }}>#{t} ×</span>
                </Badge>
              ))}
              <input className="input !w-36 !h-7 text-[12px]" placeholder="+ 添加话题" value={newTag} onChange={(e) => setNewTag(e.target.value)}
                onKeyDown={(e) => { if (e.key === 'Enter' && newTag.trim()) { const nt = [...tags, newTag.trim().replace(/^#/, '')]; setTags(nt); setNewTag(''); scheduleSave(title, body, nt, style) } }} />
            </div>
          </div>

          <div className="flex items-center gap-2 pt-2 border-t border-line flex-wrap">
            <button className="btn-outline" onClick={undo}><Undo2 className="w-4 h-4" />撤销</button>
            <button className="btn-outline" onClick={redo}><Redo2 className="w-4 h-4" />恢复</button>
            <button className="btn-outline" onClick={copyAll}><Copy className="w-4 h-4" />一键复制</button>
            <button className="btn-soft ml-auto" onClick={saveVersion}><Save className="w-4 h-4" />保存版本</button>
          </div>
        </Card>

        {/* Right: AI Assistant & QC */}
        <Card className="xl:col-span-3 p-4 space-y-4">
          <div className="font-semibold text-[14px]">AI 助手与质量检查</div>
          <div className="grid grid-cols-1 gap-2">
            <button className="btn-primary justify-start" disabled={!!busy} onClick={() => runAssist('de_ai_rewrite')}>{busy === 'de_ai_rewrite' ? <Spinner /> : <Sparkles className="w-4 h-4" />}去 AI 味（真人手记化改写）</button>
            <button className="btn-soft justify-start" disabled={!!busy} onClick={() => runAssist('optimize_title')}>{busy === 'optimize_title' ? <Spinner /> : <Sparkles className="w-4 h-4" />}标题优化（生成 5 个）</button>
            <button className="btn-soft justify-start" disabled={!!busy} onClick={() => runAssist('polish_body')}>{busy === 'polish_body' ? <Spinner /> : <Sparkles className="w-4 h-4" />}正文润色（不改原稿）</button>
            <button className="btn-outline justify-start" disabled={!!busy} onClick={() => runAssist('quality_check')}>{busy === 'quality_check' ? <Spinner /> : <ShieldCheck className="w-4 h-4" />}事实与合规检查</button>
          </div>

          {assistOut?.titles && (
            <div className="rounded-xl bg-soft/60 p-3 space-y-1.5 text-[12px]">
              <div className="font-semibold">推荐标题（点击应用）：</div>
              {assistOut.titles.map((t: string, i: number) => <button key={i} onClick={() => applyTitle(t)} className="block w-full text-left p-2 rounded-lg bg-card hover:border-brand border border-line">{t}</button>)}
            </div>
          )}
          {assistOut?.body && (
            <div className="rounded-xl bg-soft/60 p-3 space-y-2 text-[12px]">
              <div className="font-semibold">{assistOut.action === 'de_ai_rewrite' ? '去 AI 味改写预览：' : '润色建议：'}</div>
              {Array.isArray(assistOut.changes) && assistOut.changes.length > 0 && (
                <ul className="list-disc pl-4 text-[11px] text-sub space-y-0.5">
                  {assistOut.changes.map((c: string, i: number) => <li key={i}>{c}</li>)}
                </ul>
              )}
              <div className="max-h-48 overflow-auto whitespace-pre-wrap bg-card p-2 rounded-lg border border-line">{assistOut.body}</div>
              <button className="btn-primary w-full !h-8" onClick={() => applyBody(assistOut.body)}>应用改写（自动备份旧版）</button>
            </div>
          )}

          <div className="border-t border-line pt-3 space-y-2 text-[12px]">
            <div className="font-semibold flex justify-between"><span>质量评估</span><span className="text-sub">{q.mode === 'llm' ? 'AI+规则' : '规则检查'}</span></div>
            <div className="grid grid-cols-2 gap-2">
              {[['专业性', q.professional], ['事实准确', q.fact], ['传播力', q.viral], ['可读性', q.readability]].map(([l, v]) => (
                <div key={String(l)} className="rounded-lg bg-soft/60 p-2 flex justify-between"><span className="text-sub">{l}</span><b>{v ?? '—'}</b></div>
              ))}
            </div>
            {q.ai_taste && (
              <div className="rounded-lg bg-soft/60 p-2.5 space-y-1">
                <div className="flex items-center justify-between">
                  <span className="text-sub">AI 味指数（越低越自然）</span>
                  <Badge tone={q.ai_taste.level === 'low' ? 'ok' : q.ai_taste.level === 'medium' ? 'warn' : 'risk'}>
                    {q.ai_taste.score} 分 · {q.ai_taste.level === 'low' ? '较自然' : q.ai_taste.level === 'medium' ? '略明显' : '偏重'}
                  </Badge>
                </div>
                {q.ai_taste.tips?.[0] && <div className="text-[11px] text-sub">{q.ai_taste.tips[0]}</div>}
              </div>
            )}
            {(q.risks || []).length === 0 ? <div className="text-ok flex items-center gap-1"><CheckCircle2 className="w-3.5 h-3.5" />未发现禁用词或越界数字</div> : (
              <div className="space-y-1.5">
                {q.risks.map((r: any, i: number) => (
                  <div key={i} className={cn('p-2 rounded-lg flex items-start gap-1.5', r.level === 'high' ? 'bg-risk/10 text-risk' : 'bg-warn/10 text-amber-700 dark:text-amber-300')}>
                    <AlertTriangle className="w-3.5 h-3.5 mt-0.5 shrink-0" /><span>{r.msg}</span>
                  </div>
                ))}
              </div>
            )}
          </div>
          <Link to="/settings/models" className="block text-[11px] text-sub hover:text-brand">如 AI 助手提示未配置，点此配置大模型 →</Link>
        </Card>
      </div>

      <Drawer open={histOpen} onClose={() => setHistOpen(false)} title="修改历史" width={520}>
        <div className="space-y-3">
          {versions.map((v: any) => (
            <Card key={v.id} className="p-3.5 text-[12px] space-y-1.5">
              <div className="flex justify-between font-semibold"><span>v{v.version_no} · {v.note || '版本'}</span><span className="text-sub">{fmtTime(v.created_at)}</span></div>
              <div className="font-medium">{v.title}</div>
              <div className="text-sub line-clamp-3 whitespace-pre-wrap">{v.body}</div>
              <button className="btn-soft !h-7" onClick={async () => { await api.post(`/api/articles/${aid}/restore/${v.id}`); loadedId.current = null; await refetch(); refetchVer(); setHistOpen(false); toast(`已恢复到 v${v.version_no}`, 'ok') }}>恢复到此版本</button>
            </Card>
          ))}
        </div>
      </Drawer>
    </div>
  )
}
