import { create } from 'zustand'
import { api } from '../services/api'

type Toast = { id: number; tone: 'ok' | 'err' | 'info'; text: string }
type Run = { runId: string; label: string; status: string; onDone?: (r: any) => void }

interface UI {
  theme: 'light' | 'dark'
  collapsed: boolean
  toasts: Toast[]
  runs: Run[]
  setTheme: (t: 'light' | 'dark') => void
  toggleCollapsed: () => void
  toast: (text: string, tone?: Toast['tone']) => void
  dismiss: (id: number) => void
  track: (label: string, runId: string, onDone?: (r: any) => void) => void
  _poll: () => void
}

let seq = 1
let polling = false

export const useUI = create<UI>((set, get) => ({
  theme: (localStorage.getItem('acs-theme') as any) || 'light',
  collapsed: localStorage.getItem('acs-collapsed') === '1',
  toasts: [],
  runs: [],
  setTheme: (t) => { localStorage.setItem('acs-theme', t); document.documentElement.classList.toggle('dark', t === 'dark'); set({ theme: t }) },
  toggleCollapsed: () => set((s) => { localStorage.setItem('acs-collapsed', s.collapsed ? '0' : '1'); return { collapsed: !s.collapsed } }),
  toast: (text, tone = 'info') => {
    const id = seq++
    set((s) => ({ toasts: [...s.toasts, { id, tone, text }] }))
    setTimeout(() => get().dismiss(id), tone === 'err' ? 8000 : 4000)
  },
  dismiss: (id) => set((s) => ({ toasts: s.toasts.filter((t) => t.id !== id) })),
  track: (label, runId, onDone) => {
    set((s) => ({ runs: [...s.runs, { runId, label, status: 'running', onDone }] }))
    get()._poll()
  },
  _poll: () => {
    if (polling) return
    polling = true
    const tick = async () => {
      const active = get().runs.filter((r) => r.status === 'running')
      if (!active.length) { polling = false; return }
      for (const r of active) {
        try {
          const d = await api.get(`/api/workflows/runs/${r.runId}`)
          if (d.status !== 'running') {
            set((s) => ({ runs: s.runs.map((x) => (x.runId === r.runId ? { ...x, status: d.status } : x)) }))
            const ok = d.status === 'success' || d.status === 'partial'
            get().toast(`${r.label}${ok ? '完成' : '失败'}${d.error ? '：' + d.error : ''}`, ok ? 'ok' : 'err')
            r.onDone?.(d)
          }
        } catch { /* keep polling */ }
      }
      setTimeout(tick, 1800)
    }
    tick()
  },
}))

if (typeof document !== 'undefined') document.documentElement.classList.toggle('dark', useUI.getState().theme === 'dark')
