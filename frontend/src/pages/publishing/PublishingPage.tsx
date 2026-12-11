import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { useSearchParams, Link } from 'react-router-dom'
import { AlertTriangle, CheckCircle2, XCircle, LogIn, RefreshCw, Send, Eye, ShieldAlert, ExternalLink, RotateCcw, FolderOpen, Copy, Archive, ChevronDown } from 'lucide-react'
import { api, PUBLISH_STATUS, fmtTime } from '../../services/api'
import { useUI } from '../../stores/ui'
import { Badge, Card, CardHead, ConfirmModal, Loading, Spinner, Stepper } from '../../components/ui'
import PhonePreview from '../../components/PhonePreview'

export default function PublishingPage() {
  const [sp, setSp] = useSearchParams()
  const { toast } = useUI()

  const { data: acc, refetch: refetchAcc } = useQuery({ queryKey: ['pub-acc'], queryFn: () => api.get('/api/publishing/account') })
  const { data: articles = [] } = useQuery({ queryKey: ['articles'], queryFn: () => api.get('/api/articles') })
  const { data: tasks = [], refetch: refetchTasks } = useQuery({ queryKey: ['pub-tasks'], queryFn: () => api.get('/api/publishing/tasks') })
  const { data: records = [], refetch: refetchRec } = useQuery({ queryKey: ['pub-rec'], queryFn: () => api.get('/api/publishing/records') })

  const aid = sp.get('article') ? Number(sp.get('article')) : (articles[0]?.id || null)
  const { data: art } = useQuery({ queryKey: ['article', aid], queryFn: () => api.get(`/api/articles/${aid}`), enabled: !!aid })
  const { data: rd } = useQuery({ queryKey: ['pub-rd', aid], queryFn: () => api.get(`/api/publishing/readiness/${aid}`), enabled: !!aid })
  const { data: slides = [] } = useQuery({ queryKey: ['slides', aid], queryFn: () => api.get(`/api/visuals/articles/${aid}`), enabled: !!aid })

  const [task, setTask] = useState<any>(null)
  const [prepError, setPrepError] = useState('')
  const [manualUrl, setManualUrl] = useState('')
  const [packInfo, setPackInfo] = useState<any>(null)
  const [busy, setBusy] = useState('')
  const [confirmOpen, setConfirmOpen] = useState(false)
  const [dryConfirm, setDryConfirm] = useState(false)

  const latestTask = task || (aid ? tasks.find((t: any) => t.article_id === aid) : null)

  const login = async () => {
    setBusy('login'); setPrepError('')
    try { const r = await api.post('/api/publishing/account/login'); toast(r.message, 'ok'); refetchAcc() }
    catch (e: any) { toast(e.message, 'err'); refetchAcc() } finally { setBusy('') }
  }
  const check = async () => {
    setBusy('check'); setPrepError('')
    try { const r = await api.post('/api/publishing/account/check'); toast(`当前状态：${r.status}`, r.status === 'logged_in' ? 'ok' : 'info'); refetchAcc() }
    catch (e: any) { toast(e.message, 'err'); refetchAcc() } finally { setBusy('') }
  }
  const resetBrowser = async () => {
    setBusy('reset'); setPrepError('')
    try { const r = await api.post('/api/publishing/account/reset-browser'); toast(r.message, 'ok'); refetchAcc() }
    catch (e: any) { toast(e.message, 'err') } finally { setBusy('') }
  }

  const prepare = async (dry: boolean) => {
    if (!aid) return
    setBusy(dry ? 'dry' : 'prep')
    setPrepError('')
    try {
      const t = await api.post('/api/publishing/tasks', { article_id: aid })
      const p = await api.post(`/api/publishing/tasks/${t.id}/prepare`, { dry_run: dry })
      setTask(p); setDryConfirm(dry)
      refetchTasks(); refetchAcc()
      toast(dry ? '本地演练预览已生成（未连接小红书）' : '已自动填充小红书发布页，请核对后确认发布', 'ok')
    } catch (e: any) {
      const msg = e?.message || '自动填充失败'
      setPrepError(msg)
      toast(msg, 'err')
      refetchTasks(); refetchAcc()
    } finally { setBusy('') }
  }

  const doConfirm = async () => {
    if (!latestTask) return
    setBusy('pub')
    try {
      const r = await api.post(`/api/publishing/tasks/${latestTask.id}/confirm-publish`, { confirmed: true, dry_run: dryConfirm })
      setTask(r.task); setConfirmOpen(false); refetchRec(); refetchTasks()
      toast(dryConfirm ? '本地演练完成：未向小红书发布' : r.result === 'success' ? '发布成功！' : '未检测到成功提示，请核实', r.result === 'success' ? 'ok' : 'info')
    } catch (e: any) { toast(e.message, 'err') } finally { setBusy('') }
  }

  const openPackFolder = async () => {
    if (!aid) return
    setBusy('pack')
    try {
      const r = await api.post(`/api/publishing/articles/${aid}/open-folder`)
      setPackInfo(r)
      toast(`已整理 ${r.image_count} 张图片与发布文案并打开文件夹`, 'ok')
    } catch (e: any) { toast(e.message, 'err') } finally { setBusy('') }
  }

  const copyTitle = () => {
    if (!art?.title) return
    navigator.clipboard.writeText(art.title)
    toast('已复制标题', 'ok')
  }

  const copyBodyAndTags = () => {
    if (!art) return
    const tagLine = (art.hashtags || []).map((t: string) => `#${t}`).join(' ')
    const full = `${art.body || ''}${tagLine ? `\n\n${tagLine}` : ''}`
    navigator.clipboard.writeText(full)
    toast('已复制正文与话题', 'ok')
  }

  const markManual = async () => {
    let tid = latestTask?.id
    if (!tid && aid) { const t = await api.post('/api/publishing/tasks', { article_id: aid }); tid = t.id }
    await api.post(`/api/publishing/tasks/${tid}/mark-published`, { note_url: manualUrl.trim() })
    setManualUrl('')
    refetchRec(); refetchTasks(); toast('已记录为手动发布', 'ok')
  }

  if (!acc) return <Loading />
  const step = !aid ? 0 : latestTask?.status === 'published' ? 3 : latestTask?.status === 'awaiting_confirmation' ? 2 : 1

  return (
    <div className="space-y-5">
      <div className="flex items-center justify-between flex-wrap gap-3">
        <Stepper steps={['选择作品', '安全打包导出', '系统浏览器发布', '发布完成']} current={step} />
        <Badge tone="ok">推荐：0 脚本风控手动助手</Badge>
      </div>

      {/* Explicit non-official API notice */}
      <div className="card p-4 border-amber-400/50 bg-amber-50/70 dark:bg-amber-950/20 flex items-start gap-3 text-[13px]">
        <ShieldAlert className="w-5 h-5 text-amber-600 shrink-0 mt-0.5" />
        <div><div className="font-semibold">防限流与防脚本违规说明</div><div className="text-ink/80 mt-0.5">{acc.notice}</div></div>
      </div>

      {/* Account + Article */}
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-5 items-start">
        <div className="xl:col-span-7 space-y-5">
          <Card className="p-5 space-y-4">
            <CardHead title="作品选择与完整性校验" extra={aid && <Link to={`/editor?article=${aid}`} className="text-[12px] text-brand hover:underline">返回编辑 →</Link>} />
            <select className="input" value={aid || ''} onChange={(e) => { setTask(null); setPrepError(''); setPackInfo(null); setSp({ article: e.target.value }) }}>
              {articles.map((a: any) => <option key={a.id} value={a.id}>#{a.id} {a.title || '（无标题）'} ({a.image_count} 图)</option>)}
            </select>
            {rd && (
              <div className="grid grid-cols-2 gap-2 text-[12px]">
                {rd.checks.map((c: any) => (
                  <div key={c.key} className="flex items-center gap-1.5 p-2 rounded-xl bg-soft/60">
                    {c.ok ? <CheckCircle2 className="w-4 h-4 text-ok shrink-0" /> : <XCircle className="w-4 h-4 text-risk shrink-0" />}
                    <span>{c.msg}</span>
                  </div>
                ))}
              </div>
            )}
            {art?.quality?.ai_taste && (
              <div className="rounded-xl bg-soft/60 p-3 text-[12px] flex flex-wrap items-center justify-between gap-2">
                <div>
                  <span className="font-semibold">AI 味自检：</span>
                  <Badge tone={art.quality.ai_taste.level === 'low' ? 'ok' : art.quality.ai_taste.level === 'medium' ? 'warn' : 'risk'}>
                    {art.quality.ai_taste.score} 分（{art.quality.ai_taste.level === 'low' ? '较自然' : art.quality.ai_taste.level === 'medium' ? '略明显' : '偏重'}）
                  </Badge>
                  <span className="text-sub ml-2">{art.quality.ai_taste.tips?.[0]}</span>
                </div>
                {art.quality.ai_taste.level !== 'low' && (
                  <Link to={`/editor?article=${aid}`} className="text-brand hover:underline font-medium">去创作中心一键去 AI 味 →</Link>
                )}
              </div>
            )}
          </Card>

          {/* Primary 0-risk Safe Manual Publishing Assistant */}
          <Card className="p-5 space-y-4 border-brand/40">
            <CardHead title="安全手动发布助手（推荐 · 0 脚本风控）" extra={<Badge tone="ok">不注入自动化脚本</Badge>} />
            <div className="text-[12px] text-sub leading-relaxed">
              用你平时登录小红书的普通浏览器手工上传，平台完全无法识别为三方自动化工具。建议发布前顺手微调 1-2 句个人口吻，或插一张真实手机截图。
            </div>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5">
              <button className="btn-primary justify-start" disabled={!aid || busy === 'pack'} onClick={openPackFolder}>
                {busy === 'pack' ? <Spinner /> : <FolderOpen className="w-4 h-4" />}1. 打开图片文件夹（拖入上传）
              </button>
              <a href={aid ? `/api/visuals/articles/${aid}/export-zip` : '#'} className="btn-outline justify-start">
                <Archive className="w-4 h-4" />下载顺序图包 ZIP（01~{slides.length || 6}.png）
              </a>
              <button className="btn-soft justify-start" disabled={!art?.title} onClick={copyTitle}>
                <Copy className="w-4 h-4" />2a. 一键复制标题（{art?.title?.length || 0}字）
              </button>
              <button className="btn-soft justify-start" disabled={!art?.body} onClick={copyBodyAndTags}>
                <Copy className="w-4 h-4" />2b. 一键复制正文 + 话题
              </button>
            </div>
            {packInfo?.pack_dir && (
              <div className="rounded-xl bg-soft/60 p-2.5 text-[11px] text-sub break-all">
                已就绪：{packInfo.pack_dir}（含 {packInfo.image_count} 张 PNG + 发布文案.txt）
              </div>
            )}
            <div className="flex flex-wrap items-center gap-2 pt-2 border-t border-line">
              <a href="https://creator.xiaohongshu.com/publish/publish" target="_blank" rel="noreferrer" className="btn-coral">
                <ExternalLink className="w-4 h-4" />3. 用系统浏览器打开小红书创作者中心
              </a>
              <button className="btn-outline" disabled={!rd?.ok || !!busy} onClick={() => prepare(true)}>
                {busy === 'dry' ? <Spinner /> : <Eye className="w-4 h-4" />}本地演练预览
              </button>
            </div>
            <div className="flex flex-wrap items-center gap-2 pt-2 border-t border-line/60">
              <input className="input flex-1 min-w-[200px]" value={manualUrl} onChange={(e) => setManualUrl(e.target.value)} placeholder="4. 发布成功后可贴入笔记链接（选填）" />
              <button className="btn-primary" disabled={!aid} onClick={markManual}>
                <CheckCircle2 className="w-4 h-4" />已完成手动发布，记录台账
              </button>
            </div>
          </Card>

          {/* Collapsed high-risk Playwright automation */}
          <details className="card p-5 space-y-3 border-risk/30">
            <summary className="cursor-pointer list-none flex items-center justify-between text-[13px] font-semibold text-amber-700 dark:text-amber-300">
              <span className="flex items-center gap-2">
                <AlertTriangle className="w-4 h-4 text-risk shrink-0" />
                高风险实验功能：Playwright 浏览器自动填表（不推荐，易触发脚本违规）
              </span>
              <ChevronDown className="w-4 h-4" />
            </summary>
            <div className="pt-3 border-t border-line space-y-4">
              <div className="rounded-xl bg-risk/10 border border-risk/30 p-3 text-[12px] text-risk leading-relaxed">
                风险提示：小红书近期会直接检测自动化浏览器指纹并弹出【疑似使用三方工具或脚本自动浏览、查看或者发布来运营账号】。如你的账号已收到过该提醒，请勿继续点击以下自动登录/自动填充，改用上方的「安全手动发布助手」。
              </div>
              <div className="flex flex-wrap items-center justify-between gap-4">
                <div className="text-[13px] space-y-1 flex-1 min-w-[220px]">
                  <div className="flex items-center gap-2">
                    <span>昵称：<b>{acc.nickname || '—'}</b> · 浏览器：{acc.browser_status}</span>
                    <Badge tone={acc.login_status === 'logged_in' ? 'ok' : acc.login_status === 'paused_security' ? 'risk' : 'gray'}>{acc.login_status === 'logged_in' ? '已登录' : acc.login_status === 'paused_security' ? '安全验证暂停' : '未登录'}</Badge>
                  </div>
                  <div className="text-sub text-[12px]">上次登录：{fmtTime(acc.last_login_at, true)} · 上次检测：{fmtTime(acc.last_check_at, true)}</div>
                  {acc.note && <div className={`text-[12px] ${acc.browser_status === 'error' ? 'text-risk' : 'text-sub'}`}>{acc.note}</div>}
                </div>
                <div className="flex flex-wrap gap-2">
                  <button className="btn-outline" disabled={!!busy} onClick={login}>{busy === 'login' ? <Spinner /> : <LogIn className="w-4 h-4" />}打开浏览器登录</button>
                  <button className="btn-soft" disabled={!!busy} onClick={check}>{busy === 'check' ? <Spinner /> : <RefreshCw className="w-4 h-4" />}检测登录状态</button>
                  <button className="btn-ghost text-[12px]" disabled={!!busy} onClick={resetBrowser} title="关闭旧会话，保留已登录 Cookie">{busy === 'reset' ? <Spinner /> : <RotateCcw className="w-3.5 h-3.5" />}重启浏览器</button>
                </div>
              </div>
              <div className="flex flex-wrap items-center gap-2 pt-2 border-t border-line">
                <button className="btn-outline" disabled={!rd?.ok || !!busy} onClick={() => prepare(false)}>{busy === 'prep' ? <Spinner /> : <Send className="w-4 h-4" />}自动填充小红书并预览</button>
                {latestTask?.status === 'awaiting_confirmation' && (
                  <button className="btn-coral ml-auto" onClick={() => setConfirmOpen(true)}>确认并发布…</button>
                )}
              </div>

              {busy === 'prep' && (
                <div className="rounded-xl bg-brand-50/70 dark:bg-brand/15 border border-brand/30 p-3 text-[12px] flex items-center gap-2 text-brand">
                  <Spinner />
                  <span>正在唤起本地浏览器、上传 {slides.length} 张图片并自动填充标题与正文，请留意弹出的浏览器窗口…</span>
                </div>
              )}

              {prepError && (
                <div className="rounded-xl bg-risk/10 border border-risk/30 p-3 text-[12px] text-risk space-y-2">
                  <div className="flex items-start gap-2"><AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" /><span>{prepError}</span></div>
                  <div className="flex flex-wrap gap-2">
                    <button className="btn-outline !h-7 text-[11px]" onClick={resetBrowser}>重启浏览器</button>
                    <button className="btn-outline !h-7 text-[11px]" onClick={login}>重新打开浏览器登录</button>
                    <button className="btn-soft !h-7 text-[11px]" onClick={() => prepare(false)}>重试自动填充</button>
                  </div>
                </div>
              )}

              {latestTask && (
                <div className="rounded-xl border border-line p-3 text-[12px] space-y-2">
                  <div className="flex justify-between"><span>任务 #{latestTask.id} 状态：<b>{PUBLISH_STATUS[latestTask.status] || latestTask.status}</b></span></div>
                  {latestTask.error && <div className="text-risk flex gap-1"><AlertTriangle className="w-4 h-4 shrink-0" />{latestTask.error}</div>}
                  {latestTask.preview_url && <img src={latestTask.preview_url + '?t=' + Date.now()} className="rounded-xl border border-line max-h-64 object-contain" alt="预览截图" />}
                </div>
              )}
            </div>
          </details>

          <Card className="p-5">
            <CardHead title="发布记录" />
            {!records.length ? <div className="text-[13px] text-sub py-4">暂无发布记录</div> : (
              <div className="divide-y divide-line/60 text-[12px]">
                {records.map((r: any) => (
                  <div key={r.id} className="py-2.5 flex items-center justify-between gap-3">
                    <div><div className="font-medium">{r.title || `作品 #${r.article_id}`}</div><div className="text-sub">{r.detail} · {fmtTime(r.published_at, true)}</div></div>
                    <div className="flex items-center gap-2">
                      <Badge tone={r.result === 'success' ? 'ok' : r.result === 'failed' ? 'risk' : 'gray'}>{r.mode} / {r.result}</Badge>
                      {r.note_url && <a href={r.note_url} target="_blank" rel="noreferrer" className="text-brand"><ExternalLink className="w-3.5 h-3.5" /></a>}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </Card>
        </div>

        <Card className="xl:col-span-5 p-5">
          <CardHead title="手机端发布预览" />
          <PhonePreview title={art?.title || ''} body={art?.body || ''} hashtags={art?.hashtags || []} images={slides.filter((s: any) => s.url).map((s: any) => s.url)} nickname={acc.nickname || 'AI 创作者'} />
        </Card>
      </div>

      <ConfirmModal open={confirmOpen} onClose={() => setConfirmOpen(false)} onConfirm={doConfirm} loading={busy === 'pub'}
        title={dryConfirm ? '确认本地演练' : '最终确认发布到小红书'} confirmText={dryConfirm ? '完成演练' : '我已核对，确认发布'}>
        {dryConfirm ? '本地演练不会向小红书提交任何内容，仅测试确认流程。' : <>即将通过本地可见浏览器点击小红书「发布」按钮，发布作品《<b>{art?.title}</b>》（{slides.length} 张图）。请确认您已在预览中核对全部图文内容与话题。</>}
      </ConfirmModal>
    </div>
  )
}
