import { useEffect, useRef, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useSearchParams } from 'react-router-dom'
import {
  Sparkles, Copy, Send, Plus, Settings2, Wand2, Smartphone, Monitor,
  Download, FileText, Trash2, Upload, CheckCircle2, AlertTriangle, RefreshCw, BookOpen
} from 'lucide-react'
import { api } from '../../services/api'
import { useUI } from '../../stores/ui'
import { Badge, Card, Drawer, Empty, Loading, ModeBadge, Spinner, Stepper, cn } from '../../components/ui'

const ACCENT_PRESETS = ['', '#2563EB', '#111827', '#7C2D12', '#D97706', '#059669', '#6D5EF5']

export default function WechatEditorPage() {
  const [sp, setSp] = useSearchParams()
  const qc = useQueryClient()
  const { toast } = useUI()

  const { data: meta } = useQuery({ queryKey: ['wechat-meta'], queryFn: () => api.get('/api/wechat/meta') })
  const { data: listRaw, refetch: refetchList } = useQuery({ queryKey: ['wechat-articles'], queryFn: () => api.get('/api/wechat/articles') })
  const list: any[] = Array.isArray(listRaw) ? listRaw : []

  const wid = sp.get('id') ? Number(sp.get('id')) : (list[0]?.id || null)
  const { data: art, isLoading, refetch } = useQuery({
    queryKey: ['wechat-article', wid],
    queryFn: () => api.get(`/api/wechat/articles/${wid}`),
    enabled: !!wid,
  })

  const [title, setTitle] = useState('')
  const [author, setAuthor] = useState('')
  const [digest, setDigest] = useState('')
  const [mdBody, setMdBody] = useState('')
  const [theme, setTheme] = useState('tech_blue')
  const [accentColor, setAccentColor] = useState('')
  const [fontSize, setFontSize] = useState(15)
  const [showFootnotes, setShowFootnotes] = useState(true)
  const [renderedHtml, setRenderedHtml] = useState('')
  const [wordCount, setWordCount] = useState(0)
  const [readMin, setReadMin] = useState(1)
  const [coverUrl, setCoverUrl] = useState('')

  const [saveState, setSaveState] = useState<'idle' | 'saving' | 'saved'>('idle')
  const [previewWidth, setPreviewWidth] = useState<'mobile' | 'wide'>('mobile')
  const [busy, setBusy] = useState('')
  const [assistOut, setAssistOut] = useState<any>(null)

  const [genOpen, setGenOpen] = useState(false)
  const [genTab, setGenTab] = useState<'xhs' | 'topic' | 'intel' | 'custom'>('xhs')
  const [genSourceId, setGenSourceId] = useState<string>('')
  const [genCustomTopic, setGenCustomTopic] = useState('')
  const [genStyle, setGenStyle] = useState('deep_analysis')
  const [genTheme, setGenTheme] = useState('tech_blue')

  const [cfgOpen, setCfgOpen] = useState(false)
  const [mpCfg, setMpCfg] = useState({
    app_id: '', app_secret: '', default_author: '',
    show_cover_pic: 1, need_open_comment: 0, only_fans_can_comment: 0,
    secret_configured: false, secret_masked: '',
  })

  const loadedId = useRef<number | null>(null)
  const saveTimer = useRef<any>(null)
  const renderTimer = useRef<any>(null)
  const mdRef = useRef<HTMLTextAreaElement>(null)
  const fileRef = useRef<HTMLInputElement>(null)

  const { data: xhsRaw } = useQuery({ queryKey: ['articles'], queryFn: () => api.get('/api/articles'), enabled: genOpen })
  const { data: topicRaw } = useQuery({ queryKey: ['topics-for-wx'], queryFn: () => api.get('/api/topics'), enabled: genOpen })
  const { data: intelRaw } = useQuery({ queryKey: ['intel-for-wx'], queryFn: () => api.get('/api/intelligence?range=30d&limit=50'), enabled: genOpen })
  const xhsList: any[] = Array.isArray(xhsRaw) ? xhsRaw : []
  const topicList: any[] = Array.isArray(topicRaw) ? topicRaw : []
  const intelList: any[] = Array.isArray(intelRaw) ? intelRaw : (Array.isArray(intelRaw?.items) ? intelRaw.items : [])

  useEffect(() => {
    if (art && loadedId.current !== art.id) {
      loadedId.current = art.id
      setTitle(art.title || '')
      setAuthor(art.author || '')
      setDigest(art.digest || '')
      setMdBody(art.markdown_body || '')
      setTheme(art.theme || 'tech_blue')
      setAccentColor(art.accent_color || '')
      setFontSize(art.font_size || 15)
      setShowFootnotes(art.show_footnotes !== false)
      setRenderedHtml(art.rendered_html || '')
      setWordCount(art.word_count || 0)
      setReadMin(art.read_minutes || 1)
      setCoverUrl(art.cover_url || '')
      setAssistOut(null)
    }
  }, [art])

  const loadConfig = async () => {
    const c = await api.get('/api/wechat/config')
    setMpCfg({ ...c, app_secret: '' })
  }

  useEffect(() => { if (cfgOpen) loadConfig() }, [cfgOpen])

  const triggerPreviewRender = (md: string, th: string, ac: string, fs: number, fn: boolean) => {
    if (!wid) return
    clearTimeout(renderTimer.current)
    renderTimer.current = setTimeout(async () => {
      try {
        const r = await api.post(`/api/wechat/articles/${wid}/render`, {
          markdown_body: md, theme: th, accent_color: ac, font_size: fs, show_footnotes: fn,
        })
        setRenderedHtml(r.html)
        setWordCount(r.word_count)
        setReadMin(r.read_minutes)
      } catch { /* ignore transient */ }
    }, 220)
  }

  const scheduleSave = (patch: Record<string, any>) => {
    if (!wid) return
    setSaveState('saving')
    clearTimeout(saveTimer.current)
    saveTimer.current = setTimeout(async () => {
      try {
        await api.patch(`/api/wechat/articles/${wid}`, patch)
        setSaveState('saved')
        refetchList()
      } catch (e: any) {
        setSaveState('idle')
        toast(e.message, 'err')
      }
    }, 750)
  }

  const onFieldChange = (next: {
    title?: string; author?: string; digest?: string; mdBody?: string;
    theme?: string; accentColor?: string; fontSize?: number; showFootnotes?: boolean;
  }) => {
    const nt = next.title ?? title
    const na = next.author ?? author
    const nd = next.digest ?? digest
    const nm = next.mdBody ?? mdBody
    const nth = next.theme ?? theme
    const nac = next.accentColor ?? accentColor
    const nfs = next.fontSize ?? fontSize
    const nfn = next.showFootnotes ?? showFootnotes

    if (next.title !== undefined) setTitle(nt)
    if (next.author !== undefined) setAuthor(na)
    if (next.digest !== undefined) setDigest(nd)
    if (next.mdBody !== undefined) setMdBody(nm)
    if (next.theme !== undefined) setTheme(nth)
    if (next.accentColor !== undefined) setAccentColor(nac)
    if (next.fontSize !== undefined) setFontSize(nfs)
    if (next.showFootnotes !== undefined) setShowFootnotes(nfn)

    triggerPreviewRender(nm, nth, nac, nfs, nfn)
    scheduleSave({
      title: nt, author: na, digest: nd, markdown_body: nm,
      theme: nth, accent_color: nac, font_size: nfs, show_footnotes: nfn,
    })
  }

  const insertMd = (snippet: string, wrap?: [string, string]) => {
    const el = mdRef.current
    if (!el) {
      onFieldChange({ mdBody: mdBody + '\n' + snippet })
      return
    }
    const start = el.selectionStart ?? mdBody.length
    const end = el.selectionEnd ?? mdBody.length
    const selected = mdBody.slice(start, end)
    const inserted = wrap ? `${wrap[0]}${selected || '重点内容'}${wrap[1]}` : snippet
    const next = mdBody.slice(0, start) + inserted + mdBody.slice(end)
    onFieldChange({ mdBody: next })
    setTimeout(() => {
      el.focus()
      el.setSelectionRange(start + inserted.length, start + inserted.length)
    }, 20)
  }

  const createBlank = async () => {
    const w = await api.post('/api/wechat/articles', { title: '未命名公众号文章', theme })
    await refetchList()
    loadedId.current = null
    setSp({ id: String(w.id) })
    toast('已新建空白公众号草稿', 'ok')
  }

  const handleGenerate = async () => {
    setBusy('gen')
    try {
      const payload: any = { style: genStyle, theme: genTheme }
      if (genTab === 'xhs') payload.source_article_id = Number(genSourceId)
      else if (genTab === 'topic') payload.topic_id = Number(genSourceId)
      else if (genTab === 'intel') payload.intelligence_id = Number(genSourceId)
      else payload.custom_topic = genCustomTopic

      const res = await api.post('/api/wechat/articles/generate', payload)
      setGenOpen(false)
      await refetchList()
      loadedId.current = null
      setSp({ id: String(res.id) })
      toast('公众号长文已生成', 'ok')
    } catch (e: any) {
      toast(e.message, 'err')
    } finally {
      setBusy('')
    }
  }

  const runAssist = async (action: string) => {
    if (!wid) return
    setBusy(action)
    try {
      const res = await api.post(`/api/wechat/articles/${wid}/assist`, { action })
      setAssistOut(res)
    } catch (e: any) {
      toast(e.message, 'err')
    } finally {
      setBusy('')
    }
  }

  const genCover = async (mode: 'procedural' | 'ai_bg') => {
    if (!wid) return
    setBusy(`cover_${mode}`)
    try {
      const res = await api.post(`/api/wechat/articles/${wid}/cover`, { mode })
      setCoverUrl(res.cover_url + `?t=${Date.now()}`)
      toast('900×383 公众号封面已更新', 'ok')
    } catch (e: any) {
      toast(e.message, 'err')
    } finally {
      setBusy('')
    }
  }

  const uploadCover = async (file: File) => {
    if (!wid) return
    setBusy('cover_up')
    try {
      const res = await api.upload(`/api/wechat/articles/${wid}/cover/upload`, file)
      setCoverUrl(res.cover_url + `?t=${Date.now()}`)
      toast('自定义封面已上传', 'ok')
    } catch (e: any) {
      toast(e.message, 'err')
    } finally {
      setBusy('')
    }
  }

  const copyRichHtml = async () => {
    if (!renderedHtml) return
    try {
      if (navigator.clipboard && 'ClipboardItem' in window) {
        const htmlBlob = new Blob([renderedHtml], { type: 'text/html' })
        const textBlob = new Blob([`${title}\n\n${mdBody}`], { type: 'text/plain' })
        await navigator.clipboard.write([new ClipboardItem({ 'text/html': htmlBlob, 'text/plain': textBlob })])
        toast('已复制微信带样式富文本，可直接 Ctrl+V 粘贴到公众号后台', 'ok')
        return
      }
    } catch { /* fallback below */ }

    const div = document.createElement('div')
    div.contentEditable = 'true'
    div.style.position = 'fixed'
    div.style.left = '-9999px'
    div.innerHTML = renderedHtml
    document.body.appendChild(div)
    const range = document.createRange()
    range.selectNodeContents(div)
    const sel = window.getSelection()
    sel?.removeAllRanges()
    sel?.addRange(range)
    const ok = document.execCommand('copy')
    sel?.removeAllRanges()
    document.body.removeChild(div)
    toast(ok ? '已复制微信带样式富文本，可直接 Ctrl+V 粘贴到公众号后台' : '复制失败，请使用下载 HTML', ok ? 'ok' : 'err')
  }

  const downloadFile = (ext: 'html' | 'md') => {
    const content = ext === 'html'
      ? `<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><title>${title}</title></head><body style="max-width:680px;margin:24px auto;padding:0 16px;"><h1>${title}</h1>${renderedHtml}</body></html>`
      : `# ${title}\n\n> ${digest}\n\n${mdBody}`
    const blob = new Blob([content], { type: ext === 'html' ? 'text/html;charset=utf-8' : 'text/markdown;charset=utf-8' })
    const a = document.createElement('a')
    a.href = URL.createObjectURL(blob)
    a.download = `${(title || 'wechat-article').slice(0, 30)}.${ext}`
    a.click()
    URL.revokeObjectURL(a.href)
  }

  const pushToWechatDraft = async () => {
    if (!wid) return
    setBusy('push')
    try {
      const res = await api.post(`/api/wechat/articles/${wid}/push-draft`, {})
      await refetch()
      await refetchList()
      toast(`已成功推送到微信公众号草稿箱（media_id: ${res.media_id}）`, 'ok')
    } catch (e: any) {
      toast(e.message, 'err')
      if (String(e.message).includes('尚未配置')) setCfgOpen(true)
    } finally {
      setBusy('')
    }
  }

  const delCurrent = async () => {
    if (!wid || !window.confirm('确认删除当前公众号草稿？')) return
    await api.del(`/api/wechat/articles/${wid}?confirm=true`)
    loadedId.current = null
    setSp({})
    await refetchList()
    toast('已删除草稿', 'ok')
  }

  const themes: any[] = Array.isArray(meta?.themes) ? meta.themes : []
  const styles: any[] = Array.isArray(meta?.styles) ? meta.styles : []

  return (
    <div className="space-y-4">
      {/* Top Toolbar */}
      <div className="flex items-center justify-between gap-3 flex-wrap">
        <Stepper steps={['选材/扩写', '长文写作', '微信排版预览', '复制 / 推草稿箱']} current={renderedHtml ? 2 : 1} />
        <div className="flex items-center gap-2 flex-wrap">
          {list.length > 0 && (
            <select className="input !w-60" value={wid || ''} onChange={(e) => { loadedId.current = null; setSp({ id: e.target.value }) }}>
              {list.map((w: any) => <option key={w.id} value={w.id}>#{w.id} {w.title || '（无标题）'}</option>)}
            </select>
          )}
          <button className="btn-primary" onClick={() => setGenOpen(true)}>
            <Sparkles className="w-4 h-4" />AI 生成公众号文章
          </button>
          <button className="btn-ghost border border-line" onClick={createBlank}>
            <Plus className="w-4 h-4" />新建空白
          </button>
          <button className="btn-ghost border border-line" onClick={() => setCfgOpen(true)}>
            <Settings2 className="w-4 h-4" />公众号 API 配置
          </button>
        </div>
      </div>

      {!wid ? (
        <Card className="p-12">
          <Empty
            title="还没有公众号长文"
            desc="支持从「已有小红书作品」一键扩写、从「热点选题 / 全球情报」自动生成，或直接新建空白 Markdown 排版。"
            action={
              <div className="flex gap-2 justify-center">
                <button className="btn-primary" onClick={() => setGenOpen(true)}><Sparkles className="w-4 h-4" />AI 生成公众号文章</button>
                <button className="btn-ghost border border-line" onClick={createBlank}><Plus className="w-4 h-4" />新建空白草稿</button>
              </div>
            }
          />
        </Card>
      ) : isLoading || !art ? (
        <Loading />
      ) : (
        <div className="grid grid-cols-1 xl:grid-cols-12 gap-4 items-start">
          {/* Left: Markdown Editor & Cover & AI Assist */}
          <Card className="xl:col-span-6 p-5 space-y-4">
            <div className="flex items-center justify-between gap-2 flex-wrap">
              <div className="flex items-center gap-2">
                <span className="font-semibold text-[14px]">公众号长文编辑</span>
                <ModeBadge mode={art.gen_mode} kind="article" />
                {art.status === 'pushed_draft' && <Badge tone="ok">已推送草稿箱</Badge>}
              </div>
              <div className="flex items-center gap-2 text-[12px] text-sub">
                <span>{saveState === 'saving' ? '保存中…' : saveState === 'saved' ? '已自动保存' : '自动保存就绪'}</span>
                <button className="btn-ghost !px-2 text-risk" onClick={delCurrent} title="删除草稿"><Trash2 className="w-4 h-4" /></button>
              </div>
            </div>

            {/* Title + candidates */}
            <div className="space-y-1.5">
              <div className="flex justify-between text-[12px]"><span className="text-sub">文章标题（建议 ≤32 字）</span><span className={title.length > 64 ? 'text-risk' : 'text-sub'}>{title.length}/64</span></div>
              <input className="input font-semibold text-[15px]" value={title} onChange={(e) => onFieldChange({ title: e.target.value })} placeholder="输入公众号标题" />
              {Array.isArray(art.title_candidates) && art.title_candidates.length > 0 && (
                <div className="flex flex-wrap gap-1.5 pt-1">
                  {art.title_candidates.map((t: string, i: number) => (
                    <button key={i} onClick={() => onFieldChange({ title: t })} className="text-[11px] px-2.5 py-1 rounded-full bg-soft hover:bg-brand-50 hover:text-brand transition text-left">
                      {t}
                    </button>
                  ))}
                </div>
              )}
            </div>

            <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
              <div>
                <div className="text-[12px] text-sub mb-1">作者（≤8字）</div>
                <input className="input" value={author} onChange={(e) => onFieldChange({ author: e.target.value })} placeholder="作者名" />
              </div>
              <div className="md:col-span-2">
                <div className="flex justify-between text-[12px] mb-1"><span className="text-sub">文章摘要（分享卡片展示）</span><span className="text-sub">{digest.length}/120</span></div>
                <input className="input" value={digest} onChange={(e) => onFieldChange({ digest: e.target.value })} placeholder="一句话概括本文核心看点" />
              </div>
            </div>

            {/* AI Assist bar */}
            <div className="flex items-center gap-1.5 flex-wrap rounded-xl bg-soft/60 p-2">
              <span className="text-[12px] text-sub px-1.5 flex items-center gap-1"><Wand2 className="w-3.5 h-3.5 text-brand" />AI 助手：</span>
              {[
                ['optimize_title', '优化标题与摘要'],
                ['de_ai_rewrite', '去 AI 味改写'],
                ['polish_structure', '增强排版结构'],
                ['expand_depth', '深化案例内容'],
              ].map(([act, label]) => (
                <button key={act} disabled={!!busy} onClick={() => runAssist(act)} className="btn-ghost !h-7 !px-2.5 !text-[12px] bg-card border border-line/70">
                  {busy === act ? <Spinner className="w-3 h-3" /> : label}
                </button>
              ))}
            </div>

            {assistOut && (
              <div className="rounded-xl border border-brand/30 bg-brand-50/50 dark:bg-brand/10 p-3 space-y-2 text-[13px]">
                <div className="flex items-center justify-between font-medium text-brand">
                  <span>AI 建议（确认后再应用，不会覆盖原稿）</span>
                  <button className="text-[12px] text-sub hover:text-ink" onClick={() => setAssistOut(null)}>关闭</button>
                </div>
                {Array.isArray(assistOut.titles) && (
                  <div className="space-y-1.5">
                    <div className="flex flex-wrap gap-1.5">
                      {assistOut.titles.map((t: string, i: number) => (
                        <button key={i} onClick={() => onFieldChange({ title: t })} className="text-[12px] px-2.5 py-1 rounded-lg bg-card border border-line hover:border-brand">{t}</button>
                      ))}
                    </div>
                    {assistOut.digest && (
                      <button onClick={() => onFieldChange({ digest: assistOut.digest })} className="text-[12px] text-brand underline">应用推荐摘要：{assistOut.digest}</button>
                    )}
                  </div>
                )}
                {assistOut.markdown_body && (
                  <div className="space-y-2">
                    {Array.isArray(assistOut.changes) && assistOut.changes.length > 0 && <div className="text-[12px] text-sub">改动要点：{assistOut.changes.join('；')}</div>}
                    <pre className="max-h-48 overflow-auto whitespace-pre-wrap text-[12px] bg-card p-2.5 rounded-lg border border-line">{assistOut.markdown_body}</pre>
                    <button className="btn-primary !h-8 !text-[12px]" onClick={() => { onFieldChange({ mdBody: assistOut.markdown_body }); setAssistOut(null); toast('已应用 AI 改写内容', 'ok') }}>
                      一键应用到正文
                    </button>
                  </div>
                )}
              </div>
            )}

            {/* Quick Markdown Toolbar */}
            <div className="space-y-1.5">
              <div className="flex items-center justify-between flex-wrap gap-1">
                <div className="flex items-center gap-1 flex-wrap">
                  {[
                    ['H2', '\n## 小节标题\n'],
                    ['H3', '\n### 子标题\n'],
                    ['加粗', '', ['**', '**']],
                    ['高亮', '', ['==', '==']],
                    ['金句引用', '\n> 核心观点：\n'],
                    ['列表', '\n- 要点一\n- 要点二\n'],
                    ['表格', '\n| 维度 | 方案A | 方案B |\n| --- | --- | --- |\n| 特点 | 速度快 | 成本低 |\n'],
                    ['代码块', '\n```python\nprint("hello")\n```\n'],
                    ['分割线', '\n---\n'],
                  ].map(([lbl, snip, wrap]: any) => (
                    <button key={lbl} type="button" onClick={() => insertMd(snip, wrap)} className="text-[11px] px-2 py-1 rounded-md bg-soft hover:bg-brand-50 hover:text-brand font-medium">
                      {lbl}
                    </button>
                  ))}
                </div>
                <span className="text-[12px] text-sub">{wordCount} 字 · 约 {readMin} 分钟阅读</span>
              </div>
              <textarea
                ref={mdRef}
                rows={18}
                className="input font-mono text-[13px] leading-relaxed"
                value={mdBody}
                onChange={(e) => onFieldChange({ mdBody: e.target.value })}
                placeholder="支持标准 Markdown：## 小标题、> 金句引用、**加粗**、==高亮==、表格、代码块、[链接](https://...)"
              />
            </div>

            {/* 2.35:1 Cover Image */}
            <div className="rounded-xl border border-line/80 p-3 space-y-2.5">
              <div className="flex items-center justify-between flex-wrap gap-2">
                <div className="text-[13px] font-medium">公众号头条封面（900×383 · 2.35:1）</div>
                <div className="flex items-center gap-1.5">
                  <button disabled={!!busy} className="btn-ghost !h-8 !px-2.5 !text-[12px] border border-line" onClick={() => genCover('procedural')}>
                    {busy === 'cover_procedural' ? <Spinner className="w-3 h-3" /> : <RefreshCw className="w-3.5 h-3.5" />}主题排版封面
                  </button>
                  <button disabled={!!busy} className="btn-ghost !h-8 !px-2.5 !text-[12px] border border-line" onClick={() => genCover('ai_bg')}>
                    {busy === 'cover_ai_bg' ? <Spinner className="w-3 h-3" /> : <Sparkles className="w-3.5 h-3.5" />}AI 配图封面
                  </button>
                  <button disabled={!!busy} className="btn-ghost !h-8 !px-2.5 !text-[12px] border border-line" onClick={() => fileRef.current?.click()}>
                    <Upload className="w-3.5 h-3.5" />上传
                  </button>
                  <input ref={fileRef} type="file" accept="image/*" className="hidden" onChange={(e) => e.target.files?.[0] && uploadCover(e.target.files[0])} />
                </div>
              </div>
              {coverUrl ? (
                <img src={coverUrl} alt="封面预览" className="w-full aspect-[900/383] object-cover rounded-lg border border-line" />
              ) : (
                <div className="w-full aspect-[900/383] rounded-lg bg-soft/60 grid place-items-center text-[12px] text-sub">暂无封面图，可点击右上生成或上传</div>
              )}
            </div>
          </Card>

          {/* Right: Live WeChat Phone Preview & Export/Push */}
          <Card className="xl:col-span-6 p-5 space-y-4">
            <div className="flex items-center justify-between gap-2 flex-wrap">
              <div className="flex items-center gap-2">
                <span className="font-semibold text-[14px]">微信排版实时预览</span>
                {art.ai_taste && (
                  <Badge tone={art.ai_taste.level === 'low' ? 'ok' : art.ai_taste.level === 'medium' ? 'warn' : 'risk'}>
                    AI 味 {art.ai_taste.score} 分
                  </Badge>
                )}
              </div>
              <div className="flex items-center gap-1.5">
                <button className={cn('btn-ghost !h-8 !px-2.5', previewWidth === 'mobile' && 'bg-brand-50 text-brand')} onClick={() => setPreviewWidth('mobile')} title="手机预览">
                  <Smartphone className="w-4 h-4" />
                </button>
                <button className={cn('btn-ghost !h-8 !px-2.5', previewWidth === 'wide' && 'bg-brand-50 text-brand')} onClick={() => setPreviewWidth('wide')} title="宽屏预览">
                  <Monitor className="w-4 h-4" />
                </button>
              </div>
            </div>

            {/* Theme & Typography Controls */}
            <div className="rounded-xl bg-soft/60 p-3 space-y-2.5">
              <div className="flex items-center gap-1.5 flex-wrap">
                {themes.map((t: any) => (
                  <button
                    key={t.key}
                    onClick={() => onFieldChange({ theme: t.key, accentColor: '' })}
                    className={cn(
                      'flex items-center gap-1.5 px-2.5 py-1 rounded-full text-[12px] border transition',
                      theme === t.key ? 'bg-card border-brand text-brand font-medium shadow-sm' : 'border-transparent hover:bg-card'
                    )}
                    title={t.desc}
                  >
                    <span className="w-2.5 h-2.5 rounded-full" style={{ backgroundColor: t.primary }} />
                    {t.name}
                  </button>
                ))}
              </div>
              <div className="flex items-center justify-between gap-3 flex-wrap text-[12px]">
                <div className="flex items-center gap-1.5">
                  <span className="text-sub">强调色：</span>
                  {ACCENT_PRESETS.map((c) => (
                    <button
                      key={c || 'default'}
                      onClick={() => onFieldChange({ accentColor: c })}
                      className={cn('w-5 h-5 rounded-full border flex items-center justify-center text-[10px]', accentColor === c ? 'ring-2 ring-brand ring-offset-1' : 'border-line')}
                      style={{ backgroundColor: c || 'transparent' }}
                      title={c || '跟随主题默认'}
                    >
                      {!c && '默'}
                    </button>
                  ))}
                </div>
                <div className="flex items-center gap-3">
                  <label className="flex items-center gap-1 text-sub">
                    字号
                    <select className="input !h-7 !py-0 !w-20" value={fontSize} onChange={(e) => onFieldChange({ fontSize: Number(e.target.value) })}>
                      {[14, 15, 16, 17].map((s) => <option key={s} value={s}>{s}px</option>)}
                    </select>
                  </label>
                  <label className="flex items-center gap-1.5 cursor-pointer text-sub">
                    <input type="checkbox" checked={showFootnotes} onChange={(e) => onFieldChange({ showFootnotes: e.target.checked })} />
                    外链转脚注
                  </label>
                </div>
              </div>
            </div>

            {/* Copy / Push Action Bar */}
            <div className="flex items-center gap-2 flex-wrap">
              <button className="btn-primary flex-1 justify-center" onClick={copyRichHtml}>
                <Copy className="w-4 h-4" />一键复制微信富文本
              </button>
              <button disabled={!!busy} className="btn-ghost border border-brand/40 text-brand hover:bg-brand-50" onClick={pushToWechatDraft}>
                {busy === 'push' ? <Spinner className="w-4 h-4" /> : <Send className="w-4 h-4" />}推送微信草稿箱
              </button>
              <button className="btn-ghost border border-line !px-2.5" onClick={() => downloadFile('html')} title="导出 HTML">
                <Download className="w-4 h-4" />HTML
              </button>
              <button className="btn-ghost border border-line !px-2.5" onClick={() => downloadFile('md')} title="导出 Markdown">
                <FileText className="w-4 h-4" />MD
              </button>
            </div>

            {art.last_push_error && (
              <div className="rounded-xl bg-risk/10 border border-risk/30 p-2.5 text-[12px] text-risk flex items-start gap-2">
                <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" />
                <span>最近推送失败：{art.last_push_error}</span>
              </div>
            )}

            {/* Simulated WeChat Article Canvas */}
            <div className="rounded-2xl bg-[#F3F4F6] dark:bg-black/30 p-4 flex justify-center">
              <div className={cn('bg-white text-[#1F2937] rounded-2xl shadow-sm border border-black/5 overflow-hidden transition-all w-full', previewWidth === 'mobile' ? 'max-w-[410px]' : 'max-w-full')}>
                {coverUrl && <img src={coverUrl} alt="" className="w-full aspect-[900/383] object-cover" />}
                <div className="p-5">
                  <h1 className="text-[20px] font-bold leading-snug text-[#111827]">{title || '未命名公众号文章'}</h1>
                  <div className="mt-2 mb-5 text-[12px] text-[#6B7280] flex items-center gap-2">
                    <span className="text-[#576B95] font-medium">{author || 'AI创作者'}</span>
                    <span>·</span>
                    <span>约 {readMin} 分钟阅读</span>
                  </div>
                  <div className="wechat-preview-body" dangerouslySetInnerHTML={{ __html: renderedHtml }} />
                </div>
              </div>
            </div>
          </Card>
        </div>
      )}

      {/* AI Generate Modal */}
      {genOpen && (
        <div className="fixed inset-0 z-50 bg-black/40 backdrop-blur-sm grid place-items-center p-4">
          <Card className="w-full max-w-xl p-5 space-y-4">
            <div className="flex items-center justify-between">
              <div className="font-semibold text-[15px] flex items-center gap-2"><BookOpen className="w-4 h-4 text-brand" />AI 生成公众号长文</div>
              <button className="btn-ghost !px-2" onClick={() => setGenOpen(false)}>关闭</button>
            </div>

            <div className="grid grid-cols-4 gap-1.5 bg-soft p-1 rounded-xl text-[12px]">
              {[
                ['xhs', '小红书作品扩写'],
                ['topic', '热点选题生成'],
                ['intel', '全球情报生成'],
                ['custom', '自定义主题'],
              ].map(([k, lbl]: any) => (
                <button key={k} onClick={() => { setGenTab(k); setGenSourceId('') }} className={cn('py-1.5 rounded-lg font-medium transition', genTab === k ? 'bg-card text-brand shadow-sm' : 'text-sub')}>
                  {lbl}
                </button>
              ))}
            </div>

            {genTab === 'xhs' && (
              <div>
                <div className="text-[12px] text-sub mb-1">选择已有小红书作品（自动扩写为 1500+ 字深度公众号长文）</div>
                <select className="input" value={genSourceId} onChange={(e) => setGenSourceId(e.target.value)}>
                  <option value="">-- 请选择作品 --</option>
                  {xhsList.map((a: any) => <option key={a.id} value={a.id}>#{a.id} {a.title || '（无标题）'}</option>)}
                </select>
              </div>
            )}
            {genTab === 'topic' && (
              <div>
                <div className="text-[12px] text-sub mb-1">选择热点选题</div>
                <select className="input" value={genSourceId} onChange={(e) => setGenSourceId(e.target.value)}>
                  <option value="">-- 请选择选题 --</option>
                  {topicList.map((t: any) => <option key={t.id} value={t.id}>[{t.score}分] {t.title}</option>)}
                </select>
              </div>
            )}
            {genTab === 'intel' && (
              <div>
                <div className="text-[12px] text-sub mb-1">选择全球 AI 情报条目</div>
                <select className="input" value={genSourceId} onChange={(e) => setGenSourceId(e.target.value)}>
                  <option value="">-- 请选择情报 --</option>
                  {intelList.map((it: any) => <option key={it.id} value={it.id}>[{it.source_name}] {it.title}</option>)}
                </select>
              </div>
            )}
            {genTab === 'custom' && (
              <div>
                <div className="text-[12px] text-sub mb-1">输入主题、核心观点或素材要点</div>
                <textarea rows={4} className="input" value={genCustomTopic} onChange={(e) => setGenCustomTopic(e.target.value)} placeholder="例如：拆解个人开发者用 Claude Code + Cursor 做 SaaS 的真实盈利路径..." />
              </div>
            )}

            <div className="grid grid-cols-2 gap-3">
              <div>
                <div className="text-[12px] text-sub mb-1">长文体裁</div>
                <select className="input" value={genStyle} onChange={(e) => setGenStyle(e.target.value)}>
                  {styles.map((s: any) => <option key={s.key} value={s.key}>{s.name}</option>)}
                </select>
              </div>
              <div>
                <div className="text-[12px] text-sub mb-1">默认排版主题</div>
                <select className="input" value={genTheme} onChange={(e) => setGenTheme(e.target.value)}>
                  {themes.map((t: any) => <option key={t.key} value={t.key}>{t.name}</option>)}
                </select>
              </div>
            </div>

            <div className="flex justify-end gap-2 pt-2">
              <button className="btn-ghost" onClick={() => setGenOpen(false)}>取消</button>
              <button
                className="btn-primary"
                disabled={busy === 'gen' || (genTab !== 'custom' ? !genSourceId : !genCustomTopic.trim())}
                onClick={handleGenerate}
              >
                {busy === 'gen' ? <><Spinner className="w-4 h-4" />生成中（约15秒）…</> : '开始生成'}
              </button>
            </div>
          </Card>
        </div>
      )}

      {/* WeChat Official Account API Config Drawer */}
      <Drawer open={cfgOpen} onClose={() => setCfgOpen(false)} title="微信公众号草稿箱 API 配置（可选）">
        <div className="space-y-4 text-[13px]">
          <div className="rounded-xl bg-soft/70 p-3 text-[12px] text-sub leading-relaxed">
            个人未认证订阅号如无草稿箱 API 权限，可直接使用右侧<strong>「一键复制微信富文本」</strong>粘贴到公众号后台。如需一键推送草稿箱，请登录 mp.weixin.qq.com → 设置与开发 → 基本配置获取 AppID / AppSecret，并添加本机出口 IP 至 IP 白名单。
          </div>
          <div>
            <div className="label">AppID</div>
            <input className="input" value={mpCfg.app_id} onChange={(e) => setMpCfg({ ...mpCfg, app_id: e.target.value })} placeholder="wx..." />
          </div>
          <div>
            <div className="label">AppSecret {mpCfg.secret_configured && <span className="text-ok font-normal">（已配置：{mpCfg.secret_masked}）</span>}</div>
            <input type="password" className="input" value={mpCfg.app_secret} onChange={(e) => setMpCfg({ ...mpCfg, app_secret: e.target.value })} placeholder={mpCfg.secret_configured ? '留空表示保持现有密钥不变' : '输入 AppSecret'} />
          </div>
          <div>
            <div className="label">默认作者名（≤8字）</div>
            <input className="input" value={mpCfg.default_author} onChange={(e) => setMpCfg({ ...mpCfg, default_author: e.target.value })} placeholder="AI创作者" />
          </div>
          <label className="flex items-center gap-2 cursor-pointer">
            <input type="checkbox" checked={!!mpCfg.show_cover_pic} onChange={(e) => setMpCfg({ ...mpCfg, show_cover_pic: e.target.checked ? 1 : 0 })} />
            <span>正文顶部显示封面图</span>
          </label>
          <label className="flex items-center gap-2 cursor-pointer">
            <input type="checkbox" checked={!!mpCfg.need_open_comment} onChange={(e) => setMpCfg({ ...mpCfg, need_open_comment: e.target.checked ? 1 : 0 })} />
            <span>默认开启文章留言</span>
          </label>
          <div className="flex gap-2 pt-2">
            <button className="btn-primary flex-1 justify-center" onClick={async () => {
              await api.put('/api/wechat/config', mpCfg)
              await loadConfig()
              toast('公众号配置已保存', 'ok')
            }}>保存配置</button>
            <button className="btn-ghost border border-line" onClick={async () => {
              await api.put('/api/wechat/config', mpCfg)
              const r = await api.post('/api/wechat/config/test', {})
              toast(r.message, r.ok ? 'ok' : 'err')
            }}>测试连通</button>
          </div>
        </div>
      </Drawer>
    </div>
  )
}
