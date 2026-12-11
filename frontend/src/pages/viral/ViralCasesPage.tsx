import { useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useNavigate } from 'react-router-dom'
import { TrendingUp, Globe2, Plus, Sparkles, Search, Trash2, ExternalLink, CheckSquare, Square, FileText, Heart, Star, MessageCircle, ShieldAlert, Upload, RefreshCw, Film, Image as ImgIcon, Link2, Copy } from 'lucide-react'
import { api, qs } from '../../services/api'
import { useUI } from '../../stores/ui'
import { Badge, Card, ConfirmModal, Drawer, Empty, Loading, Modal, PageHeader, Spinner, Tabs, cn } from '../../components/ui'

const PRESET_KW = ['AI 开发 app 赚钱', 'AI 小程序变现', 'AI 副业变现', 'AI Agent 赚钱', '独立开发 AI']
const SORTS = [
  ['most_liked', '最多点赞'],
  ['most_commented', '最多评论'],
  ['most_collected', '最多收藏'],
]
const ANGLES = [
  ['essence_playbook', '爆款精华提纯 + 实操落地SOP（推荐）'],
  ['balanced_roundup', '爆款合集 + 理性落地拆解'],
  ['monetization_compare', '盈利模式横向对比'],
  ['step_by_step_playbook', '3 步实操复刻指南'],
  ['myth_busting', '技术博主冷静避坑'],
]

export default function ViralCasesPage() {
  const nav = useNavigate()
  const qc = useQueryClient()
  const { toast } = useUI()

  const [kw, setKw] = useState('AI 开发 app 赚钱')
  const [sortBy, setSortBy] = useState('most_liked')
  const [noteUrl, setNoteUrl] = useState('')
  const [q, setQ] = useState('')
  const [selected, setSelected] = useState<number[]>([])
  const [angle, setAngle] = useState('essence_playbook')
  const [customFocus, setCustomFocus] = useState('')
  const [busy, setBusy] = useState('')

  const [pasteOpen, setPasteOpen] = useState(false)
  const [pasteTab, setPasteTab] = useState('single')
  const [single, setSingle] = useState({ title: '', raw_content: '', note_url: '', author: '', likes: '', collects: '', comments: '', sort_by: 'most_liked' })
  const [batchText, setBatchText] = useState('')

  const [openCase, setOpenCase] = useState<any>(null)
  const [drawerTab, setDrawerTab] = useState('breakdown')
  const [delId, setDelId] = useState<number | null>(null)

  const { data: list = [], isLoading, refetch } = useQuery({
    queryKey: ['viral-cases', q],
    queryFn: () => api.get(`/api/viral/cases${qs({ q })}`),
  })

  const toggleSel = (id: number) => setSelected((s) => (s.includes(id) ? s.filter((x) => x !== id) : [...s, id]))

  const browserAction = async (path: string, label: string) => {
    setBusy(path)
    try {
      const r = await api.post(`/api/viral/browser/${path}`, { keyword: kw, sort_by: sortBy, limit: 15 })
      toast(r.message || `${label}成功${r.captured !== undefined ? `：入库 ${r.captured} 条` : ''}`, 'ok')
      refetch()
      if (r.id && r.title) setOpenCase(r)
    } catch (e: any) {
      toast(e.message, 'err')
    } finally { setBusy('') }
  }

  const submitSingle = async () => {
    setBusy('single')
    try {
      await api.post('/api/viral/cases', { ...single, keyword: kw })
      setPasteOpen(false)
      setSingle({ title: '', raw_content: '', note_url: '', author: '', likes: '', collects: '', comments: '', sort_by: 'most_liked' })
      refetch()
      toast('已录入并完成 AI 商业案例拆解', 'ok')
    } catch (e: any) { toast(e.message, 'err') } finally { setBusy('') }
  }

  const submitBatch = async () => {
    setBusy('batch')
    try {
      const r = await api.post('/api/viral/cases/batch', { raw_blob: batchText, keyword: kw, sort_by: sortBy })
      setPasteOpen(false); setBatchText(''); refetch()
      toast(`已批量导入并拆解 ${r.imported} 条爆款案例`, 'ok')
    } catch (e: any) { toast(e.message, 'err') } finally { setBusy('') }
  }

  const synthesize = async () => {
    if (!selected.length) return
    setBusy('synth')
    try {
      const r = await api.post('/api/viral/synthesize', { case_ids: selected, angle, custom_focus: customFocus })
      qc.invalidateQueries({ queryKey: ['articles'] })
      toast(
        r.llm_warning
          ? `已完成 ${r.case_count} 篇精华提纯（${r.mode === 'llm' ? '大模型' : '结构化提纯引擎'}），正在进入创作中心…`
          : `已提纯整合 ${r.case_count} 篇爆款精华与 6 页配图大纲，正在进入 AI 创作中心…`,
        'ok'
      )
      nav(`/editor?article=${r.article_id}`)
    } catch (e: any) { toast(e.message, 'err') } finally { setBusy('') }
  }

  const uploadMedia = async (cid: number, files: FileList | null) => {
    if (!files?.length) return
    setBusy('media')
    try {
      const fd = new FormData()
      Array.from(files).slice(0, 9).forEach((f) => fd.append('files', f))
      const res = await fetch(`/api/viral/cases/${cid}/upload-media`, { method: 'POST', body: fd })
      if (!res.ok) throw new Error(await res.text())
      const updated = await res.json()
      setOpenCase(updated); refetch(); setDrawerTab('media')
      toast('已完成图片/视频内容提取并更新商业拆解', 'ok')
    } catch (e: any) { toast(`媒体提取失败：${e.message}`, 'err') } finally { setBusy('') }
  }

  const reExtractMedia = async (cid: number) => {
    setBusy('media')
    try {
      const updated = await api.post(`/api/viral/cases/${cid}/extract-media`)
      setOpenCase(updated); refetch()
      toast('已重新提取媒体内容', 'ok')
    } catch (e: any) { toast(e.message, 'err') } finally { setBusy('') }
  }

  const captureByUrl = async (targetUrl: string) => {
    const u = targetUrl.trim()
    if (!u) return
    setBusy('capture-url')
    try {
      const r = await api.post('/api/viral/browser/capture-url', { url: u, keyword: kw, sort_by: sortBy })
      setOpenCase(r); setDrawerTab('media'); refetch()
      toast('已完成笔记正文、画面帧与语音对照提取', 'ok')
    } catch (e: any) { toast(e.message, 'err') } finally { setBusy('') }
  }

  return (
    <div className="space-y-5">
      <PageHeader
        title="小红书爆款分析与整合"
        desc="收集「最多点赞 / 最多评论 / 最多收藏」的 AI 变现案例 → 结构化拆解方向、做法、盈利与门槛 → 整合进入内容创作"
        actions={<button className="btn-primary" onClick={() => setPasteOpen(true)}><Plus className="w-4 h-4" />粘贴 / 批量录入爆款</button>}
      />

      {/* Channel A: Visible Browser Assisted Capture */}
      <Card className="p-5 space-y-3">
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-[13px] font-semibold">关键词与排序：</span>
          {PRESET_KW.map((k) => (
            <button key={k} onClick={() => setKw(k)} className={cn('px-2.5 h-7 rounded-full text-[12px] transition', kw === k ? 'bg-brand text-white' : 'bg-soft text-sub hover:text-ink')}>{k}</button>
          ))}
        </div>
        <div className="flex flex-wrap items-center gap-2.5">
          <input className="input flex-1 min-w-[220px]" value={kw} onChange={(e) => setKw(e.target.value)} placeholder="输入搜索关键词，例如：AI 开发 app 赚钱" />
          <select className="input !w-36" value={sortBy} onChange={(e) => setSortBy(e.target.value)}>
            {SORTS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
          </select>
          <button className="btn-outline" disabled={!!busy} onClick={() => browserAction('open-search', '打开搜索页')}>
            {busy === 'open-search' ? <Spinner /> : <Globe2 className="w-4 h-4" />}1. 打开小红书搜索页
          </button>
          <button className="btn-soft" disabled={!!busy} onClick={() => browserAction('capture-search', '提取搜索列表')}>
            {busy === 'capture-search' ? <Spinner /> : <TrendingUp className="w-4 h-4" />}2. 提取当前页高赞卡片
          </button>
          <button className="btn-soft" disabled={!!busy} onClick={() => browserAction('capture-detail', '提取笔记详情')} title="自动提取正文、轮播图片文字、以及视频口播与关键帧">
            {busy === 'capture-detail' ? <Spinner /> : <FileText className="w-4 h-4" />}3. 提取笔记详情（含图文/视频）
          </button>
        </div>
        <div className="flex flex-wrap items-center gap-2 pt-2 border-t border-line/60">
          <Link2 className="w-4 h-4 text-brand shrink-0" />
          <input className="input flex-1 min-w-[260px]" value={noteUrl} onChange={(e) => setNoteUrl(e.target.value)}
            placeholder="或直接粘贴小红书笔记链接（https://www.xiaohongshu.com/explore/...），一键提取视频帧与语音对照" />
          <button className="btn-primary" disabled={!!busy || !noteUrl.trim()} onClick={() => captureByUrl(noteUrl)}>
            {busy === 'capture-url' ? <Spinner /> : <Film className="w-4 h-4" />}提取链接（含视频帧+语音）
          </button>
        </div>
        <div className="text-[11px] text-sub flex items-center gap-1.5">
          <ShieldAlert className="w-3.5 h-3.5 text-amber-600 shrink-0" />
          安全提示：若账号曾收到小红书「疑似使用三方工具或脚本自动浏览/发布」提醒，请勿使用自动化浏览器采集主号，优先用右上角「粘贴 / 批量录入爆款」+「详情 → 上传本地视频/图片提取」（0 风控）。
        </div>
      </Card>

      {/* Multi-case Synthesis Bar */}
      {selected.length > 0 && (
        <Card className="p-4 border-brand/50 bg-brand-50/60 dark:bg-brand/15 sticky top-20 z-20 flex flex-wrap items-center gap-3">
          <Badge tone="brand">已选 {selected.length} 个案例</Badge>
          <select className="input !w-64" value={angle} onChange={(e) => setAngle(e.target.value)}>
            {ANGLES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
          </select>
          <input className="input flex-1 min-w-[200px]" placeholder="可选补充要求，例如：重点对比小程序与独立App成本…" value={customFocus} onChange={(e) => setCustomFocus(e.target.value)} />
          <button className="btn-ghost text-[12px]" onClick={() => setSelected([])}>清空选择</button>
          <button className="btn-primary" disabled={busy === 'synth'} onClick={synthesize}>
            {busy === 'synth' ? <Spinner /> : <Sparkles className="w-4 h-4" />}整合选中案例 → 进入 AI 创作中心
          </button>
        </Card>
      )}

      {/* Search & Filter */}
      <Card className="p-3 flex items-center gap-3">
        <div className="relative flex-1"><Search className="w-4 h-4 absolute left-3 top-1/2 -translate-y-1/2 text-sub" />
          <input className="input !pl-9" placeholder="筛选爆款案例标题 / 正文 / 作者…" value={q} onChange={(e) => setQ(e.target.value)} /></div>
        <span className="text-[12px] text-sub">共 {list.length} 条案例（勾选多条即可整合创作）</span>
      </Card>

      {/* Case Grid */}
      {isLoading ? <Loading /> : !list.length ? (
        <Card className="p-10">
          <Empty icon={<TrendingUp className="w-6 h-6" />} title="还没有爆款案例"
            desc="点击「1. 打开小红书搜索页」在浏览器筛选最多点赞/评论/收藏并提取，或直接点击右上「粘贴 / 批量录入爆款」让 AI 自动拆解。"
            action={<button className="btn-primary" onClick={() => setPasteOpen(true)}><Plus className="w-4 h-4" />立即录入爆款案例</button>} />
        </Card>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          {list.map((c: any) => {
            const on = selected.includes(c.id)
            const a = c.analysis || {}
            const uploadMedia = async (cid: number, files: FileList | null) => {
    if (!files?.length) return
    setBusy('media')
    try {
      const fd = new FormData()
      Array.from(files).slice(0, 9).forEach((f) => fd.append('files', f))
      const res = await fetch(`/api/viral/cases/${cid}/upload-media`, { method: 'POST', body: fd })
      if (!res.ok) throw new Error(await res.text())
      const updated = await res.json()
      setOpenCase(updated); refetch(); setDrawerTab('media')
      toast('已完成图片/视频内容提取并更新商业拆解', 'ok')
    } catch (e: any) { toast(`媒体提取失败：${e.message}`, 'err') } finally { setBusy('') }
  }

  const reExtractMedia = async (cid: number) => {
    setBusy('media')
    try {
      const updated = await api.post(`/api/viral/cases/${cid}/extract-media`)
      setOpenCase(updated); refetch()
      toast('已重新提取媒体内容', 'ok')
    } catch (e: any) { toast(e.message, 'err') } finally { setBusy('') }
  }

  const captureByUrl = async (targetUrl: string) => {
    const u = targetUrl.trim()
    if (!u) return
    setBusy('capture-url')
    try {
      const r = await api.post('/api/viral/browser/capture-url', { url: u, keyword: kw, sort_by: sortBy })
      setOpenCase(r); setDrawerTab('media'); refetch()
      toast('已完成笔记正文、画面帧与语音对照提取', 'ok')
    } catch (e: any) { toast(e.message, 'err') } finally { setBusy('') }
  }

  return (
              <Card key={c.id} className={cn('p-4 space-y-3 transition', on && 'border-brand ring-2 ring-brand/15')}>
                <div className="flex items-start gap-2.5">
                  <button onClick={() => toggleSel(c.id)} className="mt-0.5 text-brand shrink-0">
                    {on ? <CheckSquare className="w-5 h-5" /> : <Square className="w-5 h-5 text-sub" />}
                  </button>
                  <div className="flex-1 min-w-0 cursor-pointer" onClick={() => setOpenCase(c)}>
                    <div className="flex items-center gap-1.5 flex-wrap mb-1">
                      {a.direction && <Badge tone="brand">{a.direction}</Badge>}
                      <Badge tone="coral">{c.sort_label}</Badge>
                      {c.media_type === 'video' && <Badge tone="blue"><Film className="w-3 h-3" />视频{c.media_assets?.video?.duration_sec ? ` ${c.media_assets.video.duration_sec}s` : ''}</Badge>}
                      {c.media_type === 'image' && <Badge tone="gray"><ImgIcon className="w-3 h-3" />图文{c.media_assets?.images?.length ? ` ${c.media_assets.images.length}张` : ''}</Badge>}
                      {c.extracted_media_text && <Badge tone="ok">已提取媒体内容</Badge>}
                      {a.credibility_tag && <Badge tone={a.credibility_tag.includes('引流') ? 'warn' : 'ok'}>{a.credibility_tag}</Badge>}
                      {c.used_article_ids?.length > 0 && <Badge tone="blue">已整合 {c.used_article_ids.length} 次</Badge>}
                    </div>
                    <div className="font-semibold text-[15px] leading-snug">{c.title}</div>
                  </div>
                </div>

                {c.analyzed && (
                  <div className="rounded-xl bg-soft/60 p-3 text-[12px] space-y-1">
                    <div><b>干了什么：</b>{a.what_they_did || '—'}</div>
                    <div><b>盈利模式：</b>{a.monetization || '—'} · <b>收益参考：</b>{a.revenue_claim || '未披露'}</div>
                    <div className="text-sub"><b>落地门槛：</b>{a.entry_barrier || '—'}</div>
                  </div>
                )}

                <div className="flex items-center justify-between pt-2 border-t border-line/60 text-[12px] text-sub">
                  <div className="flex items-center gap-3">
                    <span className="flex items-center gap-1"><Heart className="w-3.5 h-3.5 text-coral" />{c.likes}</span>
                    <span className="flex items-center gap-1"><Star className="w-3.5 h-3.5 text-warn" />{c.collects}</span>
                    <span className="flex items-center gap-1"><MessageCircle className="w-3.5 h-3.5" />{c.comments}</span>
                    {c.author && <span className="truncate max-w-[100px]">@{c.author}</span>}
                  </div>
                  <div className="flex items-center gap-1">
                    {c.note_url && <button className="btn-soft !h-7 !px-2 text-[11px]" disabled={!!busy} onClick={() => captureByUrl(c.note_url)} title="打开此链接并提取完整图文/视频帧+语音">深度提取</button>}
                    <button className="btn-outline !h-7 !px-2 text-[11px]" onClick={async () => { const u = await api.post(`/api/viral/cases/${c.id}/analyze`); refetch(); setOpenCase(u); toast('已完成结构化拆解', 'ok') }}>AI 拆解</button>
                    <button className="btn-outline !h-7 !px-2 text-[11px]" onClick={() => setOpenCase(c)}>详情</button>
                    {c.note_url && <a href={c.note_url} target="_blank" rel="noreferrer" className="btn-ghost !h-7 !px-1.5"><ExternalLink className="w-3.5 h-3.5" /></a>}
                    <button className="btn-ghost !h-7 !px-1.5 text-risk" onClick={() => setDelId(c.id)}><Trash2 className="w-3.5 h-3.5" /></button>
                  </div>
                </div>
              </Card>
            )
          })}
        </div>
      )}

      {/* Paste / Batch Modal */}
      <Modal open={pasteOpen} onClose={() => setPasteOpen(false)} title="录入小红书爆款案例" width={640}
        footer={<><button className="btn-outline" onClick={() => setPasteOpen(false)}>取消</button>
          <button className="btn-primary" disabled={!!busy} onClick={pasteTab === 'single' ? submitSingle : submitBatch}>{busy ? <Spinner /> : null}保存并 AI 拆解</button></>}>
        <div className="space-y-4">
          <Tabs tabs={[{ key: 'single', label: '单篇粘贴' }, { key: 'batch', label: '批量导入（--- 分隔）' }]} value={pasteTab} onChange={setPasteTab} />
          {pasteTab === 'single' ? (
            <div className="space-y-3">
              <div><label className="label">笔记标题</label><input className="input" value={single.title} onChange={(e) => setSingle({ ...single, title: e.target.value })} placeholder="例如：用 Cursor 3天做个记账小程序，开通流量主月入4000" /></div>
              <div><label className="label">笔记正文（AI 将自动提取方向/做法/盈利/门槛）</label><textarea className="textarea h-32" value={single.raw_content} onChange={(e) => setSingle({ ...single, raw_content: e.target.value })} /></div>
              <div className="grid grid-cols-3 gap-2">
                <div><label className="label">点赞（支持 1.2万）</label><input className="input" value={single.likes} onChange={(e) => setSingle({ ...single, likes: e.target.value })} /></div>
                <div><label className="label">收藏</label><input className="input" value={single.collects} onChange={(e) => setSingle({ ...single, collects: e.target.value })} /></div>
                <div><label className="label">评论</label><input className="input" value={single.comments} onChange={(e) => setSingle({ ...single, comments: e.target.value })} /></div>
              </div>
              <div className="grid grid-cols-2 gap-2">
                <div><label className="label">原链接（可选）</label><input className="input" value={single.note_url} onChange={(e) => setSingle({ ...single, note_url: e.target.value })} /></div>
                <div><label className="label">来源排序</label><select className="input" value={single.sort_by} onChange={(e) => setSingle({ ...single, sort_by: e.target.value })}>{SORTS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}<option value="manual">手动录入</option></select></div>
              </div>
            </div>
          ) : (
            <div className="space-y-2">
              <div className="text-[12px] text-sub">每篇第一行写标题，后面贴正文与数据（如“赞 1.2万 藏 8500”），篇与篇之间用一行 `---` 分隔：</div>
              <textarea className="textarea h-60 font-mono text-[12px]" value={batchText} onChange={(e) => setBatchText(e.target.value)}
                placeholder={'用AI做了个证件照小程序，流量主月入3000\n赞 5200 藏 4100\n用Cursor写的微信小程序，接入开源抠图模型，靠激励视频广告变现...\n---\nAI做iOS效率App上架3个月收入2万\n赞 8900 藏 1.1万\n...'} />
            </div>
          )}
        </div>
      </Modal>

      {/* Case Detail Drawer */}
      <Drawer open={!!openCase} onClose={() => setOpenCase(null)} title={openCase?.title || '爆款案例详情'} width={680}>
        {openCase && (
          <div className="space-y-4 text-[13px]">
            <div className="flex flex-wrap items-center gap-2">
              <Badge tone="brand">{openCase.analysis?.direction || '未拆解'}</Badge>
              <Badge tone="coral">{openCase.sort_label}</Badge>
              <Badge tone="gray">赞 {openCase.likes} · 藏 {openCase.collects} · 评 {openCase.comments}</Badge>
            </div>
            <Tabs tabs={[
              { key: 'breakdown', label: '商业拆解' },
              { key: 'media', label: `图片/视频提取${openCase.extracted_media_text ? ' ✓' : ''}` },
              { key: 'raw', label: '原始正文' },
            ]} value={drawerTab} onChange={setDrawerTab} />

            {drawerTab === 'breakdown' && (
              <div className="space-y-3">
                {[
                  ['具体干了什么', openCase.analysis?.what_they_did],
                  ['技术栈 / 工具', (openCase.analysis?.tech_stack || []).join('、')],
                  ['盈利模式', openCase.analysis?.monetization],
                  ['声称收益', openCase.analysis?.revenue_claim],
                  ['可信度标注', openCase.analysis?.credibility_tag],
                  ['落地门槛与隐性成本', openCase.analysis?.entry_barrier],
                  ['流量密码', openCase.analysis?.viral_hooks],
                  ['可复用启示', (openCase.analysis?.takeaways || []).join('；')],
                ].map(([k, v]) => (
                  <div key={String(k)} className="border-b border-line/60 pb-2.5">
                    <div className="font-semibold text-[12px] text-sub mb-0.5">{k}</div>
                    <div>{v || '—'}</div>
                  </div>
                ))}
              </div>
            )}

            {drawerTab === 'media' && (
              <div className="space-y-4">
                <div className="flex flex-wrap items-center gap-2">
                  <label className="btn-soft !h-8 text-[12px] cursor-pointer">
                    {busy === 'media' ? <Spinner /> : <Upload className="w-3.5 h-3.5" />}上传图片 / 视频提取内容
                    <input type="file" multiple accept="image/*,video/*" className="hidden" onChange={(e) => uploadMedia(openCase.id, e.target.files)} />
                  </label>
                  {(openCase.media_assets?.images?.length || openCase.media_assets?.video) && (
                    <button className="btn-outline !h-8 text-[12px]" disabled={busy === 'media'} onClick={() => reExtractMedia(openCase.id)}>
                      <RefreshCw className="w-3.5 h-3.5" />重新提取并拆解
                    </button>
                  )}
                </div>

                {openCase.media_assets?.video && (
                  <div className="space-y-3">
                    {openCase.media_assets.video.media_url && (
                      <video src={openCase.media_assets.video.media_url} controls className="w-full max-h-64 rounded-xl bg-black" />
                    )}
                    <div className="flex flex-wrap items-center justify-between gap-2 text-[12px]">
                      <span className="font-semibold">视频时长：{openCase.media_assets.video.duration_sec}s · 帧数：{openCase.media_assets.video.keyframes?.length || 0}</span>
                      <div className="flex gap-1.5">
                        <Badge tone={(openCase.media_assets.video.keyframes?.length || 0) > 0 ? 'ok' : 'warn'}>
                          画面帧 ({openCase.media_assets.video.keyframes?.length || 0} 帧)
                        </Badge>
                        <Badge tone={(openCase.media_assets.video.segments?.length || 0) > 0 ? 'ok' : 'warn'}>
                          口播语音 ({openCase.media_assets.video.segments?.length || 0} 段)
                        </Badge>
                      </div>
                    </div>

                    {openCase.media_assets.video.timeline?.length > 0 && (
                      <div className="space-y-2.5">
                        <div className="font-semibold text-[12px]">画面帧 ↔ 语音逐段对照时间轴（{openCase.media_assets.video.timeline.length} 段）</div>
                        {openCase.media_assets.video.timeline.map((row: any, i: number) => (
                          <div key={i} className="rounded-xl border border-line p-2.5 space-y-2 text-[12px]">
                            <div className="flex items-center justify-between">
                              <Badge tone="brand">{row.time_label}</Badge>
                              <span className="text-[11px] text-sub">第 {row.index} 帧</span>
                            </div>
                            <div className="flex gap-3">
                              {row.frame_media_url && <img src={row.frame_media_url} className="w-24 h-28 object-cover rounded-lg shrink-0 border border-line" alt="" />}
                              <div className="flex-1 space-y-1.5 min-w-0">
                                <div><span className="font-semibold text-brand">🗣️ 口播：</span><span className="leading-relaxed">{row.speech_text || '（本时段无语音）'}</span></div>
                                <div><span className="font-semibold text-sub">🖼️ 画面：</span><span className="text-ink/80 whitespace-pre-wrap leading-relaxed">{row.frame_text || '（本帧无明显文字）'}</span></div>
                              </div>
                            </div>
                          </div>
                        ))}
                      </div>
                    )}

                    <div className="rounded-xl bg-soft/60 p-3 space-y-1.5">
                      <div className="font-semibold text-[12px] flex items-center justify-between">
                        <span>完整口播逐字稿</span>
                        {openCase.media_assets.video.transcript && (
                          <button className="btn-ghost !h-6 !px-2 text-[11px]" onClick={() => { navigator.clipboard.writeText(openCase.extracted_media_text || openCase.media_assets.video.transcript); toast('已复制完整视频对照文稿', 'ok') }}>
                            <Copy className="w-3 h-3" />复制完整对照文稿
                          </button>
                        )}
                      </div>
                      <div className="text-[12px] whitespace-pre-wrap leading-relaxed max-h-56 overflow-auto">{openCase.media_assets.video.transcript || '（未识别到语音）'}</div>
                    </div>
                  </div>
                )}

                {openCase.media_assets?.images?.length > 0 && (
                  <div className="space-y-2">
                    <div className="font-semibold text-[12px]">图文轮播提取（{openCase.media_assets.images.length} 张 · {openCase.media_assets.vision_mode}）</div>
                    {openCase.media_assets.images.map((im: any, i: number) => (
                      <div key={i} className="flex gap-3 rounded-xl border border-line p-2.5 text-[12px]">
                        {im.media_url && <img src={im.media_url} className="w-20 h-24 object-cover rounded-lg shrink-0" alt="" />}
                        <div className="flex-1 whitespace-pre-wrap leading-relaxed">{im.text || '（未提取到文字）'}</div>
                      </div>
                    ))}
                  </div>
                )}

                {!openCase.media_assets?.video && !openCase.media_assets?.images?.length && (
                  <div className="rounded-xl bg-soft/60 p-4 text-[12px] text-sub">
                    暂无图片或视频媒体。你可以在小红书浏览器打开该笔记后点击「3. 提取笔记详情（含图文/视频）」，或直接点击上方「上传图片 / 视频提取内容」。
                  </div>
                )}
              </div>
            )}

            {drawerTab === 'raw' && (
              <div className="rounded-xl bg-soft/60 p-3 whitespace-pre-wrap text-[12px] leading-relaxed">{openCase.raw_content || '（暂无正文）'}</div>
            )}

            <div className="flex gap-2 pt-2">
              <button className="btn-primary flex-1" onClick={() => { if (!selected.includes(openCase.id)) toggleSel(openCase.id); setOpenCase(null) }}>加入整合待选队列</button>
            </div>
          </div>
        )}
      </Drawer>

      <ConfirmModal open={!!delId} onClose={() => setDelId(null)} title="删除爆款案例" danger confirmText="确认删除"
        onConfirm={async () => { await api.del(`/api/viral/cases/${delId}?confirm=true`); setDelId(null); setSelected((s) => s.filter((x) => x !== delId)); refetch() }}>
        确定删除这条爆款案例吗？
      </ConfirmModal>
    </div>
  )
}
