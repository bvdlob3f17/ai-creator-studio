import { useEffect, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { Wand2, RefreshCw, Download, Archive, ArrowUp, ArrowDown, Plus, Trash2, Upload, Send, Image as ImgIcon } from 'lucide-react'
import { api, withAuthToken } from '../../services/api'
import { useUI } from '../../stores/ui'
import { Badge, Card, ConfirmModal, Empty, Loading, ModeBadge, Spinner, cn } from '../../components/ui'
import PhonePreview from '../../components/PhonePreview'

export default function VisualStudioPage() {
  const [sp, setSp] = useSearchParams()
  const nav = useNavigate()
  const qc = useQueryClient()
  const { toast, track } = useUI()

  const { data: articles = [] } = useQuery({ queryKey: ['articles'], queryFn: () => api.get('/api/articles') })
  const aid = sp.get('article') ? Number(sp.get('article')) : (articles[0]?.id || null)

  const { data: art } = useQuery({ queryKey: ['article', aid], queryFn: () => api.get(`/api/articles/${aid}`), enabled: !!aid })
  const { data: slides = [], isLoading, refetch } = useQuery({ queryKey: ['slides', aid], queryFn: () => api.get(`/api/visuals/articles/${aid}`), enabled: !!aid })
  const { data: templates = [] } = useQuery({ queryKey: ['vis-tpl'], queryFn: () => api.get('/api/visuals/templates') })
  const { data: providers = [] } = useQuery({ queryKey: ['vis-prov'], queryFn: () => api.get('/api/visuals/providers') })

  const [tpl, setTpl] = useState('memo_note')
  const [count, setCount] = useState(6)
  const [renderMode, setRenderMode] = useState<'pure_note' | 'photo_card' | 'full_bg'>('pure_note')
  const [coverOnlyBg, setCoverOnlyBg] = useState(true)
  const [bgPrompt, setBgPrompt] = useState('')
  const [promptLoading, setPromptLoading] = useState(false)
  const [provId, setProvId] = useState<number | ''>('')
  const [idx, setIdx] = useState(0)
  const [delId, setDelId] = useState<number | null>(null)
  const [busy, setBusy] = useState('')

  // active slide edit state
  const cur = slides[idx] || slides[0]
  const [sTitle, setSTitle] = useState('')
  const [sSub, setSSub] = useState('')
  const [sPts, setSPts] = useState('')
  const [sMetric, setSMetric] = useState('')
  const [sCallout, setSCallout] = useState('')
  const [sSwipe, setSSwipe] = useState('')
  const [sLayoutMode, setSLayoutMode] = useState('pure_note')
  const [sScale, setSScale] = useState(1)
  const [sAccent, setSAccent] = useState('#D97706')

  useEffect(() => { if (art?.visual_template) setTpl(art.visual_template) }, [art?.id])
  useEffect(() => {
    if (!cur) return
    setSTitle(cur.spec?.title || '')
    setSSub(cur.spec?.subtitle || '')
    setSPts((cur.spec?.points || []).join('\n'))
    setSMetric(cur.spec?.metric?.value ? `${cur.spec.metric.value}|${cur.spec.metric.label || ''}` : '')
    setSCallout(cur.spec?.callout || '')
    setSSwipe(cur.spec?.swipe_hint || '')
    setSLayoutMode(cur.spec?.layout_mode || 'pure_note')
    setSScale(cur.spec?.font_scale || 1)
    setSAccent(cur.spec?.accent || (cur.template === 'case_breakdown' ? '#BE123C' : cur.template === 'memo_note' ? '#D97706' : '#6D5EF5'))
  }, [cur?.id, cur?.version])

  const loadPromptPreview = async (mode: 'photo_card' | 'full_bg' = renderMode === 'full_bg' ? 'full_bg' : 'photo_card') => {
    if (!aid) return
    setPromptLoading(true)
    try {
      const r = await api.get(`/api/visuals/articles/${aid}/prompt-preview?template=${encodeURIComponent(tpl)}&render_mode=${mode}`)
      setBgPrompt(r.prompt || '')
    } catch (e: any) { toast(e.message, 'err') } finally { setPromptLoading(false) }
  }

  useEffect(() => {
    if (aid && renderMode !== 'pure_note') {
      loadPromptPreview(renderMode)
    }
  }, [aid, renderMode, tpl])

  const generateAll = async () => {
    if (!aid) return
    try {
      const r = await api.post(`/api/visuals/articles/${aid}/generate-set`, {
        template: tpl,
        n: count,
        render_mode: renderMode,
        use_ai_bg: renderMode !== 'pure_note',
        bg_prompt: bgPrompt,
        cover_only_bg: coverOnlyBg,
        image_cfg_id: provId || null,
        background: true,
      })
      toast('正在生成并排版 1080×1440 图片…')
      track('图片生成', r.run_id, () => { setIdx(0); refetch(); qc.invalidateQueries({ queryKey: ['articles'] }) })
    } catch (e: any) { toast(e.message, 'err') }
  }

  const saveSlide = async () => {
    if (!cur) return
    setBusy('save')
    try {
      const [mVal, mLab] = sMetric.split('|')
      await api.patch(`/api/visuals/images/${cur.id}`, {
        title: sTitle, subtitle: sSub, points: sPts.split('\n').map((x) => x.trim()).filter(Boolean),
        metric: mVal?.trim() ? { value: mVal.trim(), label: (mLab || '').trim() } : {},
        callout: sCallout, swipe_hint: sSwipe, layout_mode: sLayoutMode, font_scale: sScale, accent: sAccent, template: tpl,
      })
      await refetch(); toast('已重新排版渲染', 'ok')
    } catch (e: any) { toast(e.message, 'err') } finally { setBusy('') }
  }

  const move = async (pos: number, dir: -1 | 1) => {
    const arr = [...slides]
    const n = pos + dir
    if (n < 0 || n >= arr.length) return
    ;[arr[pos], arr[n]] = [arr[n], arr[pos]]
    setBusy('order')
    await api.post(`/api/visuals/articles/${aid}/reorder`, { ordered_ids: arr.map((x: any) => x.id) })
    setIdx(n); await refetch(); setBusy('')
  }

  if (!aid) return <Card className="p-10"><Empty title="暂无作品" desc="请先在「AI 创作中心」创建一篇作品。" /></Card>
  const imgUrls = slides.filter((s: any) => s.url).map((s: any) => withAuthToken(s.url))

  return (
    <div className="space-y-4">
      {/* Top toolbar */}
      <Card className="p-4 space-y-3">
        <div className="flex flex-wrap items-center gap-3">
          <select className="input !w-56" value={aid} onChange={(e) => { setIdx(0); setSp({ article: e.target.value }) }}>
            {articles.map((a: any) => <option key={a.id} value={a.id}>#{a.id} {a.title || '（无标题）'}</option>)}
          </select>
          <select className="input !w-48" value={tpl} onChange={(e) => setTpl(e.target.value)}>
            {templates.map((t: any) => <option key={t.key} value={t.key}>{t.name}</option>)}
          </select>
          <select className="input !w-24" value={count} onChange={(e) => setCount(Number(e.target.value))}>
            {[2, 3, 4, 5, 6, 7, 8].map((n) => <option key={n} value={n}>{n} 张</option>)}
          </select>
          <select className="input !w-56" value={renderMode} onChange={(e) => setRenderMode(e.target.value as any)}>
            <option value="pure_note">纯手记排版（推荐 · 0 AI识图风险）</option>
            <option value="photo_card">实拍封面图 + 手记内页（高点击）</option>
            <option value="full_bg">全幅自然氛围背景</option>
          </select>
          {renderMode !== 'pure_note' && (
            <select className="input !w-44" value={provId} onChange={(e) => setProvId(e.target.value ? Number(e.target.value) : '')}>
              <option value="">默认图像服务</option>
              {providers.map((p: any) => <option key={p.id} value={p.id}>{p.name}{p.key_configured ? '' : ' (未配密钥)'}</option>)}
            </select>
          )}
          <button className="btn-primary" onClick={generateAll}><Wand2 className="w-4 h-4" />{slides.length ? '重新生成整组' : '一键生成图文'}</button>
          <div className="ml-auto flex items-center gap-2">
            {slides.length > 0 && <a href={withAuthToken(`/api/visuals/articles/${aid}/export-zip`)} className="btn-outline"><Archive className="w-4 h-4" />批量导出 ZIP</a>}
            <button className="btn-coral" onClick={() => nav(`/publishing?article=${aid}`)}><Send className="w-4 h-4" />前往发布工作台</button>
          </div>
        </div>

        {renderMode !== 'pure_note' && (
          <div className="pt-3 border-t border-line/60 space-y-2 text-[12px]">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-3">
                <span className="font-semibold">生图提示词（已优化为 35mm 自然实拍风，杜绝科技感霓虹/水印，可自定义修改）</span>
                <label className="flex items-center gap-1.5 cursor-pointer text-sub">
                  <input type="checkbox" checked={coverOnlyBg} onChange={(e) => setCoverOnlyBg(e.target.checked)} />
                  仅给封面生图，内页保持白纸排版
                </label>
              </div>
              <button className="btn-ghost !h-7 !px-2 text-[11px]" disabled={promptLoading} onClick={() => loadPromptPreview(renderMode)}>
                {promptLoading ? <Spinner /> : <RefreshCw className="w-3 h-3" />}重新生成提示词
              </button>
            </div>
            <textarea className="textarea h-16 text-[12px]" value={bgPrompt} onChange={(e) => setBgPrompt(e.target.value)} placeholder="输入或编辑自然实拍风生图提示词…" />
          </div>
        )}
      </Card>

      {isLoading ? <Loading /> : !slides.length ? (
        <Card className="p-10"><Empty icon={<ImgIcon className="w-6 h-6" />} title="尚未生成图片" desc={tpl === 'memo_note' || tpl === 'editorial_paper' || tpl === 'case_breakdown' ? '推荐使用「备忘录手记风 / 极简白纸排版」（1080×1440 竖版 3:4，无 AI 背景底图、无营销水印），点击上方「一键生成图文」即可排版。' : '选择视觉模板（默认 6 张 · 1080×1440 竖版 3:4，本地中文字体精确排版），点击上方「一键生成图文」。'} /></Card>
      ) : (
        <div className="grid grid-cols-1 xl:grid-cols-12 gap-4 items-start">
          {/* Left filmstrip */}
          <Card className="xl:col-span-3 p-3 space-y-2.5">
            <div className="flex items-center justify-between px-1">
              <span className="font-semibold text-[13px]">页面列表（{slides.length}/8）</span>
              <button className="btn-ghost !h-7 !px-2 text-[12px]" onClick={async () => { await api.post(`/api/visuals/articles/${aid}/slides`, { role: 'tech' }); refetch() }}><Plus className="w-3.5 h-3.5" />加页</button>
            </div>
            <div className="grid grid-cols-2 xl:grid-cols-2 gap-2">
              {slides.map((s: any, i: number) => (
                <div key={s.id} onClick={() => setIdx(i)} className={cn('rounded-xl border p-1.5 cursor-pointer transition relative', i === idx ? 'border-brand ring-2 ring-brand/20' : 'border-line hover:border-brand/40')}>
                  <div className="bg-soft rounded-lg overflow-hidden" style={{ aspectRatio: '3/4' }}>
                    {s.url ? <img src={withAuthToken(s.url)} className="w-full h-full object-cover" alt="" /> : <div className="w-full h-full grid place-items-center text-[11px] text-risk p-1">{s.status}</div>}
                  </div>
                  <div className="flex items-center justify-between mt-1 px-0.5 text-[11px]">
                    <span className="truncate font-medium">{i + 1}. {s.role_name}</span>
                    <div className="flex">
                      <button onClick={(e) => { e.stopPropagation(); move(i, -1) }} className="hover:text-brand"><ArrowUp className="w-3 h-3" /></button>
                      <button onClick={(e) => { e.stopPropagation(); move(i, 1) }} className="hover:text-brand"><ArrowDown className="w-3 h-3" /></button>
                    </div>
                  </div>
                </div>
              ))}
            </div>
          </Card>

          {/* Center Phone Preview */}
          <Card className="xl:col-span-5 p-5 flex flex-col items-center gap-3">
            <div className="flex items-center gap-2 self-stretch justify-between text-[12px] text-sub">
              <span>小红书手机预览 · {cur?.width}×{cur?.height}</span>
              <div className="flex items-center gap-1.5">
                <ModeBadge mode={cur?.bg_mode} kind="bg" />
                {cur?.url && <a href={withAuthToken(`/api/visuals/images/${cur.id}/download`)} className="btn-outline !h-7 text-[12px]"><Download className="w-3.5 h-3.5" />下载单张</a>}
              </div>
            </div>
            <PhonePreview title={art?.title || ''} body={art?.body || ''} hashtags={art?.hashtags || []} images={imgUrls} index={idx} onIndex={setIdx} />
            {cur?.error && <div className="text-[12px] text-amber-600 bg-warn/10 px-3 py-1.5 rounded-lg w-full">{cur.error}</div>}
          </Card>

          {/* Right Slide Editor */}
          {cur && (
            <Card className="xl:col-span-4 p-4 space-y-3">
              <div className="flex items-center justify-between">
                <span className="font-semibold text-[14px]">编辑第 {idx + 1} 页（{cur.role_name}）</span>
                <div className="flex gap-1">
                  <button className="btn-ghost !h-7 !px-2" title="重新渲染此页" onClick={async () => { await api.post(`/api/visuals/images/${cur.id}/regenerate`); refetch() }}><RefreshCw className="w-3.5 h-3.5" /></button>
                  <button className="btn-ghost !h-7 !px-2 text-risk" onClick={() => setDelId(cur.id)}><Trash2 className="w-3.5 h-3.5" /></button>
                </div>
              </div>
              <div><label className="label">主标题</label><input className="input" value={sTitle} onChange={(e) => setSTitle(e.target.value)} /></div>
              <div><label className="label">副标题 / 钩子</label><input className="input" value={sSub} onChange={(e) => setSSub(e.target.value)} /></div>
              {cur.role !== 'cover' && <div><label className="label">要点（每行 1 条，支持「短标签｜核心内容」自动高亮小标题）</label><textarea className="textarea h-28" value={sPts} onChange={(e) => setSPts(e.target.value)} /></div>}
              <div><label className="label">突出数字（格式：数字|说明，如 11.7万|对标累计点赞）</label><input className="input" value={sMetric} onChange={(e) => setSMetric(e.target.value)} /></div>
              {cur.role === 'cover' ? (
                <>
                  <div>
                    <label className="label">封面构图方式（上传本地实拍图推荐用「上图下字实拍卡」）</label>
                    <select className="input" value={sLayoutMode} onChange={(e) => setSLayoutMode(e.target.value)}>
                      <option value="pure_note">纯文字手记（无配图）</option>
                      <option value="photo_card">上图下字实拍卡（小红书杂志风）</option>
                      <option value="full_bg">全幅背景图 + 遮罩文字</option>
                    </select>
                  </div>
                  <div><label className="label">封面左滑引导条</label><input className="input" value={sSwipe} onChange={(e) => setSSwipe(e.target.value)} placeholder="例如：往左滑看笔记 →" /></div>
                </>
              ) : (
                <div><label className="label">底部强调 / 避坑提醒条（可选）</label><input className="input" value={sCallout} onChange={(e) => setSCallout(e.target.value)} placeholder="例如：避坑提醒：先跑通最小交付再放大" /></div>
              )}
              <div className="grid grid-cols-2 gap-3">
                <div><label className="label">字号缩放 ({sScale}x)</label><input type="range" min="0.7" max="1.3" step="0.05" value={sScale} onChange={(e) => setSScale(Number(e.target.value))} className="w-full" /></div>
                <div><label className="label">强调色</label><div className="flex items-center gap-2"><input type="color" value={sAccent} onChange={(e) => setSAccent(e.target.value)} className="h-9 w-12 rounded cursor-pointer border border-line" /><span className="text-[12px] text-sub">{sAccent}</span></div></div>
              </div>
              <div className="flex items-center gap-2">
                <label className="btn-outline cursor-pointer flex-1"><Upload className="w-4 h-4" />替换本页背景图<input type="file" accept="image/*" className="hidden" onChange={async (e) => { const f = e.target.files?.[0]; if (f) { await api.upload(`/api/visuals/images/${cur.id}/upload-bg`, f); refetch(); toast('已替换背景并重新排版', 'ok') } }} /></label>
                {cur.bg_mode !== 'procedural' && <button className="btn-ghost" onClick={async () => { await api.del(`/api/visuals/images/${cur.id}/bg`); refetch() }}>清除背景</button>}
              </div>
              <button className="btn-primary w-full" disabled={busy === 'save'} onClick={saveSlide}>{busy === 'save' ? <Spinner /> : null}保存并重新渲染本页</button>
            </Card>
          )}
        </div>
      )}

      <ConfirmModal open={!!delId} onClose={() => setDelId(null)} title="删除这一页" danger confirmText="确认删除"
        onConfirm={async () => { await api.del(`/api/visuals/images/${delId}?confirm=true`); setDelId(null); setIdx(0); refetch() }}>删除后将重新编号剩余页面，确定继续吗？</ConfirmModal>
    </div>
  )
}
