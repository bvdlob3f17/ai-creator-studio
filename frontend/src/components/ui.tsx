import { ReactNode, useEffect } from 'react'
import clsx from 'clsx'
import { Loader2, X, Inbox, AlertTriangle, CheckCircle2, Info } from 'lucide-react'
import { useUI } from '../stores/ui'

export const cn = clsx

const TONES: Record<string, string> = {
  gray: 'bg-soft text-sub',
  brand: 'bg-brand-50 text-brand dark:bg-brand/20',
  ok: 'bg-ok/10 text-ok',
  warn: 'bg-warn/15 text-amber-600 dark:text-amber-400',
  risk: 'bg-risk/10 text-risk',
  coral: 'bg-coral-50 text-coral dark:bg-coral/15',
  blue: 'bg-sky-100 text-sky-700 dark:bg-sky-500/20 dark:text-sky-300',
}

export function Badge({ tone = 'gray', children, className }: { tone?: string; children: ReactNode; className?: string }) {
  return <span className={cn('chip', TONES[tone] || TONES.gray, className)}>{children}</span>
}

export function Card({ children, className, onClick }: { children: ReactNode; className?: string; onClick?: () => void }) {
  return <div onClick={onClick} className={cn('card', className)}>{children}</div>
}

export function CardHead({ icon, title, extra }: { icon?: ReactNode; title: ReactNode; extra?: ReactNode }) {
  return (
    <div className="flex items-center justify-between mb-3">
      <div className="flex items-center gap-2 font-semibold text-[15px]">{icon && <span className="text-brand">{icon}</span>}{title}</div>
      {extra}
    </div>
  )
}

export function Spinner({ className }: { className?: string }) {
  return <Loader2 className={cn('animate-spin', className || 'w-4 h-4')} />
}

export function Loading({ text = '加载中…' }: { text?: string }) {
  return <div className="flex items-center justify-center gap-2 py-12 text-sub"><Spinner />{text}</div>
}

export function Empty({ icon, title, desc, action }: { icon?: ReactNode; title: string; desc?: ReactNode; action?: ReactNode }) {
  return (
    <div className="flex flex-col items-center justify-center text-center py-12 px-6">
      <div className="w-12 h-12 rounded-2xl bg-soft text-sub grid place-items-center mb-3">{icon || <Inbox className="w-6 h-6" />}</div>
      <div className="font-medium">{title}</div>
      {desc && <div className="text-sub text-[13px] mt-1 max-w-md leading-relaxed">{desc}</div>}
      {action && <div className="mt-4">{action}</div>}
    </div>
  )
}

export function ErrorBox({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  const msg = error instanceof Error ? error.message : String(error)
  return (
    <div className="rounded-xl bg-risk/10 text-risk p-3 text-[13px] flex items-start gap-2">
      <AlertTriangle className="w-4 h-4 mt-0.5 shrink-0" />
      <div className="flex-1">{msg}</div>
      {onRetry && <button className="underline" onClick={onRetry}>重试</button>}
    </div>
  )
}

export function Modal({ open, onClose, title, children, footer, width = 520 }: { open: boolean; onClose: () => void; title: ReactNode; children: ReactNode; footer?: ReactNode; width?: number }) {
  useEffect(() => {
    if (!open) return
    const h = (e: KeyboardEvent) => e.key === 'Escape' && onClose()
    window.addEventListener('keydown', h)
    return () => window.removeEventListener('keydown', h)
  }, [open, onClose])
  if (!open) return null
  return (
    <div className="fixed inset-0 z-50 grid place-items-center p-4">
      <div className="absolute inset-0 bg-black/40 backdrop-blur-[2px]" onClick={onClose} />
      <div className="relative card w-full max-h-[90vh] flex flex-col" style={{ maxWidth: width }}>
        <div className="flex items-center justify-between px-5 py-4 border-b border-line">
          <div className="font-semibold">{title}</div>
          <button className="btn-ghost !px-2" onClick={onClose}><X className="w-4 h-4" /></button>
        </div>
        <div className="p-5 overflow-auto">{children}</div>
        {footer && <div className="px-5 py-3 border-t border-line flex justify-end gap-2">{footer}</div>}
      </div>
    </div>
  )
}

export function ConfirmModal({ open, onClose, onConfirm, title, children, confirmText = '确认', danger, loading }: { open: boolean; onClose: () => void; onConfirm: () => void; title: string; children: ReactNode; confirmText?: string; danger?: boolean; loading?: boolean }) {
  return (
    <Modal open={open} onClose={onClose} title={title} width={440}
      footer={<><button className="btn-outline" onClick={onClose}>取消</button><button className={danger ? 'btn-danger' : 'btn-primary'} disabled={loading} onClick={onConfirm}>{loading && <Spinner />}{confirmText}</button></>}>
      <div className="text-[13px] leading-relaxed">{children}</div>
    </Modal>
  )
}

export function Drawer({ open, onClose, title, children, width = 640 }: { open: boolean; onClose: () => void; title: ReactNode; children: ReactNode; width?: number }) {
  useEffect(() => {
    if (!open) return
    const h = (e: KeyboardEvent) => e.key === 'Escape' && onClose()
    window.addEventListener('keydown', h)
    return () => window.removeEventListener('keydown', h)
  }, [open, onClose])
  if (!open) return null
  return (
    <div className="fixed inset-0 z-40">
      <div className="absolute inset-0 bg-black/30" onClick={onClose} />
      <div className="absolute right-0 top-0 bottom-0 bg-card shadow-2xl flex flex-col border-l border-line" style={{ width: Math.min(width, window.innerWidth) }}>
        <div className="flex items-center justify-between px-6 py-4 border-b border-line">
          <div className="font-semibold text-[15px] pr-4 line-clamp-2">{title}</div>
          <button className="btn-ghost !px-2" onClick={onClose}><X className="w-4 h-4" /></button>
        </div>
        <div className="flex-1 overflow-auto p-6">{children}</div>
      </div>
    </div>
  )
}

export function ToastStack() {
  const { toasts, dismiss } = useUI()
  return (
    <div className="fixed top-4 right-4 z-[60] flex flex-col gap-2 w-[360px]">
      {toasts.map((t) => (
        <div key={t.id} onClick={() => dismiss(t.id)} className={cn('card px-4 py-3 text-[13px] flex items-start gap-2 cursor-pointer', t.tone === 'err' && 'border-risk/40')}>
          {t.tone === 'ok' ? <CheckCircle2 className="w-4 h-4 text-ok mt-0.5" /> : t.tone === 'err' ? <AlertTriangle className="w-4 h-4 text-risk mt-0.5" /> : <Info className="w-4 h-4 text-brand mt-0.5" />}
          <div className="flex-1 break-words">{t.text}</div>
        </div>
      ))}
    </div>
  )
}

export function Stepper({ steps, current, onClick }: { steps: string[]; current: number; onClick?: (i: number) => void }) {
  return (
    <div className="flex items-center gap-2 overflow-x-auto">
      {steps.map((s, i) => (
        <div key={s} className="flex items-center gap-2">
          <button onClick={() => onClick?.(i)} className={cn('flex items-center gap-2 px-3 h-8 rounded-full text-[12px] font-medium whitespace-nowrap', i === current ? 'bg-brand text-white' : i < current ? 'bg-brand-50 text-brand dark:bg-brand/20' : 'bg-soft text-sub')}>
            <span className={cn('w-4 h-4 rounded-full grid place-items-center text-[10px]', i === current ? 'bg-white/25' : 'bg-white/60 dark:bg-white/10')}>{i + 1}</span>{s}
          </button>
          {i < steps.length - 1 && <div className="w-6 h-px bg-line" />}
        </div>
      ))}
    </div>
  )
}

export function Tabs({ tabs, value, onChange }: { tabs: { key: string; label: string; count?: number }[]; value: string; onChange: (k: string) => void }) {
  return (
    <div className="inline-flex p-1 rounded-xl bg-soft gap-0.5">
      {tabs.map((t) => (
        <button key={t.key} onClick={() => onChange(t.key)} className={cn('px-3 h-8 rounded-lg text-[13px] font-medium transition', value === t.key ? 'bg-card text-brand shadow-sm' : 'text-sub hover:text-ink')}>
          {t.label}{t.count !== undefined && <span className="ml-1 text-[11px] opacity-70">{t.count}</span>}
        </button>
      ))}
    </div>
  )
}

export function ModeBadge({ mode, kind }: { mode?: string; kind: 'enrich' | 'article' | 'score' | 'bg' }) {
  if (!mode) return null
  const ai = ['llm', 'ai_generated'].includes(mode)
  const label: Record<string, string> = { llm: 'AI 生成', rule: '规则模式', template: '模板模式', manual: '手动', ai_generated: 'AI 背景', procedural: '程序化背景', uploaded: '上传背景' }
  return <Badge tone={ai ? 'brand' : mode === 'manual' || mode === 'uploaded' ? 'gray' : 'warn'}>{label[mode] || mode}</Badge>
}

export function Toggle({ checked, onChange }: { checked: boolean; onChange: (v: boolean) => void }) {
  return (
    <button onClick={() => onChange(!checked)} className={cn('w-9 h-5 rounded-full relative transition', checked ? 'bg-brand' : 'bg-line')}>
      <span className={cn('absolute top-0.5 w-4 h-4 rounded-full bg-white transition-all shadow', checked ? 'left-[18px]' : 'left-0.5')} />
    </button>
  )
}

export function ScoreRing({ value, size = 56, color = '#6D5EF5', label }: { value: number; size?: number; color?: string; label?: string }) {
  const r = (size - 8) / 2, c = 2 * Math.PI * r, v = Math.max(0, Math.min(100, value))
  return (
    <div className="relative" style={{ width: size, height: size }}>
      <svg width={size} height={size} className="-rotate-90">
        <circle cx={size / 2} cy={size / 2} r={r} stroke="rgba(150,150,180,.25)" strokeWidth={5} fill="none" />
        <circle cx={size / 2} cy={size / 2} r={r} stroke={color} strokeWidth={5} fill="none" strokeLinecap="round" strokeDasharray={c} strokeDashoffset={c * (1 - v / 100)} />
      </svg>
      <div className="absolute inset-0 grid place-items-center text-center leading-none">
        <div><div className="font-bold" style={{ fontSize: size * 0.3 }}>{Math.round(v)}</div>{label && <div className="text-[9px] opacity-70 mt-0.5">{label}</div>}</div>
      </div>
    </div>
  )
}

export function Bar({ value, tone = '#6D5EF5' }: { value: number; tone?: string }) {
  return <div className="h-1.5 rounded-full bg-soft overflow-hidden"><div className="h-full rounded-full" style={{ width: `${Math.max(2, Math.min(100, value))}%`, background: tone }} /></div>
}

export function PageHeader({ title, desc, actions }: { title: ReactNode; desc?: ReactNode; actions?: ReactNode }) {
  return (
    <div className="flex items-end justify-between mb-5 gap-4 flex-wrap">
      <div>
        <h1 className="text-[22px] font-bold tracking-tight">{title}</h1>
        {desc && <p className="text-sub text-[13px] mt-1">{desc}</p>}
      </div>
      <div className="flex items-center gap-2 flex-wrap">{actions}</div>
    </div>
  )
}
