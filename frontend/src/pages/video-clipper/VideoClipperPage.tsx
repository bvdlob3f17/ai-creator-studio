import { useEffect, useRef, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { useSearchParams } from 'react-router-dom'
import {
  Scissors, Upload, Link2, Sparkles, Play, Plus, Trash2, Download,
  FolderOpen, Film, Subtitles, Copy, AlertTriangle, Flame, Clapperboard, Package
} from 'lucide-react'
import { api } from '../../services/api'
import { useUI } from '../../stores/ui'
import { Badge, Card, Empty, Loading, Spinner, Stepper, cn } from '../../components/ui'

function fmtSec(s: number) {
  const v = Math.max(0, Math.floor(s || 0))
  const m = Math.floor(v / 60)
  const sec = v % 60
  return `${String(m).padStart(2, '0')}:${String(sec).padStart(2, '0')}`
}

export default function VideoClipperPage() {
  const [sp, setSp] = useSearchParams()
  const { toast } = useUI()

  const { data: envData } = useQuery({ queryKey: ['vc-env'], queryFn: () => api.get('/api/video-clipper/env') })
  const { data: projectsRaw, refetch: refetchList } = useQuery({
    queryKey: ['vc-projects'],
    queryFn: () => api.get('/api/video-clipper/projects'),
  })
  const projects: any[] = Array.isArray(projectsRaw) ? projectsRaw : []

  const { data: stylesRaw, refetch: refetchStyles } = useQuery({
    queryKey: ['vc-style-templates'],
    queryFn: () => api.get('/api/video-clipper/style-templates'),
    refetchInterval: (q) => {
      const arr = Array.isArray(q.state.data) ? q.state.data : []
      return arr.some((t: any) => t.status === 'analyzing') ? 1800 : false
    },
  })
  const styleTemplates: any[] = Array.isArray(stylesRaw) ? stylesRaw : []

  const pid = sp.get('id') ? Number(sp.get('id')) : (projects[0]?.id || null)
  const { data: proj, isLoading, refetch } = useQuery({
    queryKey: ['vc-project', pid],
    queryFn: () => api.get(`/api/video-clipper/projects/${pid}`),
    enabled: !!pid,
    refetchInterval: (q) => {
      const d = q.state.data as any
      if (!d) return false
      const busyProj = ['downloading', 'analyzing', 'rendering'].includes(d.status)
      const busyClip = Array.isArray(d.clips) && d.clips.some((c: any) => c.status === 'rendering')
      return busyProj || busyClip ? 1500 : false
    },
  })

  const videoRef = useRef<HTMLVideoElement>(null)
  const fileInputRef = useRef<HTMLInputElement>(null)
  const styleFileRef = useRef<HTMLInputElement>(null)

  const [playhead, setPlayhead] = useState(0)
  const [markStart, setMarkStart] = useState(0)
  const [markEnd, setMarkEnd] = useState(15)
  const [manualTitle, setManualTitle] = useState('')
  const [tab, setTab] = useState<'transcript' | 'scenes'>('transcript')

  const [urlOpen, setUrlOpen] = useState(false)
  const [urlInput, setUrlInput] = useState('')
  const [urlTitle, setUrlTitle] = useState('')

  const [viralOpen, setViralOpen] = useState(false)
  const [styleOpen, setStyleOpen] = useState(false)
  const [styleTab, setStyleTab] = useState<'upload' | 'url' | 'viral'>('upload')
  const [styleUrl, setStyleUrl] = useState('')
  const [styleName, setStyleName] = useState('')
  const [selectedStyleId, setSelectedStyleId] = useState<string>('')

  const { data: viralRaw } = useQuery({
    queryKey: ['vc-viral-videos'],
    queryFn: () => api.get('/api/video-clipper/viral-videos'),
    enabled: viralOpen || styleOpen,
  })
  const viralVideos: any[] = Array.isArray(viralRaw) ? viralRaw : []

  const [minClipSec, setMinClipSec] = useState(15)
  const [maxClipSec, setMaxClipSec] = useState(75)
  const [targetClips, setTargetClips] = useState(5)
  const [busy, setBusy] = useState('')
  const [selectedClipId, setSelectedClipId] = useState<number | null>(null)

  useEffect(() => {
    if (proj?.duration_sec) {
      setMarkEnd(Math.min(15, Math.max(2, Number(proj.duration_sec))))
    }
  }, [proj?.id])

  const seekTo = (sec: number, play = false) => {
    const el = videoRef.current
    if (!el) return
    el.currentTime = Math.max(0, sec)
    setPlayhead(sec)
    if (play) el.play().catch(() => {})
  }

  const handleUpload = async (file: File) => {
    setBusy('upload')
    try {
      const f = new FormData()
      f.append('file', file)
      f.append('title', file.name.replace(/\.[^.]+$/, ''))
      const res = await fetch('/api/video-clipper/projects/upload', { method: 'POST', body: f })
      if (!res.ok) throw new Error(await res.text())
      const data = await res.json()
      await refetchList()
      setSp({ id: String(data.id) })
      toast('视频上传成功，可选择模仿模板或直接一键智能切片', 'ok')
    } catch (e: any) {
      toast(e.message || '上传失败', 'err')
    } finally {
      setBusy('')
    }
  }

  const handleImportUrl = async () => {
    if (!urlInput.trim()) return
    setBusy('url')
    try {
      const res = await api.post('/api/video-clipper/projects/import-url', { url: urlInput.trim(), title: urlTitle.trim() })
      setUrlOpen(false)
      setUrlInput('')
      setUrlTitle('')
      await refetchList()
      setSp({ id: String(res.id) })
      toast('已开始后台下载视频，请稍候…', 'ok')
    } catch (e: any) {
      toast(e.message, 'err')
    } finally {
      setBusy('')
    }
  }

  const handleImportViral = async (caseId: number) => {
    setBusy('viral')
    try {
      const res = await api.post(`/api/video-clipper/projects/import-viral/${caseId}`, {})
      setViralOpen(false)
      await refetchList()
      setSp({ id: String(res.id) })
      toast('已从爆款库导入视频', 'ok')
    } catch (e: any) {
      toast(e.message, 'err')
    } finally {
      setBusy('')
    }
  }

  const handleStyleUpload = async (file: File) => {
    setBusy('style_up')
    try {
      const f = new FormData()
      f.append('file', file)
      f.append('name', styleName.trim() || file.name.replace(/\.[^.]+$/, ''))
      const res = await fetch('/api/video-clipper/style-templates/upload', { method: 'POST', body: f })
      if (!res.ok) throw new Error(await res.text())
      const tpl = await res.json()
      setStyleName('')
      await refetchStyles()
      setSelectedStyleId(String(tpl.id))
      toast('爆款参考视频已上传，正在拉片拆解剪辑 DNA…', 'ok')
    } catch (e: any) {
      toast(e.message || '上传失败', 'err')
    } finally {
      setBusy('')
    }
  }

  const handleStyleUrl = async () => {
    if (!styleUrl.trim()) return
    setBusy('style_url')
    try {
      const tpl = await api.post('/api/video-clipper/style-templates/import-url', { url: styleUrl.trim(), name: styleName.trim() })
      setStyleUrl('')
      setStyleName('')
      await refetchStyles()
      setSelectedStyleId(String(tpl.id))
      toast('已开始下载并拆解爆款参考视频…', 'ok')
    } catch (e: any) {
      toast(e.message, 'err')
    } finally {
      setBusy('')
    }
  }

  const handleStyleFromViral = async (caseId: number) => {
    setBusy('style_viral')
    try {
      const tpl = await api.post(`/api/video-clipper/style-templates/from-viral/${caseId}`, {})
      await refetchStyles()
      setSelectedStyleId(String(tpl.id))
      toast('已启动爆款视频拉片拆解…', 'ok')
    } catch (e: any) {
      toast(e.message, 'err')
    } finally {
      setBusy('')
    }
  }

  const startAnalyze = async () => {
    if (!pid) return
    setBusy('analyze')
    try {
      await api.post(`/api/video-clipper/projects/${pid}/analyze`, {
        run_asr: true, run_scenes: true, run_ai_plan: true,
        min_clip_sec: minClipSec, max_clip_sec: maxClipSec, target_clips: targetClips,
        style_template_id: selectedStyleId ? Number(selectedStyleId) : null,
      })
      await refetch()
      toast(selectedStyleId ? '已按选定爆款模板启动模仿切片…' : '已启动 AI 语音识别 + 镜头检测 + 高光选段', 'ok')
    } catch (e: any) {
      toast(e.message, 'err')
    } finally {
      setBusy('')
    }
  }

  const genSceneClips = async () => {
    if (!pid) return
    setBusy('scene_clips')
    try {
      const res = await api.post(`/api/video-clipper/projects/${pid}/scene-clips`, { min_sec: 8, max_sec: 60 })
      await refetch()
      toast(`已按镜头切点生成 ${res.added} 个片段`, 'ok')
    } catch (e: any) {
      toast(e.message, 'err')
    } finally {
      setBusy('')
    }
  }

  const addManualClip = async (st = markStart, en = markEnd, ttl = manualTitle) => {
    if (!pid) return
    const safeEn = en <= st ? Math.min(proj?.duration_sec || st + 15, st + 15) : en
    try {
      const c = await api.post(`/api/video-clipper/projects/${pid}/clips`, {
        title: ttl.trim() || `手动切片 ${fmtSec(st)}-${fmtSec(safeEn)}`,
        start_sec: Number(st.toFixed(2)),
        end_sec: Number(safeEn.toFixed(2)),
      })
      setManualTitle('')
      setSelectedClipId(c.id)
      await refetch()
      toast('已添加切片到右侧队列', 'ok')
    } catch (e: any) {
      toast(e.message, 'err')
    }
  }

  const updateClip = async (cid: number, patch: Record<string, any>) => {
    try {
      await api.patch(`/api/video-clipper/clips/${cid}`, patch)
      await refetch()
    } catch (e: any) {
      toast(e.message, 'err')
    }
  }

  const renderOne = async (cid: number) => {
    try {
      await api.post(`/api/video-clipper/clips/${cid}/render`, {})
      await refetch()
      toast('已开始渲染该切片', 'ok')
    } catch (e: any) {
      toast(e.message, 'err')
    }
  }

  const renderAll = async () => {
    if (!pid) return
    try {
      await api.post(`/api/video-clipper/projects/${pid}/render-all`, {})
      await refetch()
      toast('已启动批量渲染所有切片', 'ok')
    } catch (e: any) {
      toast(e.message, 'err')
    }
  }

  const exportJianying = async () => {
    if (!pid) return
    setBusy('jy')
    try {
      const r = await api.post(`/api/video-clipper/projects/${pid}/export-jianying`, {})
      if (r.download_url) {
        const a = document.createElement('a')
        a.href = r.download_url
        a.download = `jianying_draft_${pid}.zip`
        a.click()
      }
      toast('剪映草稿包已导出，可解压导入剪映专业版继续精修', 'ok')
    } catch (e: any) {
      toast(e.message, 'err')
    } finally {
      setBusy('')
    }
  }

  const openFolder = async () => {
    if (!pid) return
    const r = await api.post(`/api/video-clipper/projects/${pid}/open-folder`, {})
    toast(`导出目录：${r.path}`, 'ok')
  }

  const deleteProj = async () => {
    if (!pid || !window.confirm('确认删除当前视频工程及其所有切片文件？')) return
    await api.del(`/api/video-clipper/projects/${pid}?confirm=true`)
    setSp({})
    await refetchList()
    toast('已删除视频工程', 'ok')
  }

  const clips: any[] = Array.isArray(proj?.clips) ? proj.clips : []
  const segments: any[] = Array.isArray(proj?.transcript_segments) ? proj.transcript_segments : []
  const sceneCuts: number[] = Array.isArray(proj?.scene_cuts) ? proj.scene_cuts : []
  const aspectModes: any[] = Array.isArray(envData?.aspect_modes) ? envData.aspect_modes : []
  const subtitleStyles: any[] = Array.isArray(envData?.subtitle_styles) ? envData.subtitle_styles : []
  const tools = envData?.tools || {}

  const activeStyle = styleTemplates.find((t: any) => String(t.id) === String(selectedStyleId))
  const isWorking = proj && ['downloading', 'analyzing', 'rendering'].includes(proj.status)

  return (
    <div className="space-y-4">
      {/* Header */}
      <div className="flex items-center justify-between gap-3 flex-wrap">
        <Stepper
          steps={['导入视频', '拉片/选模板', 'AI 模仿选段', '批量渲染导出']}
          current={!proj ? 0 : clips.some((c) => c.status === 'done') ? 3 : clips.length > 0 ? 2 : 1}
        />
        <div className="flex items-center gap-2 flex-wrap">
          {projects.length > 0 && (
            <select className="input !w-52" value={pid || ''} onChange={(e) => setSp({ id: e.target.value })}>
              {projects.map((p: any) => <option key={p.id} value={p.id}>#{p.id} {p.title || '未命名视频'}</option>)}
            </select>
          )}
          <button disabled={busy === 'upload'} className="btn-primary" onClick={() => fileInputRef.current?.click()}>
            {busy === 'upload' ? <Spinner className="w-4 h-4" /> : <Upload className="w-4 h-4" />}上传本地视频
          </button>
          <input ref={fileInputRef} type="file" accept="video/*" className="hidden" onChange={(e) => e.target.files?.[0] && handleUpload(e.target.files[0])} />
          <button className="btn-ghost border border-line" onClick={() => setUrlOpen(true)}>
            <Link2 className="w-4 h-4" />链接导入
          </button>
          <button className="btn-ghost border border-line" onClick={() => setViralOpen(true)}>
            <Flame className="w-4 h-4 text-coral" />从爆款库导入
          </button>
          <button className="btn-ghost border border-brand/40 text-brand hover:bg-brand-50" onClick={() => setStyleOpen(true)}>
            <Clapperboard className="w-4 h-4" />爆款视频拉片模仿 ({styleTemplates.length})
          </button>
        </div>
      </div>

      {/* Local engine status strip */}
      <div className="flex items-center gap-2 text-[12px] text-sub flex-wrap">
        <span>本地引擎状态：</span>
        <Badge tone={tools.ffmpeg ? 'ok' : 'risk'}>FFmpeg {tools.ffmpeg ? '就绪' : '未安装'}</Badge>
        <Badge tone={tools.faster_whisper ? 'ok' : 'warn'}>Whisper {tools.faster_whisper ? '就绪' : '未安装'}</Badge>
        <Badge tone={tools.yt_dlp ? 'ok' : 'warn'}>yt-dlp {tools.yt_dlp ? '就绪' : '未安装'}</Badge>
      </div>

      {!pid ? (
        <Card className="p-12">
          <Empty
            title="还没有视频切片工程"
            desc="上传自己的长视频，同时支持先导入爆款视频做「拉片拆解」生成模仿模板，AI 自动找高光、前置黄金3秒、去气口并生成 9:16 竖屏带字幕短视频。"
            action={
              <div className="flex gap-2 justify-center flex-wrap">
                <button className="btn-primary" onClick={() => fileInputRef.current?.click()}><Upload className="w-4 h-4" />上传本地视频</button>
                <button className="btn-ghost border border-brand/40 text-brand" onClick={() => setStyleOpen(true)}><Clapperboard className="w-4 h-4" />导入爆款视频拉片</button>
              </div>
            }
          />
        </Card>
      ) : isLoading || !proj ? (
        <Loading />
      ) : (
        <div className="space-y-4">
          {/* Progress / Error Banner */}
          {(isWorking || proj.status === 'error') && (
            <Card className={cn('p-4', proj.status === 'error' ? 'border-risk/40 bg-risk/5' : 'border-brand/30 bg-brand-50/40 dark:bg-brand/10')}>
              <div className="flex items-center justify-between text-[13px] font-medium mb-2">
                <span className="flex items-center gap-2">
                  {proj.status === 'error' ? <AlertTriangle className="w-4 h-4 text-risk" /> : <Spinner className="w-4 h-4 text-brand" />}
                  {proj.progress_msg || proj.status}
                </span>
                <span>{proj.progress || 0}%</span>
              </div>
              {isWorking && (
                <div className="h-2 rounded-full bg-soft overflow-hidden">
                  <div className="h-full bg-brand transition-all duration-300" style={{ width: `${Math.max(6, proj.progress || 0)}%` }} />
                </div>
              )}
              {proj.error && <div className="text-[12px] text-risk mt-1.5">{proj.error}</div>}
            </Card>
          )}

          <div className="grid grid-cols-1 xl:grid-cols-12 gap-4 items-start">
            {/* Left 7 cols: Player + Timeline + AI Imitation Analysis + Transcript/Scenes */}
            <Card className="xl:col-span-7 p-4 space-y-4">
              <div className="flex items-center justify-between gap-2 flex-wrap">
                <div>
                  <div className="font-semibold text-[15px]">{proj.title}</div>
                  <div className="text-[12px] text-sub">
                    时长 {fmtSec(proj.duration_sec)} · {proj.width}×{proj.height} · {proj.fps || 30}fps
                  </div>
                </div>
                <button className="btn-ghost !px-2 text-risk" onClick={deleteProj} title="删除视频工程"><Trash2 className="w-4 h-4" /></button>
              </div>

              {proj.video_url ? (
                <video
                  ref={videoRef}
                  src={proj.video_url}
                  controls
                  onTimeUpdate={(e) => setPlayhead(e.currentTarget.currentTime)}
                  className="w-full max-h-[360px] rounded-xl bg-black"
                />
              ) : (
                <div className="h-56 rounded-xl bg-soft/60 grid place-items-center text-sub text-[13px]">视频加载中…</div>
              )}

              {/* Visual Timeline Bar */}
              {proj.duration_sec > 0 && (
                <div className="space-y-1.5">
                  <div className="flex justify-between text-[11px] text-sub">
                    <span>时间轴（当前 {fmtSec(playhead)} / {fmtSec(proj.duration_sec)}）</span>
                    <span>已规划 {clips.length} 个切片 · {sceneCuts.length} 个镜头切点</span>
                  </div>
                  <div
                    className="relative h-8 rounded-lg bg-soft border border-line overflow-hidden cursor-pointer"
                    onClick={(e) => {
                      const rect = e.currentTarget.getBoundingClientRect()
                      const ratio = Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width))
                      seekTo(ratio * proj.duration_sec)
                    }}
                  >
                    {clips.map((c: any) => {
                      const left = (c.start_sec / proj.duration_sec) * 100
                      const width = Math.max(1.5, ((c.end_sec - c.start_sec) / proj.duration_sec) * 100)
                      return (
                        <div
                          key={c.id}
                          onClick={(ev) => { ev.stopPropagation(); setSelectedClipId(c.id); seekTo(c.start_sec, true) }}
                          className={cn(
                            'absolute top-1 bottom-1 rounded transition border',
                            selectedClipId === c.id ? 'bg-brand/40 border-brand' : 'bg-brand/20 border-brand/40 hover:bg-brand/35'
                          )}
                          style={{ left: `${left}%`, width: `${width}%` }}
                          title={`${c.title} (${fmtSec(c.start_sec)}-${fmtSec(c.end_sec)})`}
                        />
                      )
                    })}
                    {sceneCuts.map((t, idx) => (
                      <div key={idx} className="absolute top-0 bottom-0 w-px bg-amber-500/70" style={{ left: `${(t / proj.duration_sec) * 100}%` }} />
                    ))}
                    <div className="absolute top-0 bottom-0 w-0.5 bg-coral z-10" style={{ left: `${(playhead / proj.duration_sec) * 100}%` }} />
                  </div>
                </div>
              )}

              {/* Manual Timeline Mark Bar */}
              <div className="rounded-xl bg-soft/60 p-3 flex items-center gap-2 flex-wrap text-[12px]">
                <button className="btn-ghost !h-8 !px-2.5 bg-card border border-line" onClick={() => setMarkStart(Number(playhead.toFixed(1)))}>
                  设为起点 ({fmtSec(markStart)})
                </button>
                <button className="btn-ghost !h-8 !px-2.5 bg-card border border-line" onClick={() => setMarkEnd(Number(playhead.toFixed(1)))}>
                  设为终点 ({fmtSec(markEnd)})
                </button>
                <input className="input !h-8 flex-1 min-w-[140px]" placeholder="手动切片标题（可选）" value={manualTitle} onChange={(e) => setManualTitle(e.target.value)} />
                <button className="btn-primary !h-8" onClick={() => addManualClip()}>
                  <Plus className="w-3.5 h-3.5" />添加手动切片
                </button>
              </div>

              {/* AI Smart Clipping & Viral Imitation Card */}
              <div className="rounded-xl border border-brand/25 bg-brand-50/30 dark:bg-brand/10 p-3.5 space-y-3">
                <div className="flex items-center justify-between flex-wrap gap-2">
                  <div className="text-[13px] font-medium flex items-center gap-1.5">
                    <Sparkles className="w-4 h-4 text-brand" />一键 AI 智能切片 & 爆款风格模仿
                  </div>
                  <div className="flex items-center gap-2">
                    <button disabled={!!isWorking || busy === 'analyze'} className="btn-primary !h-8 !text-[12px]" onClick={startAnalyze}>
                      {busy === 'analyze' ? <Spinner className="w-3.5 h-3.5" /> : <Sparkles className="w-3.5 h-3.5" />}
                      {activeStyle ? `按《${activeStyle.name.slice(0, 10)}》模仿切片` : '一键 AI 智能切片'}
                    </button>
                    <button disabled={!!isWorking || busy === 'scene_clips'} className="btn-ghost !h-8 !text-[12px] bg-card border border-line" onClick={genSceneClips}>
                      <Film className="w-3.5 h-3.5" />按镜头切分
                    </button>
                  </div>
                </div>

                <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5 text-[12px]">
                  <div className="flex items-center gap-2">
                    <span className="text-sub shrink-0">模仿风格模板：</span>
                    <select className="input !h-8 !text-[12px] flex-1" value={selectedStyleId} onChange={(e) => setSelectedStyleId(e.target.value)}>
                      <option value="">通用高光爆款（默认）</option>
                      {styleTemplates.filter((t: any) => t.status === 'ready').map((t: any) => (
                        <option key={t.id} value={t.id}>
                          {t.source_type === 'builtin' ? '[内置] ' : '[拉片] '}{t.name}
                        </option>
                      ))}
                    </select>
                  </div>
                  <div className="flex items-center gap-3 text-sub flex-wrap">
                    <label className="flex items-center gap-1">时长
                      <input type="number" className="input !h-7 !w-14" value={minClipSec} onChange={(e) => setMinClipSec(Number(e.target.value) || 10)} />-
                      <input type="number" className="input !h-7 !w-14" value={maxClipSec} onChange={(e) => setMaxClipSec(Number(e.target.value) || 60)} />s
                    </label>
                    <label className="flex items-center gap-1">数量
                      <input type="number" className="input !h-7 !w-12" value={targetClips} onChange={(e) => setTargetClips(Number(e.target.value) || 5)} />
                    </label>
                  </div>
                </div>

                {activeStyle && (
                  <div className="rounded-lg bg-card/80 border border-brand/20 p-2.5 text-[11px] space-y-1">
                    <div className="font-medium text-brand flex items-center justify-between">
                      <span>已选模仿 DNA：{activeStyle.pacing_label}</span>
                      <span>均镜 {activeStyle.avg_shot_sec}s · 语速 {activeStyle.speech_cpm || '—'}字/分</span>
                    </div>
                    <div className="text-sub">钩子公式：{activeStyle.hook_formula}</div>
                  </div>
                )}
              </div>

              {/* Transcript / Scene Cuts Tabs */}
              <div>
                <div className="flex gap-2 border-b border-line pb-2 mb-2 text-[13px]">
                  <button onClick={() => setTab('transcript')} className={cn('px-3 py-1 rounded-lg font-medium', tab === 'transcript' ? 'bg-brand-50 text-brand' : 'text-sub')}>
                    口播字幕 ({segments.length})
                  </button>
                  <button onClick={() => setTab('scenes')} className={cn('px-3 py-1 rounded-lg font-medium', tab === 'scenes' ? 'bg-brand-50 text-brand' : 'text-sub')}>
                    镜头切点 ({sceneCuts.length})
                  </button>
                </div>
                {tab === 'transcript' ? (
                  <div className="max-h-60 overflow-auto space-y-1.5 pr-1">
                    {segments.length === 0 ? (
                      <div className="text-[12px] text-sub py-6 text-center">暂无字幕，点击上方「一键 AI 智能切片」自动识别普通话/英文口播</div>
                    ) : segments.map((sg: any, idx: number) => (
                      <div key={idx} className="flex items-start justify-between gap-2 p-2 rounded-lg hover:bg-soft text-[12px] group">
                        <button onClick={() => seekTo(sg.start, true)} className="text-left flex-1">
                          <span className="font-mono text-brand mr-2">[{fmtSec(sg.start)}-{fmtSec(sg.end)}]</span>
                          <span>{sg.text}</span>
                        </button>
                        <button
                          onClick={() => addManualClip(sg.start, Math.min(proj.duration_sec || sg.end + 15, sg.start + 30), sg.text.slice(0, 16))}
                          className="opacity-0 group-hover:opacity-100 text-[11px] px-2 py-0.5 rounded bg-brand-50 text-brand shrink-0"
                        >
                          从此切30s
                        </button>
                      </div>
                    ))}
                  </div>
                ) : (
                  <div className="flex flex-wrap gap-1.5 max-h-48 overflow-auto py-1">
                    {sceneCuts.length === 0 ? (
                      <div className="text-[12px] text-sub py-6 w-full text-center">暂无镜头切点，解析后将显示画面转场时间点</div>
                    ) : sceneCuts.map((t, i) => (
                      <button key={i} onClick={() => seekTo(t, true)} className="px-2.5 py-1 rounded-lg bg-soft hover:bg-brand-50 hover:text-brand text-[12px] font-mono">
                        #{i + 1} {fmtSec(t)}
                      </button>
                    ))}
                  </div>
                )}
              </div>
            </Card>

            {/* Right 5 cols: Clips Queue & Rendering */}
            <Card className="xl:col-span-5 p-4 space-y-3">
              <div className="flex items-center justify-between gap-2 flex-wrap">
                <div className="font-semibold text-[14px]">切片队列（{clips.length}）</div>
                <div className="flex items-center gap-1.5 flex-wrap">
                  <button disabled={!clips.length || !!isWorking} className="btn-primary !h-8 !text-[12px]" onClick={renderAll}>
                    <Scissors className="w-3.5 h-3.5" />批量渲染
                  </button>
                  <button disabled={!clips.length || busy === 'jy'} className="btn-ghost !h-8 !text-[12px] border border-line" onClick={exportJianying}>
                    {busy === 'jy' ? <Spinner className="w-3.5 h-3.5" /> : <Package className="w-3.5 h-3.5" />}剪映草稿
                  </button>
                  <button className="btn-ghost !h-8 !text-[12px] border border-line" onClick={openFolder}>
                    <FolderOpen className="w-3.5 h-3.5" />目录
                  </button>
                </div>
              </div>

              {clips.length === 0 ? (
                <div className="py-12 text-center text-[12px] text-sub">
                  暂无切片，请点击左侧「一键 AI 智能切片」或选择爆款模仿模板。
                </div>
              ) : (
                <div className="space-y-3 max-h-[820px] overflow-auto pr-1">
                  {clips.map((c: any) => {
                    const sd = c.score_detail || {}
                    return (
                      <div
                        key={c.id}
                        onClick={() => setSelectedClipId(c.id)}
                        className={cn(
                          'rounded-xl border p-3 space-y-2.5 transition',
                          selectedClipId === c.id ? 'border-brand bg-brand-50/20' : 'border-line bg-card'
                        )}
                      >
                        <div className="flex items-center justify-between gap-2">
                          <input
                            className="input !h-8 font-medium text-[13px] flex-1"
                            value={c.title}
                            onChange={(e) => updateClip(c.id, { title: e.target.value })}
                          />
                          <Badge tone={c.status === 'done' ? 'ok' : c.status === 'failed' ? 'risk' : c.status === 'rendering' ? 'brand' : 'gray'}>
                            {c.status === 'done' ? '已成片' : c.status === 'failed' ? '失败' : c.status === 'rendering' ? '渲染中' : `${c.score}分`}
                          </Badge>
                        </div>

                        {Object.keys(sd).length > 0 && (
                          <div className="flex flex-wrap gap-1 text-[10px]">
                            <span className="px-1.5 py-0.5 rounded bg-soft text-sub">钩子 {sd.hook ?? '-'}</span>
                            <span className="px-1.5 py-0.5 rounded bg-soft text-sub">干货 {sd.value ?? '-'}</span>
                            <span className="px-1.5 py-0.5 rounded bg-soft text-sub">节奏 {sd.pacing ?? '-'}</span>
                            <span className="px-1.5 py-0.5 rounded bg-soft text-sub">结构 {sd.structure ?? '-'}</span>
                            {c.clip_source === 'style_imitation' && <span className="px-1.5 py-0.5 rounded bg-brand-50 text-brand">爆款模仿</span>}
                          </div>
                        )}

                        {c.reason && <div className="text-[11px] text-sub">{c.reason}</div>}

                        <div className="flex items-center gap-2 text-[12px] flex-wrap">
                          <label className="flex items-center gap-1">起(s)
                            <input type="number" step="0.5" className="input !h-7 !w-16" value={c.start_sec} onChange={(e) => updateClip(c.id, { start_sec: Number(e.target.value) })} />
                          </label>
                          <label className="flex items-center gap-1">止(s)
                            <input type="number" step="0.5" className="input !h-7 !w-16" value={c.end_sec} onChange={(e) => updateClip(c.id, { end_sec: Number(e.target.value) })} />
                          </label>
                          <span className="text-sub">({c.duration_sec}s)</span>
                          <button className="btn-ghost !h-7 !px-2 text-brand" onClick={() => seekTo(c.start_sec, true)}>
                            <Play className="w-3 h-3" />试看
                          </button>
                        </div>

                        <div className="grid grid-cols-3 gap-1.5 text-[12px]">
                          <select className="input !h-8 !text-[11px]" value={c.aspect_mode} onChange={(e) => updateClip(c.id, { aspect_mode: e.target.value })}>
                            {aspectModes.map((m: any) => <option key={m.key} value={m.key}>{m.name}</option>)}
                          </select>
                          <select className="input !h-8 !text-[11px]" value={c.subtitle_style} disabled={!c.burn_subtitles} onChange={(e) => updateClip(c.id, { subtitle_style: e.target.value })}>
                            {subtitleStyles.map((s: any) => <option key={s.key} value={s.key}>{s.name}</option>)}
                          </select>
                          <select className="input !h-8 !text-[11px]" value={String(c.speed || 1.0)} onChange={(e) => updateClip(c.id, { speed: Number(e.target.value) })}>
                            <option value="1">1.0x 原速</option>
                            <option value="1.05">1.05x 轻快</option>
                            <option value="1.08">1.08x 爆款</option>
                            <option value="1.15">1.15x 极速</option>
                          </select>
                        </div>

                        {/* V2 Viral Imitation Toggles */}
                        <div className="rounded-lg bg-soft/60 p-2 space-y-1.5 text-[11px]">
                          <div className="flex items-center gap-3 flex-wrap">
                            <label className="flex items-center gap-1 cursor-pointer">
                              <input type="checkbox" checked={!!c.burn_subtitles} onChange={(e) => updateClip(c.id, { burn_subtitles: e.target.checked })} />
                              <span>压制字幕</span>
                            </label>
                            <label className="flex items-center gap-1 cursor-pointer">
                              <input type="checkbox" checked={!!c.remove_silence} onChange={(e) => updateClip(c.id, { remove_silence: e.target.checked })} />
                              <span>去气口 Jump-Cut</span>
                            </label>
                            <label className="flex items-center gap-1 cursor-pointer">
                              <input type="checkbox" checked={!!c.prepend_hook} onChange={(e) => updateClip(c.id, { prepend_hook: e.target.checked })} />
                              <span>黄金3秒前置</span>
                            </label>
                          </div>
                          {c.prepend_hook && (
                            <div className="flex items-center gap-2">
                              <span className="text-sub">钩子区间(s):</span>
                              <input type="number" step="0.5" className="input !h-6 !w-14 !text-[11px]" value={c.hook_start_sec || 0} onChange={(e) => updateClip(c.id, { hook_start_sec: Number(e.target.value) })} />
                              <span>-</span>
                              <input type="number" step="0.5" className="input !h-6 !w-14 !text-[11px]" value={c.hook_end_sec || 3} onChange={(e) => updateClip(c.id, { hook_end_sec: Number(e.target.value) })} />
                            </div>
                          )}
                          <input
                            className="input !h-7 !text-[11px]"
                            value={c.top_banner_text || ''}
                            onChange={(e) => updateClip(c.id, { top_banner_text: e.target.value })}
                            placeholder="顶部竖屏大字标题条（留空则不加，建议 ≤14字）"
                          />
                        </div>

                        <div className="flex items-center justify-end gap-1.5">
                          <button
                            className="btn-ghost !h-7 !px-2 text-[11px]"
                            onClick={() => {
                              const tags = Array.isArray(c.hashtags) ? c.hashtags.map((h: string) => `#${h}`).join(' ') : ''
                              navigator.clipboard.writeText(`${c.title}\n\n${c.caption_copy || ''}\n\n${tags}`)
                              toast('已复制短视频标题与文案', 'ok')
                            }}
                          >
                            <Copy className="w-3 h-3" />复制文案
                          </button>
                          <button disabled={c.status === 'rendering'} className="btn-primary !h-7 !px-2.5 !text-[11px]" onClick={() => renderOne(c.id)}>
                            {c.status === 'rendering' ? <Spinner className="w-3 h-3" /> : (c.status === 'done' ? '重新渲染' : '渲染成片')}
                          </button>
                          <button className="btn-ghost !h-7 !px-1.5 text-risk" onClick={async () => { await api.del(`/api/video-clipper/clips/${c.id}`); refetch() }}>
                            <Trash2 className="w-3.5 h-3.5" />
                          </button>
                        </div>

                        {c.error && <div className="text-[11px] text-risk">{c.error}</div>}

                        {c.status === 'done' && c.output_url && (
                          <div className="pt-2 border-t border-line/70 space-y-2">
                            <video src={c.output_url} controls className="w-full max-h-52 rounded-lg bg-black" />
                            <div className="flex gap-2 text-[12px]">
                              <a href={c.output_url} download={`clip_${c.id}.mp4`} className="btn-ghost !h-7 !px-2.5 border border-line text-[11px]">
                                <Download className="w-3 h-3" />下载 MP4
                              </a>
                              {c.srt_url && (
                                <a href={c.srt_url} download={`clip_${c.id}.srt`} className="btn-ghost !h-7 !px-2.5 border border-line text-[11px]">
                                  <Subtitles className="w-3 h-3" />下载 SRT
                                </a>
                              )}
                            </div>
                          </div>
                        )}
                      </div>
                    )
                  })}
                </div>
              )}
            </Card>
          </div>
        </div>
      )}

      {/* URL Import Modal */}
      {urlOpen && (
        <div className="fixed inset-0 z-50 bg-black/40 backdrop-blur-sm grid place-items-center p-4">
          <Card className="w-full max-w-lg p-5 space-y-4">
            <div className="flex items-center justify-between font-semibold">
              <span>通过视频链接导入（支持 B站 / YouTube / MP4 直链）</span>
              <button className="btn-ghost !px-2" onClick={() => setUrlOpen(false)}>关闭</button>
            </div>
            <div className="space-y-3">
              <div>
                <div className="text-[12px] text-sub mb-1">视频链接</div>
                <input className="input" value={urlInput} onChange={(e) => setUrlInput(e.target.value)} placeholder="https://www.bilibili.com/video/BV..." />
              </div>
              <div>
                <div className="text-[12px] text-sub mb-1">工程标题（可选，留空自动获取）</div>
                <input className="input" value={urlTitle} onChange={(e) => setUrlTitle(e.target.value)} placeholder="例如：AI Agent 实战分享切片" />
              </div>
            </div>
            <div className="flex justify-end gap-2">
              <button className="btn-ghost" onClick={() => setUrlOpen(false)}>取消</button>
              <button disabled={!urlInput.trim() || busy === 'url'} className="btn-primary" onClick={handleImportUrl}>
                {busy === 'url' ? <Spinner className="w-4 h-4" /> : '开始导入'}
              </button>
            </div>
          </Card>
        </div>
      )}

      {/* Viral Library Import Modal */}
      {viralOpen && (
        <div className="fixed inset-0 z-50 bg-black/40 backdrop-blur-sm grid place-items-center p-4">
          <Card className="w-full max-w-xl p-5 space-y-4">
            <div className="flex items-center justify-between font-semibold">
              <span>从「爆款分析」导入已缓存视频</span>
              <button className="btn-ghost !px-2" onClick={() => setViralOpen(false)}>关闭</button>
            </div>
            <div className="max-h-80 overflow-auto space-y-2">
              {viralVideos.length === 0 ? (
                <div className="py-8 text-center text-[13px] text-sub">爆款库中暂无本地缓存的视频，请先在「爆款分析与整合」提取视频作品或直接上传本地视频。</div>
              ) : viralVideos.map((v: any) => (
                <div key={v.id} className="flex items-center justify-between gap-3 p-3 rounded-xl border border-line hover:border-brand">
                  <div className="min-w-0">
                    <div className="font-medium text-[13px] truncate">{v.title || `爆款视频 #${v.id}`}</div>
                    <div className="text-[11px] text-sub">作者：{v.author || '未知'} · 点赞 {v.likes || 0}</div>
                  </div>
                  <button disabled={busy === 'viral'} className="btn-primary !h-8 !text-[12px] shrink-0" onClick={() => handleImportViral(v.id)}>导入切片</button>
                </div>
              ))}
            </div>
          </Card>
        </div>
      )}

      {/* Viral Style Breakdown & Imitation Modal */}
      {styleOpen && (
        <div className="fixed inset-0 z-50 bg-black/45 backdrop-blur-sm grid place-items-center p-4">
          <Card className="w-full max-w-3xl max-h-[88vh] overflow-auto p-5 space-y-4">
            <div className="flex items-center justify-between">
              <div className="font-semibold text-[15px] flex items-center gap-2">
                <Clapperboard className="w-4 h-4 text-brand" />爆款视频拉片拆解 & 模仿模板库
              </div>
              <button className="btn-ghost !px-2" onClick={() => setStyleOpen(false)}>关闭</button>
            </div>

            {/* Import new viral reference video */}
            <div className="rounded-xl border border-line p-3.5 space-y-3 bg-soft/40">
              <div className="flex items-center justify-between gap-2 flex-wrap">
                <span className="text-[13px] font-medium">导入新的爆款参考视频（自动量化节奏、拆解钩子公式并生成模仿模板）</span>
                <div className="flex gap-1 bg-card p-1 rounded-lg text-[12px] border border-line">
                  {[['upload', '本地上传'], ['url', '链接导入'], ['viral', '爆款库']].map(([k, lbl]: any) => (
                    <button key={k} onClick={() => setStyleTab(k)} className={cn('px-2.5 py-1 rounded', styleTab === k ? 'bg-brand text-white' : 'text-sub')}>
                      {lbl}
                    </button>
                  ))}
                </div>
              </div>

              {styleTab === 'upload' && (
                <div className="flex gap-2 flex-wrap">
                  <input className="input flex-1 min-w-[180px]" value={styleName} onChange={(e) => setStyleName(e.target.value)} placeholder="模板名称（可选，例如：某AI博主快节奏口播）" />
                  <button disabled={busy === 'style_up'} className="btn-primary" onClick={() => styleFileRef.current?.click()}>
                    {busy === 'style_up' ? <Spinner className="w-4 h-4" /> : <Upload className="w-4 h-4" />}选择爆款视频并拉片
                  </button>
                  <input ref={styleFileRef} type="file" accept="video/*" className="hidden" onChange={(e) => e.target.files?.[0] && handleStyleUpload(e.target.files[0])} />
                </div>
              )}

              {styleTab === 'url' && (
                <div className="flex gap-2 flex-wrap">
                  <input className="input flex-1 min-w-[200px]" value={styleUrl} onChange={(e) => setStyleUrl(e.target.value)} placeholder="粘贴 B站 / YouTube / MP4 爆款视频链接" />
                  <input className="input w-44" value={styleName} onChange={(e) => setStyleName(e.target.value)} placeholder="模板名称（可选）" />
                  <button disabled={!styleUrl.trim() || busy === 'style_url'} className="btn-primary" onClick={handleStyleUrl}>
                    {busy === 'style_url' ? <Spinner className="w-4 h-4" /> : '下载并拉片'}
                  </button>
                </div>
              )}

              {styleTab === 'viral' && (
                <div className="max-h-40 overflow-auto space-y-1.5">
                  {viralVideos.length === 0 ? (
                    <div className="text-[12px] text-sub py-3">爆款库暂无本地缓存视频</div>
                  ) : viralVideos.map((v: any) => (
                    <div key={v.id} className="flex items-center justify-between gap-2 p-2 rounded-lg bg-card border border-line text-[12px]">
                      <span className="truncate">{v.title}（赞 {v.likes || 0}）</span>
                      <button className="btn-primary !h-7 !text-[11px]" onClick={() => handleStyleFromViral(v.id)}>拉片拆解</button>
                    </div>
                  ))}
                </div>
              )}
            </div>

            {/* Existing templates list */}
            <div className="space-y-2.5">
              {styleTemplates.map((t: any) => (
                <div key={t.id} className={cn('rounded-xl border p-3.5 space-y-2', String(selectedStyleId) === String(t.id) ? 'border-brand bg-brand-50/20' : 'border-line')}>
                  <div className="flex items-center justify-between gap-2 flex-wrap">
                    <div className="flex items-center gap-2">
                      <span className="font-semibold text-[14px]">{t.name}</span>
                      <Badge tone={t.status === 'ready' ? 'ok' : t.status === 'error' ? 'risk' : 'brand'}>
                        {t.status === 'analyzing' ? '拉片拆解中…' : t.source_type === 'builtin' ? '内置爆款模板' : '自定义拉片模板'}
                      </Badge>
                    </div>
                    <div className="flex items-center gap-2">
                      {t.status === 'ready' && (
                        <button
                          className="btn-primary !h-7 !text-[12px]"
                          onClick={() => { setSelectedStyleId(String(t.id)); setStyleOpen(false); toast(`已选用模仿模板：${t.name}`, 'ok') }}
                        >
                          选用此模板模仿切片
                        </button>
                      )}
                      {t.source_type !== 'builtin' && (
                        <button className="btn-ghost !h-7 !px-1.5 text-risk" onClick={async () => { await api.del(`/api/video-clipper/style-templates/${t.id}`); refetchStyles() }}>
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                      )}
                    </div>
                  </div>

                  {t.status === 'ready' && (
                    <>
                      <div className="flex flex-wrap gap-3 text-[11px] text-sub">
                        <span>均镜时长：<strong>{t.avg_shot_sec}s</strong></span>
                        <span>语速：<strong>{t.speech_cpm || '—'} 字/分</strong></span>
                        <span>静音占比：<strong>{((t.silence_ratio || 0) * 100).toFixed(1)}%</strong></span>
                        <span>钩子类型：<strong>{t.hook_type}</strong></span>
                      </div>
                      <div className="text-[12px] text-ink/90">{t.analysis_summary}</div>
                      {t.hook_formula && <div className="text-[11px] text-brand">黄金3秒公式：{t.hook_formula}</div>}
                      {Array.isArray(t.narrative_blocks) && t.narrative_blocks.length > 0 && (
                        <div className="flex gap-1.5 flex-wrap pt-1">
                          {t.narrative_blocks.map((b: any, i: number) => (
                            <div key={i} className="text-[11px] px-2 py-1 rounded bg-soft border border-line/60">
                              <span className="font-medium">{b.stage}</span> ({b.pct}%) · {b.desc}
                            </div>
                          ))}
                        </div>
                      )}
                    </>
                  )}
                  {t.error && <div className="text-[12px] text-risk">{t.error}</div>}
                </div>
              ))}
            </div>
          </Card>
        </div>
      )}
    </div>
  )
}
