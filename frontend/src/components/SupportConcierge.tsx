import { useEffect, useMemo, useRef, useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import {
  ArrowRight, BookmarkPlus, CheckCircle2, Compass, GripHorizontal,
  Headphones, HelpCircle, Map as MapIcon, RotateCcw, Search, Send,
  Sparkles, Trash2, X, AlertCircle,
} from 'lucide-react'
import { api } from '../services/api'
import { useUI } from '../stores/ui'
import { cn, Spinner } from './ui'

interface ActionLink {
  id: string
  label: string
  route: string
  group: string
  summary?: string
}

interface ChatMsg {
  id: string
  role: 'user' | 'assistant'
  content: string
  status?: 'matched' | 'unsupported' | 'overview'
  source?: string
  actions?: ActionLink[]
  follow_ups?: string[]
  can_log_wishlist?: boolean
  query_for_wishlist?: string
  wishlist_logged?: boolean
}

const FAB_POS_KEY = 'acs_support_fab_pos_v1'
const MSG_STORAGE_KEY = 'acs_support_messages_v1'
const NUDGE_DISMISS_KEY = 'acs_support_nudge_dismissed'
const FAB_SIZE = 56
const PANEL_W = 392
const PANEL_MAX_H = 580

function defaultFabPos() {
  if (typeof window === 'undefined') return { x: 1120, y: 740 }
  return {
    x: Math.max(16, window.innerWidth - FAB_SIZE - 24),
    y: Math.max(48, window.innerHeight - FAB_SIZE - 24),
  }
}

function clampFabPos(pos: { x: number; y: number }) {
  if (typeof window === 'undefined') return pos
  const maxX = Math.max(16, window.innerWidth - FAB_SIZE - 16)
  const maxY = Math.max(48, window.innerHeight - FAB_SIZE - 16)
  return {
    x: Math.min(Math.max(16, pos.x), maxX),
    y: Math.min(Math.max(48, pos.y), maxY),
  }
}

function loadFabPos() {
  try {
    const raw = localStorage.getItem(FAB_POS_KEY)
    if (raw) {
      const parsed = JSON.parse(raw)
      if (typeof parsed?.x === 'number' && typeof parsed?.y === 'number') {
        return clampFabPos(parsed)
      }
    }
  } catch { /* ignore */ }
  return defaultFabPos()
}

function clampPanelPos(x: number, y: number, panelH: number) {
  const maxX = Math.max(12, window.innerWidth - PANEL_W - 12)
  const maxY = Math.max(46, window.innerHeight - panelH - 12)
  return {
    x: Math.min(Math.max(12, x), maxX),
    y: Math.min(Math.max(46, y), maxY),
  }
}

function renderFormattedText(text: string) {
  return text.split('\n').map((line, idx) => {
    const parts = line.split(/(\*\*[^*]+\*\*|`[^`]+`)/g)
    return (
      <div key={idx} className={cn(line.trim() === '' ? 'h-2' : 'leading-relaxed')}>
        {parts.map((part, pIdx) => {
          if (part.startsWith('**') && part.endsWith('**')) {
            return <strong key={pIdx} className="font-semibold text-ink">{part.slice(2, -2)}</strong>
          }
          if (part.startsWith('`') && part.endsWith('`')) {
            return <code key={pIdx} className="px-1.5 py-0.5 rounded bg-soft text-brand text-[11px] font-mono">{part.slice(1, -1)}</code>
          }
          return <span key={pIdx}>{part}</span>
        })}
      </div>
    )
  })
}

export default function SupportConcierge() {
  const location = useLocation()
  const navigate = useNavigate()
  const { toast } = useUI()

  const fullRoute = `${location.pathname}${location.search}`
  const [open, setOpen] = useState(false)
  const [tab, setTab] = useState<'chat' | 'map'>('chat')
  const [fabPos, setFabPos] = useState(loadFabPos)
  const [panelOverride, setPanelOverride] = useState<{ x: number; y: number } | null>(null)
  const [nudgeDismissed, setNudgeDismissed] = useState(() => sessionStorage.getItem(NUDGE_DISMISS_KEY) === '1')
  const [input, setInput] = useState('')
  const [mapQuery, setMapQuery] = useState('')
  const [sending, setSending] = useState(false)
  const [messages, setMessages] = useState<ChatMsg[]>(() => {
    try {
      const raw = sessionStorage.getItem(MSG_STORAGE_KEY)
      return raw ? JSON.parse(raw) : []
    } catch {
      return []
    }
  })

  const scrollRef = useRef<HTMLDivElement>(null)
  const fabDragRef = useRef<{ startX: number; startY: number; origX: number; origY: number; moved: boolean } | null>(null)
  const panelDragRef = useRef<{ startX: number; startY: number; origX: number; origY: number } | null>(null)

  const { data: cfg } = useQuery({
    queryKey: ['support-config', location.pathname],
    queryFn: () => api.get(`/api/support/config?route=${encodeURIComponent(fullRoute)}`),
    staleTime: 60_000,
  })

  const { data: catalogRes } = useQuery({
    queryKey: ['support-catalog'],
    queryFn: () => api.get('/api/support/catalog'),
    staleTime: 300_000,
    enabled: open,
  })

  useEffect(() => {
    try {
      sessionStorage.setItem(MSG_STORAGE_KEY, JSON.stringify(messages.slice(-30)))
    } catch { /* ignore */ }
    if (open && scrollRef.current) {
      scrollRef.current.scrollTop = scrollRef.current.scrollHeight
    }
  }, [messages, open, sending])

  useEffect(() => {
    const onResize = () => {
      setFabPos((prev) => {
        const clamped = clampFabPos(prev)
        localStorage.setItem(FAB_POS_KEY, JSON.stringify(clamped))
        return clamped
      })
      setPanelOverride((prev) => {
        if (!prev) return null
        const ph = Math.min(PANEL_MAX_H, window.innerHeight - 96)
        return clampPanelPos(prev.x, prev.y, ph)
      })
    }
    window.addEventListener('resize', onResize)
    return () => window.removeEventListener('resize', onResize)
  }, [])

  // Smart panel anchor near FAB when user hasn't manually dragged the panel
  const panelPos = useMemo(() => {
    if (typeof window === 'undefined') return { x: 800, y: 120, h: PANEL_MAX_H }
    const ph = Math.min(PANEL_MAX_H, window.innerHeight - 96)
    if (panelOverride) {
      const clamped = clampPanelPos(panelOverride.x, panelOverride.y, ph)
      return { ...clamped, h: ph }
    }
    const openLeft = fabPos.x > window.innerWidth / 2
    const rawX = openLeft ? fabPos.x - PANEL_W + FAB_SIZE : fabPos.x
    const rawY = fabPos.y - ph - 14 >= 48 ? fabPos.y - ph - 14 : fabPos.y + FAB_SIZE + 14
    const clamped = clampPanelPos(rawX, rawY, ph)
    return { ...clamped, h: ph }
  }, [fabPos, panelOverride])

  const onFabPointerDown = (e: React.PointerEvent<HTMLButtonElement>) => {
    if (e.button !== 0) return
    e.currentTarget.setPointerCapture(e.pointerId)
    fabDragRef.current = {
      startX: e.clientX,
      startY: e.clientY,
      origX: fabPos.x,
      origY: fabPos.y,
      moved: false,
    }
  }

  const onFabPointerMove = (e: React.PointerEvent<HTMLButtonElement>) => {
    const st = fabDragRef.current
    if (!st) return
    const dx = e.clientX - st.startX
    const dy = e.clientY - st.startY
    if (!st.moved && Math.hypot(dx, dy) > 6) {
      st.moved = true
    }
    if (st.moved) {
      setFabPos(clampFabPos({ x: st.origX + dx, y: st.origY + dy }))
    }
  }

  const onFabPointerUp = (e: React.PointerEvent<HTMLButtonElement>) => {
    const st = fabDragRef.current
    fabDragRef.current = null
    if (e.currentTarget.hasPointerCapture(e.pointerId)) {
      e.currentTarget.releasePointerCapture(e.pointerId)
    }
    if (!st) return
    if (st.moved) {
      setFabPos((curr) => {
        let snappedX = curr.x
        const maxX = Math.max(16, window.innerWidth - FAB_SIZE - 16)
        if (snappedX < 36) snappedX = 16
        else if (snappedX > maxX - 20) snappedX = maxX
        const finalPos = clampFabPos({ x: snappedX, y: curr.y })
        localStorage.setItem(FAB_POS_KEY, JSON.stringify(finalPos))
        return finalPos
      })
    } else {
      setPanelOverride(null)
      setOpen((v) => !v)
    }
  }

  const onPanelPointerDown = (e: React.PointerEvent<HTMLDivElement>) => {
    if ((e.target as HTMLElement).closest('button')) return
    e.currentTarget.setPointerCapture(e.pointerId)
    panelDragRef.current = {
      startX: e.clientX,
      startY: e.clientY,
      origX: panelPos.x,
      origY: panelPos.y,
    }
  }

  const onPanelPointerMove = (e: React.PointerEvent<HTMLDivElement>) => {
    const st = panelDragRef.current
    if (!st) return
    const dx = e.clientX - st.startX
    const dy = e.clientY - st.startY
    setPanelOverride(clampPanelPos(st.origX + dx, st.origY + dy, panelPos.h))
  }

  const onPanelPointerUp = (e: React.PointerEvent<HTMLDivElement>) => {
    panelDragRef.current = null
    if (e.currentTarget.hasPointerCapture(e.pointerId)) {
      e.currentTarget.releasePointerCapture(e.pointerId)
    }
  }

  const resetPosition = () => {
    const def = defaultFabPos()
    setFabPos(def)
    setPanelOverride(null)
    localStorage.setItem(FAB_POS_KEY, JSON.stringify(def))
    toast('小创助手已复位至右下角', 'ok')
  }

  const dismissNudge = (e: React.MouseEvent) => {
    e.stopPropagation()
    setNudgeDismissed(true)
    sessionStorage.setItem(NUDGE_DISMISS_KEY, '1')
  }

  const sendQuestion = async (rawQ: string) => {
    const q = rawQ.trim()
    if (!q || sending) return
    setTab('chat')
    setInput('')
    const userMsg: ChatMsg = { id: `u_${Date.now()}`, role: 'user', content: q }
    const nextHistory = [...messages, userMsg]
    setMessages(nextHistory)
    setSending(true)
    try {
      const res = await api.post('/api/support/chat', {
        message: q,
        history: nextHistory.slice(-6).map((m) => ({ role: m.role, content: m.content })),
        current_route: fullRoute,
        use_llm: true,
      })
      const asstMsg: ChatMsg = {
        id: `a_${Date.now()}`,
        role: 'assistant',
        content: res.reply || '抱歉，我暂时没理解你的问题。',
        status: res.status,
        source: res.source,
        actions: res.actions || [],
        follow_ups: res.follow_ups || [],
        can_log_wishlist: Boolean(res.can_log_wishlist),
        query_for_wishlist: q,
      }
      setMessages((prev) => [...prev, asstMsg])
    } catch (ex: any) {
      setMessages((prev) => [
        ...prev,
        {
          id: `err_${Date.now()}`,
          role: 'assistant',
          content: ex?.message || '请求客服顾问失败，请稍后重试。',
          status: 'unsupported',
        },
      ])
    } finally {
      setSending(false)
    }
  }

  const logWishlist = async (msgId: string, query: string) => {
    try {
      await api.post('/api/support/feedback', {
        query,
        kind: 'wishlist',
        route: fullRoute,
      })
      setMessages((prev) => prev.map((m) => (m.id === msgId ? { ...m, wishlist_logged: true } : m)))
      toast('已登记到工作台待开发清单，感谢反馈！', 'ok')
    } catch (ex: any) {
      toast(ex?.message || '登记失败', 'err')
    }
  }

  const jumpToRoute = (route: string, label: string) => {
    navigate(route)
    toast(`已跳转到「${label.replace(/^前往「|」$/g, '')}」`, 'ok')
  }

  const catalogGroups = useMemo(() => {
    const items: any[] = catalogRes?.items || []
    const q = mapQuery.trim().toLowerCase()
    const filtered = q
      ? items.filter((it) =>
          `${it.group} ${it.name} ${it.summary} ${it.route}`.toLowerCase().includes(q)
        )
      : items
    const grouped: Record<string, any[]> = {}
    for (const it of filtered) {
      if (!grouped[it.group]) grouped[it.group] = []
      grouped[it.group].push(it)
    }
    return Object.entries(grouped)
  }, [catalogRes, mapQuery])

  const nudgeOnLeft = typeof window !== 'undefined' ? fabPos.x > window.innerWidth / 2 : true

  return (
    <>
      {/* Proactive Greeting Bubble next to FAB */}
      {!open && !nudgeDismissed && cfg?.nudge && (
        <div
          data-testid="support-nudge"
          onClick={() => setOpen(true)}
          style={{
            left: nudgeOnLeft ? Math.max(12, fabPos.x - 236) : Math.min(window.innerWidth - 236, fabPos.x + FAB_SIZE + 12),
            top: Math.max(48, fabPos.y + 4),
          }}
          className="fixed z-40 w-[224px] cursor-pointer rounded-2xl bg-card/95 backdrop-blur-md border border-brand/25 shadow-lg px-3 py-2.5 text-[12px] text-ink support-float hover:border-brand/50 transition-all"
        >
          <div className="flex items-start gap-2">
            <Sparkles className="w-4 h-4 text-brand shrink-0 mt-0.5" />
            <div className="flex-1 leading-snug pr-3">{cfg.nudge}</div>
            <button
              type="button"
              onClick={dismissNudge}
              aria-label="关闭提示"
              className="text-sub hover:text-ink p-0.5 rounded"
            >
              <X className="w-3.5 h-3.5" />
            </button>
          </div>
        </div>
      )}

      {/* Draggable Floating Action Button */}
      <button
        type="button"
        data-testid="support-fab"
        aria-label="小创工作台导航顾问（按住拖动，点击打开）"
        title="按住拖动位置 · 点击咨询小创助手"
        onPointerDown={onFabPointerDown}
        onPointerMove={onFabPointerMove}
        onPointerUp={onFabPointerUp}
        style={{ left: fabPos.x, top: fabPos.y, width: FAB_SIZE, height: FAB_SIZE }}
        className={cn(
          'fixed z-50 rounded-full grid place-items-center text-white select-none touch-none cursor-grab active:cursor-grabbing',
          'bg-gradient-to-br from-brand via-[#7C3AED] to-indigo-600 shadow-[0_10px_28px_rgba(109,94,245,0.45)]',
          'hover:scale-105 hover:shadow-[0_14px_34px_rgba(109,94,245,0.55)] transition-transform duration-200 ring-2 ring-white/25'
        )}
      >
        {open ? <X className="w-6 h-6" /> : <Headphones className="w-6 h-6" />}
        <span className="absolute -top-0.5 -right-0.5 w-3.5 h-3.5 rounded-full bg-emerald-400 border-2 border-card" />
      </button>

      {/* Draggable Concierge Chat Popover */}
      {open && (
        <div
          data-testid="support-panel"
          style={{ left: panelPos.x, top: panelPos.y, width: PANEL_W, height: panelPos.h }}
          className="fixed z-50 flex flex-col rounded-2xl bg-card/95 backdrop-blur-xl border border-line shadow-[0_20px_54px_rgba(15,23,42,0.24)] overflow-hidden auth-fade-up"
        >
          {/* Draggable Header */}
          <div
            data-testid="support-drag-handle"
            onPointerDown={onPanelPointerDown}
            onPointerMove={onPanelPointerMove}
            onPointerUp={onPanelPointerUp}
            className="shrink-0 px-4 py-3 bg-gradient-to-r from-brand to-[#7C3AED] text-white flex items-center justify-between cursor-move select-none touch-none"
          >
            <div className="flex items-center gap-2.5 min-w-0">
              <div className="w-8 h-8 rounded-xl bg-white/15 backdrop-blur grid place-items-center shrink-0">
                <Compass className="w-4 h-4" />
              </div>
              <div className="min-w-0">
                <div className="font-semibold text-[13px] truncate flex items-center gap-1.5">
                  <span>{cfg?.assistant?.name || '小创 · 工作台导航顾问'}</span>
                  <GripHorizontal className="w-3.5 h-3.5 opacity-60 shrink-0" />
                </div>
                <div className="text-[11px] text-white/80 truncate">
                  {cfg?.assistant?.tagline || '全工作台 22 个模块秒级定位 · 无幻觉拒答'}
                </div>
              </div>
            </div>
            <div className="flex items-center gap-1 shrink-0">
              <button
                type="button"
                data-testid="support-reset-pos"
                onClick={resetPosition}
                title="复位到右下角"
                className="w-7 h-7 rounded-lg hover:bg-white/20 grid place-items-center transition-colors"
              >
                <RotateCcw className="w-3.5 h-3.5" />
              </button>
              <button
                type="button"
                onClick={() => setMessages([])}
                title="清空对话"
                className="w-7 h-7 rounded-lg hover:bg-white/20 grid place-items-center transition-colors"
              >
                <Trash2 className="w-3.5 h-3.5" />
              </button>
              <button
                type="button"
                onClick={() => setOpen(false)}
                title="收起"
                className="w-7 h-7 rounded-lg hover:bg-white/20 grid place-items-center transition-colors"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
          </div>

          {/* Mode Tabs */}
          <div className="shrink-0 grid grid-cols-2 border-b border-line bg-soft/50 p-1 gap-1 text-[12px]">
            <button
              type="button"
              data-testid="support-tab-chat"
              onClick={() => setTab('chat')}
              className={cn(
                'py-1.5 rounded-xl font-medium flex items-center justify-center gap-1.5 transition-all',
                tab === 'chat' ? 'bg-card text-brand shadow-sm' : 'text-sub hover:text-ink'
              )}
            >
              <HelpCircle className="w-3.5 h-3.5" />智能咨询
            </button>
            <button
              type="button"
              data-testid="support-tab-map"
              onClick={() => setTab('map')}
              className={cn(
                'py-1.5 rounded-xl font-medium flex items-center justify-center gap-1.5 transition-all',
                tab === 'map' ? 'bg-card text-brand shadow-sm' : 'text-sub hover:text-ink'
              )}
            >
              <MapIcon className="w-3.5 h-3.5" />功能地图 ({cfg?.catalog_count || 22})
            </button>
          </div>

          {tab === 'chat' ? (
            <>
              <div ref={scrollRef} className="flex-1 overflow-y-auto p-3.5 space-y-3.5">
                {/* Proactive Greeting + Starter Prompt Cards */}
                <div className="rounded-2xl bg-soft/80 border border-line/80 p-3 space-y-2.5">
                  <div className="text-[12.5px] leading-relaxed text-ink">
                    {cfg?.greeting || '你好！我是「小创 · 工作台导航顾问」，告诉我你想完成什么任务，我帮你快速定位功能；暂未开发的功能也会如实告知。'}
                  </div>
                  <div className="text-[11px] font-medium text-sub">你可以点击下面高频问题直接咨询：</div>
                  <div className="grid grid-cols-2 gap-1.5">
                    {(cfg?.prompt_cards || []).slice(0, 6).map((card: any) => (
                      <button
                        key={card.id}
                        type="button"
                        data-testid={`support-card-${card.id}`}
                        onClick={() => sendQuestion(card.question)}
                        className="text-left rounded-xl bg-card hover:bg-brand-50/70 dark:hover:bg-soft border border-line hover:border-brand/40 p-2 transition-all group"
                      >
                        <div className="flex items-center justify-between gap-1">
                          <span className="text-[11.5px] font-semibold text-ink group-hover:text-brand truncate">{card.title}</span>
                          <span className="text-[9.5px] px-1.5 py-0.5 rounded bg-soft text-sub shrink-0">{card.tag}</span>
                        </div>
                        <div className="text-[10.5px] text-sub line-clamp-1 mt-0.5">{card.question}</div>
                      </button>
                    ))}
                  </div>
                </div>

                {/* Conversation Thread */}
                {messages.map((m) => (
                  <div key={m.id} className={cn('flex flex-col', m.role === 'user' ? 'items-end' : 'items-start')}>
                    <div
                      className={cn(
                        'max-w-[90%] rounded-2xl px-3.5 py-2.5 text-[12.5px]',
                        m.role === 'user'
                          ? 'bg-brand text-white rounded-br-sm'
                          : 'bg-soft/85 border border-line text-ink rounded-bl-sm space-y-2'
                      )}
                    >
                      {m.role === 'assistant' && m.status && (
                        <div className="flex items-center gap-1.5 text-[10.5px] font-medium">
                          {m.status === 'unsupported' ? (
                            <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-amber-500/15 text-amber-600 dark:text-amber-300">
                              <AlertCircle className="w-3 h-3" />暂未支持 · 待开发
                            </span>
                          ) : m.status === 'matched' ? (
                            <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-emerald-500/15 text-emerald-600 dark:text-emerald-300">
                              <CheckCircle2 className="w-3 h-3" />已定位工作台功能
                            </span>
                          ) : (
                            <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-brand/15 text-brand">
                              <Sparkles className="w-3 h-3" />工作台导览
                            </span>
                          )}
                        </div>
                      )}

                      <div>{m.role === 'assistant' ? renderFormattedText(m.content) : m.content}</div>

                      {/* Deep-link Action Buttons */}
                      {m.actions && m.actions.length > 0 && (
                        <div className="flex flex-wrap gap-1.5 pt-1">
                          {m.actions.map((act) => (
                            <button
                              key={`${m.id}_${act.id}`}
                              type="button"
                              onClick={() => jumpToRoute(act.route, act.label)}
                              className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-brand text-white text-[11.5px] font-medium hover:brightness-110 transition-all shadow-sm"
                            >
                              <span>{act.label}</span>
                              <ArrowRight className="w-3 h-3" />
                            </button>
                          ))}
                        </div>
                      )}

                      {/* Wishlist Log Button for Unsupported Queries */}
                      {m.can_log_wishlist && m.query_for_wishlist && (
                        <div className="pt-1">
                          {m.wishlist_logged ? (
                            <span className="inline-flex items-center gap-1 text-[11px] text-emerald-600 dark:text-emerald-300 font-medium">
                              <CheckCircle2 className="w-3.5 h-3.5" />已登记到待开发清单
                            </span>
                          ) : (
                            <button
                              type="button"
                              onClick={() => logWishlist(m.id, m.query_for_wishlist!)}
                              className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg border border-amber-500/40 bg-amber-500/10 text-amber-700 dark:text-amber-300 text-[11.5px] font-medium hover:bg-amber-500/20 transition-colors"
                            >
                              <BookmarkPlus className="w-3.5 h-3.5" />登记到待开发清单
                            </button>
                          )}
                        </div>
                      )}
                    </div>

                    {/* Follow-up Chips */}
                    {m.role === 'assistant' && m.follow_ups && m.follow_ups.length > 0 && (
                      <div className="flex flex-wrap gap-1.5 mt-1.5 max-w-[92%]">
                        {m.follow_ups.map((fq) => (
                          <button
                            key={fq}
                            type="button"
                            onClick={() => sendQuestion(fq)}
                            className="text-[11px] px-2.5 py-1 rounded-full border border-line bg-card hover:border-brand/50 hover:text-brand text-sub transition-colors"
                          >
                            {fq}
                          </button>
                        ))}
                      </div>
                    )}
                  </div>
                ))}

                {sending && (
                  <div className="flex items-center gap-2 text-[12px] text-sub px-2">
                    <Spinner className="w-3.5 h-3.5" />小创正在检索工作台功能目录…
                  </div>
                )}
              </div>

              {/* Input Composer */}
              <form
                onSubmit={(e) => {
                  e.preventDefault()
                  sendQuestion(input)
                }}
                className="shrink-0 p-3 border-t border-line bg-card/90 flex items-end gap-2"
              >
                <textarea
                  data-testid="support-input"
                  rows={1}
                  value={input}
                  onChange={(e) => setInput(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter' && !e.shiftKey) {
                      e.preventDefault()
                      sendQuestion(input)
                    }
                  }}
                  placeholder="问小创：怎么做视频切片 / 支持发抖音吗…"
                  className="flex-1 min-h-[38px] max-h-24 rounded-xl border border-line bg-soft/40 px-3 py-2 text-[12.5px] outline-none focus:border-brand focus:bg-card resize-none"
                />
                <button
                  type="submit"
                  data-testid="support-send"
                  disabled={sending || !input.trim()}
                  className="btn-primary h-[38px] px-3.5 shrink-0"
                >
                  <Send className="w-4 h-4" />
                </button>
              </form>
            </>
          ) : (
            /* Feature Map Tab */
            <div className="flex-1 flex flex-col min-h-0">
              <div className="p-3 border-b border-line">
                <div className="relative">
                  <Search className="w-3.5 h-3.5 absolute left-3 top-1/2 -translate-y-1/2 text-sub" />
                  <input
                    data-testid="support-map-search"
                    value={mapQuery}
                    onChange={(e) => setMapQuery(e.target.value)}
                    placeholder="搜索工作台模块名称或关键词…"
                    className="input !h-8 !pl-8 !text-[12px]"
                  />
                </div>
              </div>
              <div className="flex-1 overflow-y-auto p-3 space-y-3">
                {catalogGroups.length === 0 && (
                  <div className="text-center text-[12px] text-sub py-8">未找到匹配模块，请尝试其他关键词</div>
                )}
                {catalogGroups.map(([group, items]) => (
                  <div key={group} className="space-y-1.5">
                    <div className="text-[11px] font-semibold text-sub px-1">{group}</div>
                    {items.map((it) => (
                      <button
                        key={it.id}
                        type="button"
                        onClick={() => jumpToRoute(it.route, it.name)}
                        className="w-full text-left rounded-xl border border-line/80 bg-soft/35 hover:bg-brand-50/60 dark:hover:bg-soft hover:border-brand/40 px-3 py-2 transition-all group"
                      >
                        <div className="flex items-center justify-between text-[12.5px] font-semibold text-ink group-hover:text-brand">
                          <span>{it.name}</span>
                          <ArrowRight className="w-3.5 h-3.5 opacity-60 group-hover:translate-x-0.5 transition-transform" />
                        </div>
                        <div className="text-[11px] text-sub line-clamp-2 mt-0.5 leading-snug">{it.summary}</div>
                      </button>
                    ))}
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      )}
    </>
  )
}
