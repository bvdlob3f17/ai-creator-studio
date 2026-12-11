import { useEffect, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { useNavigate, useParams } from 'react-router-dom'
import { CheckCircle2, XCircle, Plus, Trash2, RefreshCw, KeyRound } from 'lucide-react'
import { api } from '../../services/api'
import { useUI } from '../../stores/ui'
import { Badge, Card, ConfirmModal, Loading, Modal, PageHeader, Spinner, Tabs, Toggle } from '../../components/ui'

export default function SettingsPage() {
  const { tab = 'persona' } = useParams()
  const nav = useNavigate()
  const { toast } = useUI()

  const setTab = (k: string) => nav(`/settings/${k}`)

  return (
    <div className="space-y-5">
      <PageHeader title="系统设置" desc="配置博主人设、大模型与图像服务、全球信源与发布参数（API Key 仅保存在本地或环境变量）" />
      <Tabs tabs={[{ key: 'persona', label: 'AI 博主人设' }, { key: 'models', label: '模型与 API' }, { key: 'sources', label: '数据源管理' }, { key: 'system', label: '系统与发布配置' }]}
        value={tab} onChange={setTab} />
      {tab === 'persona' && <PersonaTab />}
      {tab === 'models' && <ModelsTab />}
      {tab === 'sources' && <SourcesTab />}
      {tab === 'system' && <SystemTab />}
    </div>
  )
}

function PersonaTab() {
  const { toast } = useUI()
  const { data, isLoading } = useQuery({ queryKey: ['persona'], queryFn: () => api.get('/api/settings/kv/persona') })
  const [f, setF] = useState<any>(null)
  useEffect(() => { if (data) setF(data) }, [data])
  if (isLoading || !f) return <Loading />
  const save = async () => { await api.put('/api/settings/kv/persona', f); toast('博主人设已保存，写作与图片生成将自动读取', 'ok') }
  return (
    <Card className="p-6 space-y-4 max-w-4xl">
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        <div><label className="label">账号名称</label><input className="input" value={f.name || ''} onChange={(e) => setF({ ...f, name: e.target.value })} /></div>
        <div><label className="label">账号水印</label><input className="input" value={f.watermark || ''} onChange={(e) => setF({ ...f, watermark: e.target.value })} /></div>
        <div className="md:col-span-2"><label className="label">账号简介 / 定位</label><textarea className="textarea h-20" value={f.bio || ''} onChange={(e) => setF({ ...f, bio: e.target.value })} /></div>
        <div><label className="label">目标受众</label><input className="input" value={f.audience || ''} onChange={(e) => setF({ ...f, audience: e.target.value })} /></div>
        <div><label className="label">表达风格</label><input className="input" value={f.tone || ''} onChange={(e) => setF({ ...f, tone: e.target.value })} /></div>
        <div><label className="label">常用词汇（逗号分隔）</label><input className="input" value={(f.favorite_words || []).join('，')} onChange={(e) => setF({ ...f, favorite_words: e.target.value.split(/[,，]/).map((s) => s.trim()).filter(Boolean) })} /></div>
        <div><label className="label">禁用表达（逗号分隔，质检将拦截）</label><input className="input" value={(f.banned_words || []).join('，')} onChange={(e) => setF({ ...f, banned_words: e.target.value.split(/[,，]/).map((s) => s.trim()).filter(Boolean) })} /></div>
        <div><label className="label">品牌主色 / 强调色</label><div className="flex gap-2"><input type="color" className="h-9 w-12 rounded border border-line" value={f.brand_color || '#6D5EF5'} onChange={(e) => setF({ ...f, brand_color: e.target.value })} /><input type="color" className="h-9 w-12 rounded border border-line" value={f.accent_color || '#FF4D5E'} onChange={(e) => setF({ ...f, accent_color: e.target.value })} /></div></div>
        <div><label className="label">版权声明</label><input className="input" value={f.copyright || ''} onChange={(e) => setF({ ...f, copyright: e.target.value })} /></div>
      </div>
      <button className="btn-primary" onClick={save}>保存人设配置</button>
    </Card>
  )
}

function ModelsTab() {
  const { toast } = useUI()
  const { data: list = [], isLoading, refetch } = useQuery({ queryKey: ['models'], queryFn: () => api.get('/api/settings/models') })
  const { data: envs = {} } = useQuery({ queryKey: ['envs'], queryFn: () => api.get('/api/settings/env-status') })
  const { data: cliEng } = useQuery({ queryKey: ['agent-engines'], queryFn: () => api.get('/api/agent/engines') })
  const [testing, setTesting] = useState<number | null>(null)
  const [edit, setEdit] = useState<any>(null)
  const [keyInput, setKeyInput] = useState('')

  const test = async (id: number) => {
    setTesting(id)
    try { const r = await api.post(`/api/settings/models/${id}/test`); toast(r.message, r.ok ? 'ok' : 'err'); refetch() }
    catch (e: any) { toast(e.message, 'err') } finally { setTesting(null) }
  }
  const saveEdit = async () => {
    const body: any = { name: edit.name, base_url: edit.base_url, model: edit.model, api_key_env: edit.api_key_env, enabled: edit.enabled, is_default: edit.is_default }
    if (keyInput.trim()) body.api_key = keyInput.trim()
    await api.patch(`/api/settings/models/${edit.id}`, body)
    setEdit(null); setKeyInput(''); refetch(); toast('配置已保存', 'ok')
  }

  if (isLoading) return <Loading />
  const kinds: [string, string][] = [['llm', '大语言模型'], ['image', '图像生成服务'], ['search', '搜索服务'], ['automation', '自动化与浏览器']]
  return (
    <div className="space-y-4">
      <Card className="p-4 space-y-2 text-[12px]">
        <div className="font-semibold text-[13px] flex items-center gap-2">CLI Agent 引擎（参考 WorkBuddy 架构 · 免 HTTP Key）</div>
        <div className="flex flex-wrap gap-2">
          {(cliEng?.cli_engines || []).map((c: any) => (
            <Badge key={c.provider} tone={c.available ? 'ok' : 'gray'}>{c.name}：{c.available ? `${c.version || '已安装'} (${c.path})` : '未检测到'}</Badge>
          ))}
        </div>
      </Card>
      <Card className="p-4 flex flex-wrap items-center gap-2 text-[12px]">
        <KeyRound className="w-4 h-4 text-brand" /><span>系统环境变量检测：</span>
        {Object.entries(envs).map(([k, ok]) => <Badge key={k} tone={ok ? 'ok' : 'gray'}>{k} {ok ? '已设置' : '未设置'}</Badge>)}
      </Card>
      {kinds.map(([k, title]) => (
        <Card key={k} className="p-5 space-y-3">
          <div className="font-semibold text-[15px]">{title}</div>
          <div className="divide-y divide-line/60">
            {list.filter((m: any) => m.kind === k).map((m: any) => (
              <div key={m.id} className="py-3 flex flex-wrap items-center justify-between gap-3 text-[13px]">
                <div className="space-y-0.5">
                  <div className="flex items-center gap-2">
                    <b>{m.name}</b>
                    {m.is_default && <Badge tone="brand">默认</Badge>}
                    <Badge tone={m.key_configured ? 'ok' : 'warn'}>{m.key_configured ? `密钥就绪 (${m.key_masked || '无需'})` : '未配置密钥'}</Badge>
                    {m.last_test_ok !== null && (m.last_test_ok ? <CheckCircle2 className="w-4 h-4 text-ok" /> : <XCircle className="w-4 h-4 text-risk" />)}
                  </div>
                  <div className="text-[12px] text-sub">模型：{m.model || '—'} · 地址：{m.base_url || '—'} · 调用 {m.call_count} 次 / 错误 {m.error_count} 次</div>
                  {m.last_test_msg && <div className="text-[12px] text-sub">最近测试：{m.last_test_msg}</div>}
                </div>
                <div className="flex items-center gap-2">
                  <Toggle checked={m.enabled} onChange={async (v) => { await api.patch(`/api/settings/models/${m.id}`, { enabled: v }); refetch() }} />
                  <button className="btn-outline !h-8" onClick={() => { setEdit(m); setKeyInput('') }}>编辑</button>
                  <button className="btn-soft !h-8" disabled={testing === m.id} onClick={() => test(m.id)}>{testing === m.id ? <Spinner /> : <RefreshCw className="w-3.5 h-3.5" />}测试</button>
                </div>
              </div>
            ))}
          </div>
        </Card>
      ))}

      <Modal open={!!edit} onClose={() => setEdit(null)} title={`配置 · ${edit?.name}`}
        footer={<><button className="btn-outline" onClick={() => setEdit(null)}>取消</button><button className="btn-primary" onClick={saveEdit}>保存</button></>}>
        {edit && (
          <div className="space-y-3">
            <div><label className="label">名称</label><input className="input" value={edit.name} onChange={(e) => setEdit({ ...edit, name: e.target.value })} /></div>
            <div><label className="label">Base URL</label><input className="input" value={edit.base_url} onChange={(e) => setEdit({ ...edit, base_url: e.target.value })} /></div>
            <div><label className="label">模型名</label><input className="input" value={edit.model} onChange={(e) => setEdit({ ...edit, model: e.target.value })} /></div>
            <div><label className="label">环境变量名（推荐）</label><input className="input" value={edit.api_key_env} onChange={(e) => setEdit({ ...edit, api_key_env: e.target.value })} /></div>
            <div><label className="label">本地覆盖 API Key（留空表示不修改；仅存本地数据库，不回显）</label><input type="password" className="input" value={keyInput} onChange={(e) => setKeyInput(e.target.value)} placeholder="sk-..." /></div>
            <label className="flex items-center gap-2 text-[13px]"><input type="checkbox" checked={edit.is_default} onChange={(e) => setEdit({ ...edit, is_default: e.target.checked })} />设为该类型默认</label>
          </div>
        )}
      </Modal>
    </div>
  )
}

function SourcesTab() {
  const { toast } = useUI()
  const { data: list = [], isLoading, refetch } = useQuery({ queryKey: ['sources'], queryFn: () => api.get('/api/settings/sources') })
  const [open, setOpen] = useState(false)
  const [n, setN] = useState({ name: '', type: 'rss', url: '', is_official: false })
  const [delId, setDelId] = useState<number | null>(null)
  if (isLoading) return <Loading />
  return (
    <Card className="p-5 space-y-3">
      <div className="flex justify-between items-center"><span className="font-semibold text-[15px]">全球信源列表（{list.length}）</span>
        <button className="btn-primary" onClick={() => setOpen(true)}><Plus className="w-4 h-4" />添加 RSS / 信源</button></div>
      <div className="divide-y divide-line/60 text-[13px]">
        {list.map((s: any) => (
          <div key={s.id} className="py-2.5 flex items-center justify-between gap-3">
            <div className="min-w-0">
              <div className="flex items-center gap-2"><b>{s.name}</b><Badge>{s.type}</Badge>{s.is_official && <Badge tone="brand">官方</Badge>}
                <Badge tone={s.last_status === 'ok' ? 'ok' : s.last_status === 'error' ? 'risk' : 'gray'}>{s.last_status} ({s.last_count})</Badge></div>
              <div className="text-[11px] text-sub truncate">{s.url} {s.last_error && `· 错误: ${s.last_error}`}</div>
            </div>
            <div className="flex items-center gap-2">
              <Toggle checked={s.enabled} onChange={async (v) => { await api.patch(`/api/settings/sources/${s.id}`, { enabled: v }); refetch() }} />
              <button className="btn-ghost text-risk !px-2" onClick={() => setDelId(s.id)}><Trash2 className="w-4 h-4" /></button>
            </div>
          </div>
        ))}
      </div>
      <Modal open={open} onClose={() => setOpen(false)} title="添加数据源"
        footer={<><button className="btn-outline" onClick={() => setOpen(false)}>取消</button><button className="btn-primary" onClick={async () => { await api.post('/api/settings/sources', n); setOpen(false); refetch(); toast('已添加', 'ok') }}>添加</button></>}>
        <div className="space-y-3">
          <div><label className="label">名称</label><input className="input" value={n.name} onChange={(e) => setN({ ...n, name: e.target.value })} /></div>
          <div><label className="label">类型</label><select className="input" value={n.type} onChange={(e) => setN({ ...n, type: e.target.value })}><option value="rss">RSS</option><option value="hackernews">Hacker News</option><option value="github">GitHub</option></select></div>
          <div><label className="label">URL</label><input className="input" value={n.url} onChange={(e) => setN({ ...n, url: e.target.value })} placeholder="https://..." /></div>
          <label className="flex items-center gap-2 text-[13px]"><input type="checkbox" checked={n.is_official} onChange={(e) => setN({ ...n, is_official: e.target.checked })} />官方信源</label>
        </div>
      </Modal>
      <ConfirmModal open={!!delId} onClose={() => setDelId(null)} title="删除信源" danger confirmText="确认"
        onConfirm={async () => { await api.del(`/api/settings/sources/${delId}?confirm=true`); setDelId(null); refetch() }}>确定删除此信源？</ConfirmModal>
    </Card>
  )
}

function SystemTab() {
  const { toast } = useUI()
  const { data: pub } = useQuery({ queryKey: ['set-pub'], queryFn: () => api.get('/api/settings/kv/publishing') })
  const { data: sys } = useQuery({ queryKey: ['set-sys'], queryFn: () => api.get('/api/settings/kv/system') })
  const [p, setP] = useState<any>(null)
  const [s, setS] = useState<any>(null)
  useEffect(() => { if (pub) setP(pub) }, [pub])
  useEffect(() => { if (sys) setS(sys) }, [sys])
  if (!p || !s) return <Loading />
  const save = async () => { await api.put('/api/settings/kv/publishing', p); await api.put('/api/settings/kv/system', s); toast('系统与发布配置已保存', 'ok') }
  return (
    <Card className="p-6 space-y-4 max-w-3xl">
      <div className="grid grid-cols-2 gap-4">
        <div><label className="label">每日计划发布数</label><input type="number" min={1} className="input" value={p.daily_target} onChange={(e) => setP({ ...p, daily_target: Number(e.target.value) })} /></div>
        <div><label className="label">默认发布时间</label><input type="time" className="input" value={p.default_time} onChange={(e) => setP({ ...p, default_time: e.target.value })} /></div>
        <div><label className="label">图片输出宽度 (px)</label><input type="number" className="input" value={p.image_width} onChange={(e) => setP({ ...p, image_width: Number(e.target.value) })} /></div>
        <div><label className="label">图片输出高度 (px)</label><input type="number" className="input" value={p.image_height} onChange={(e) => setP({ ...p, image_height: Number(e.target.value) })} /></div>
        <div><label className="label">默认情报时间窗口（小时）</label><input type="number" min={1} className="input" value={s.intel_window_hours} onChange={(e) => setS({ ...s, intel_window_hours: Number(e.target.value) })} /></div>
      </div>
      <button className="btn-primary" onClick={save}>保存配置</button>
    </Card>
  )
}
