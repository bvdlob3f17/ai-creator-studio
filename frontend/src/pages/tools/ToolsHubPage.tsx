import { useRef, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import {
  Wrench, Plus, Search, Play, Trash2, Upload, Sparkles, CheckCircle2,
  XCircle, Plug, BookOpen, Globe2, Bot, Headphones, X,
} from 'lucide-react'
import { api } from '../../services/api'
import { useUI } from '../../stores/ui'
import { Badge, Card, ConfirmModal, Empty, Loading, Spinner, Tabs, cn } from '../../components/ui'

const TYPE_META: Record<string, { label: string; tone: 'brand' | 'ok' | 'blue' | 'gray' }> = {
  mcp: { label: 'MCP Server', tone: 'brand' },
  skill: { label: 'Agent Skill', tone: 'ok' },
  http_tool: { label: 'HTTP 工具', tone: 'blue' },
  ai_tool: { label: 'AI 工具', tone: 'gray' },
}

export default function ToolsHubPage() {
  const qc = useQueryClient()
  const { toast } = useUI()
  const fileRef = useRef<HTMLInputElement>(null)

  const [extType, setExtType] = useState('all')
  const [q, setQ] = useState('')
  const [tplOpen, setTplOpen] = useState(false)
  const [createOpen, setCreateOpen] = useState(false)
  const [delId, setDelId] = useState<number | null>(null)
  const [testingId, setTestingId] = useState<number | null>(null)

  const [form, setForm] = useState({
    name: '',
    ext_type: 'mcp',
    transport: 'stdio',
    description: '',
    command: 'npx',
    argsText: '-y @modelcontextprotocol/server-filesystem .',
    endpoint_url: '',
    skill_markdown: '',
    attach_to_agent: true,
    attach_to_cs: false,
  })

  const { data: listRes, isLoading, refetch } = useQuery({
    queryKey: ['tools-list', extType, q],
    queryFn: () => api.get(`/api/tools?ext_type=${encodeURIComponent(extType)}&q=${encodeURIComponent(q)}`),
  })

  const { data: tplRes } = useQuery({
    queryKey: ['tools-templates'],
    queryFn: () => api.get('/api/tools/templates'),
    enabled: tplOpen,
  })

  const items: any[] = listRes?.items || []
  const templates: any[] = tplRes?.items || []

  const toggleField = async (item: any, field: 'enabled' | 'attach_to_agent' | 'attach_to_cs') => {
    await api.patch(`/api/tools/${item.id}`, { [field]: !item[field] })
    refetch()
    toast('扩展挂载状态已更新', 'ok')
  }

  const runTest = async (id: number) => {
    setTestingId(id)
    try {
      const r = await api.post(`/api/tools/${id}/test`, {})
      toast(r.message || (r.ok ? '连通测试通过' : '测试未通过'), r.ok ? 'ok' : 'err')
      refetch()
    } catch (e: any) {
      toast(e.message || '测试失败', 'err')
    } finally {
      setTestingId(null)
    }
  }

  const installTemplate = async (slug: string) => {
    const r = await api.post(`/api/tools/install-template/${slug}`, {})
    toast(r.already_existed ? '该扩展已存在并已启用' : `已接入「${r.item?.name}」`, 'ok')
    refetch()
  }

  const createCustom = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!form.name.trim()) return
    const args = form.argsText.trim() ? form.argsText.trim().split(/\s+/) : []
    await api.post('/api/tools', {
      name: form.name.trim(),
      ext_type: form.ext_type,
      transport: form.transport,
      description: form.description.trim(),
      command: form.command.trim(),
      args,
      endpoint_url: form.endpoint_url.trim(),
      skill_markdown: form.skill_markdown,
      attach_to_agent: form.attach_to_agent,
      attach_to_cs: form.attach_to_cs,
    })
    setCreateOpen(false)
    setForm({ ...form, name: '', description: '', endpoint_url: '', skill_markdown: '' })
    refetch()
    toast('新扩展已注册到 AI 工具库', 'ok')
  }

  const onImportSkill = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const f = e.target.files?.[0]
    if (!f) return
    const fd = new FormData()
    fd.append('file', f)
    const r = await fetch('/api/tools/import-skill-file', { method: 'POST', credentials: 'include', body: fd })
    if (!r.ok) {
      toast('导入 Skill 文件失败', 'err')
    } else {
      toast('已成功导入 SKILL.md 扩展', 'ok')
      refetch()
    }
    e.target.value = ''
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-[20px] font-bold tracking-tight flex items-center gap-2">
            <Wrench className="w-5 h-5 text-brand" />AI 工具库 · MCP & Skill 扩展中心
          </h1>
          <p className="text-[12.5px] text-sub mt-0.5">
            自主接入 MCP Server（stdio / SSE / HTTP）、Agent Skill（SKILL.md）与外部 API 工具，一键挂载到 AI 智能体与智能客服
          </p>
        </div>
        <div className="flex items-center gap-2">
          <input ref={fileRef} type="file" accept=".md,.txt" className="hidden" onChange={onImportSkill} />
          <button className="btn-outline" onClick={() => fileRef.current?.click()}>
            <Upload className="w-4 h-4" />导入 SKILL.md
          </button>
          <button className="btn-soft" data-testid="tools-open-templates" onClick={() => setTplOpen(true)}>
            <Sparkles className="w-4 h-4" />模板市场一键接入
          </button>
          <button className="btn-primary" data-testid="tools-open-create" onClick={() => setCreateOpen(true)}>
            <Plus className="w-4 h-4" />接入新工具 / MCP
          </button>
        </div>
      </div>

      <Card className="p-3.5 flex flex-wrap items-center justify-between gap-3">
        <Tabs
          tabs={[
            { key: 'all', label: '全部扩展' },
            { key: 'mcp', label: 'MCP Server' },
            { key: 'skill', label: 'Agent Skill' },
            { key: 'http_tool', label: 'HTTP 工具' },
            { key: 'ai_tool', label: 'AI 内置工具' },
          ]}
          value={extType}
          onChange={setExtType}
        />
        <div className="relative w-64">
          <Search className="w-4 h-4 absolute left-3 top-1/2 -translate-y-1/2 text-sub" />
          <input
            value={q}
            onChange={(e) => setQ(e.target.value)}
            placeholder="搜索名称、标签或协议…"
            className="input !pl-9"
          />
        </div>
      </Card>

      {isLoading ? <Loading /> : items.length === 0 ? (
        <Empty
          icon={<Plug className="w-6 h-6" />}
          title="暂无匹配的扩展工具"
          desc="点击右上角「模板市场一键接入」或「接入新工具 / MCP」添加扩展。"
        />
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-3.5">
          {items.map((it) => {
            const tm = TYPE_META[it.ext_type] || TYPE_META.ai_tool
            return (
              <Card key={it.id} data-testid={`tool-card-${it.slug}`} className="enterprise-card p-4 flex flex-col justify-between gap-3">
                <div className="space-y-2">
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      <div className="font-semibold text-[14px] truncate">{it.name}</div>
                      <div className="flex items-center gap-1.5 mt-1">
                        <Badge tone={tm.tone}>{tm.label}</Badge>
                        <Badge tone="gray">{it.transport}</Badge>
                        {it.last_test_ok === true && (
                          <span className="inline-flex items-center gap-1 text-[11px] text-emerald-600 dark:text-emerald-400">
                            <CheckCircle2 className="w-3.5 h-3.5" />可用
                          </span>
                        )}
                        {it.last_test_ok === false && (
                          <span className="inline-flex items-center gap-1 text-[11px] text-risk">
                            <XCircle className="w-3.5 h-3.5" />待配置
                          </span>
                        )}
                      </div>
                    </div>
                    <label className="inline-flex items-center gap-1.5 text-[11.5px] cursor-pointer shrink-0">
                      <input type="checkbox" checked={it.enabled} onChange={() => toggleField(it, 'enabled')} className="accent-brand" />
                      <span>{it.enabled ? '已启用' : '已停用'}</span>
                    </label>
                  </div>

                  <p className="text-[12px] text-sub leading-relaxed line-clamp-2">{it.description || '自定义工作台扩展工具'}</p>

                  {it.transport === 'stdio' && it.command && (
                    <div className="text-[11px] font-mono bg-soft/70 rounded-lg px-2.5 py-1.5 text-ink/80 truncate">
                      {it.command} {(it.args || []).join(' ')}
                    </div>
                  )}
                  {(it.transport === 'http' || it.transport === 'sse') && it.endpoint_url && (
                    <div className="text-[11px] font-mono bg-soft/70 rounded-lg px-2.5 py-1.5 text-ink/80 truncate flex items-center gap-1.5">
                      <Globe2 className="w-3 h-3 shrink-0" />{it.endpoint_url}
                    </div>
                  )}
                  {it.last_test_msg && (
                    <div className="text-[11px] text-sub truncate" title={it.last_test_msg}>
                      探测结果：{it.last_test_msg}
                    </div>
                  )}
                </div>

                <div className="pt-2.5 border-t border-line/70 flex items-center justify-between gap-2 text-[11.5px]">
                  <div className="flex items-center gap-2">
                    <button
                      type="button"
                      onClick={() => toggleField(it, 'attach_to_agent')}
                      className={cn(
                        'inline-flex items-center gap-1 px-2 py-1 rounded-lg border transition-colors',
                        it.attach_to_agent ? 'border-brand/40 bg-brand-50/70 text-brand dark:bg-brand/20' : 'border-line text-sub'
                      )}
                    >
                      <Bot className="w-3 h-3" />AI 智能体
                    </button>
                    <button
                      type="button"
                      onClick={() => toggleField(it, 'attach_to_cs')}
                      className={cn(
                        'inline-flex items-center gap-1 px-2 py-1 rounded-lg border transition-colors',
                        it.attach_to_cs ? 'border-emerald-500/40 bg-emerald-500/10 text-emerald-600 dark:text-emerald-300' : 'border-line text-sub'
                      )}
                    >
                      <Headphones className="w-3 h-3" />智能客服
                    </button>
                  </div>
                  <div className="flex items-center gap-1">
                    <button
                      type="button"
                      data-testid={`tool-test-${it.slug}`}
                      disabled={testingId === it.id}
                      onClick={() => runTest(it.id)}
                      className="btn-outline !h-7 !px-2 text-[11px]"
                    >
                      {testingId === it.id ? <Spinner className="w-3 h-3" /> : <Play className="w-3 h-3" />}测试
                    </button>
                    <button
                      type="button"
                      onClick={() => setDelId(it.id)}
                      className="icon-btn !w-7 !h-7 hover:!text-risk"
                      title="删除扩展"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  </div>
                </div>
              </Card>
            )
          })}
        </div>
      )}

      {/* Template Drawer */}
      {tplOpen && (
        <div className="fixed inset-0 z-50 bg-black/45 backdrop-blur-sm flex justify-end">
          <div className="w-full max-w-lg bg-card h-full p-5 overflow-y-auto space-y-4 shadow-2xl border-l border-line">
            <div className="flex items-center justify-between">
              <div className="font-bold text-[16px] flex items-center gap-2"><Sparkles className="w-4 h-4 text-brand" />MCP & Skill 官方精选模板</div>
              <button className="btn-ghost !px-2" onClick={() => setTplOpen(false)}><X className="w-4 h-4" /></button>
            </div>
            <div className="space-y-2.5">
              {templates.map((t) => (
                <Card key={t.slug} className="p-3.5 flex items-start justify-between gap-3">
                  <div className="space-y-1 min-w-0">
                    <div className="font-semibold text-[13.5px]">{t.name}</div>
                    <div className="flex gap-1.5">
                      <Badge tone="brand">{t.ext_type}</Badge>
                      <Badge tone="gray">{t.transport}</Badge>
                    </div>
                    <p className="text-[12px] text-sub leading-relaxed">{t.description}</p>
                  </div>
                  <button
                    type="button"
                    data-testid={`install-tpl-${t.slug}`}
                    onClick={() => installTemplate(t.slug)}
                    className="btn-primary !h-8 !px-3 text-[12px] shrink-0"
                  >
                    接入
                  </button>
                </Card>
              ))}
            </div>
          </div>
        </div>
      )}

      {/* Create Custom Extension Modal */}
      {createOpen && (
        <div className="fixed inset-0 z-50 bg-black/45 backdrop-blur-sm grid place-items-center p-4">
          <Card className="w-full max-w-lg p-5 space-y-3.5 max-h-[90vh] overflow-y-auto">
            <div className="flex items-center justify-between font-bold text-[15px]">
              <span className="flex items-center gap-2"><BookOpen className="w-4 h-4 text-brand" />自定义接入 MCP / Skill / 工具</span>
              <button className="btn-ghost !px-2" onClick={() => setCreateOpen(false)}><X className="w-4 h-4" /></button>
            </div>
            <form onSubmit={createCustom} className="space-y-3 text-[13px]">
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="label">扩展类型</label>
                  <select className="input" value={form.ext_type} onChange={(e) => setForm({ ...form, ext_type: e.target.value })}>
                    <option value="mcp">MCP Server</option>
                    <option value="skill">Agent Skill</option>
                    <option value="http_tool">HTTP API 工具</option>
                    <option value="ai_tool">AI 工具</option>
                  </select>
                </div>
                <div>
                  <label className="label">传输协议</label>
                  <select className="input" value={form.transport} onChange={(e) => setForm({ ...form, transport: e.target.value })}>
                    <option value="stdio">stdio（本地命令）</option>
                    <option value="http">http（REST API）</option>
                    <option value="sse">sse（远程 MCP）</option>
                    <option value="markdown">markdown（Skill 规范）</option>
                  </select>
                </div>
              </div>
              <div>
                <label className="label">工具名称 *</label>
                <input className="input" required value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} placeholder="如：GitHub MCP / 电商订单查询 API" />
              </div>
              <div>
                <label className="label">能力说明</label>
                <input className="input" value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} placeholder="简述该工具的用途与触发时机" />
              </div>
              {form.transport === 'stdio' && (
                <div className="grid grid-cols-3 gap-2">
                  <div>
                    <label className="label">命令</label>
                    <input className="input" value={form.command} onChange={(e) => setForm({ ...form, command: e.target.value })} />
                  </div>
                  <div className="col-span-2">
                    <label className="label">启动参数（空格分隔）</label>
                    <input className="input" value={form.argsText} onChange={(e) => setForm({ ...form, argsText: e.target.value })} />
                  </div>
                </div>
              )}
              {(form.transport === 'http' || form.transport === 'sse') && (
                <div>
                  <label className="label">Endpoint URL</label>
                  <input className="input" value={form.endpoint_url} onChange={(e) => setForm({ ...form, endpoint_url: e.target.value })} placeholder="https://api.example.com/mcp" />
                </div>
              )}
              {form.transport === 'markdown' && (
                <div>
                  <label className="label">Skill Markdown 规范正文</label>
                  <textarea className="textarea h-28" value={form.skill_markdown} onChange={(e) => setForm({ ...form, skill_markdown: e.target.value })} placeholder="# 技能规范..." />
                </div>
              )}
              <div className="flex items-center gap-4 text-[12px]">
                <label className="flex items-center gap-1.5 cursor-pointer"><input type="checkbox" checked={form.attach_to_agent} onChange={(e) => setForm({ ...form, attach_to_agent: e.target.checked })} />挂载到 AI 智能体</label>
                <label className="flex items-center gap-1.5 cursor-pointer"><input type="checkbox" checked={form.attach_to_cs} onChange={(e) => setForm({ ...form, attach_to_cs: e.target.checked })} />挂载到智能客服</label>
              </div>
              <div className="flex justify-end gap-2 pt-2">
                <button type="button" className="btn-ghost" onClick={() => setCreateOpen(false)}>取消</button>
                <button type="submit" className="btn-primary">保存并接入</button>
              </div>
            </form>
          </Card>
        </div>
      )}

      <ConfirmModal
        open={!!delId}
        onClose={() => setDelId(null)}
        title="删除扩展"
        danger
        confirmText="确认删除"
        onConfirm={async () => {
          await api.del(`/api/tools/${delId}?confirm=true`)
          setDelId(null)
          qc.invalidateQueries({ queryKey: ['tools-list'] })
          toast('已删除扩展', 'ok')
        }}
      >
        确定从 AI 工具库中移除该扩展吗？
      </ConfirmModal>
    </div>
  )
}
