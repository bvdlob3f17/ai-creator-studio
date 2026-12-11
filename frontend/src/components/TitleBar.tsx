import { useEffect, useState } from 'react'
import { Minus, Square, Copy, X, Globe } from 'lucide-react'

declare global {
  interface Window {
    desktopAPI?: {
      isDesktop: boolean
      platform: string
      minimize: () => void
      maximize: () => void
      close: () => void
      isMaximized: () => Promise<boolean>
      onMaximizeChange: (cb: (v: boolean) => void) => () => void
      selectDirectory: () => Promise<string | null>
      openPath: (p: string) => Promise<string>
      showItemInFolder: (p: string) => Promise<void>
      openExternal: (u: string) => Promise<void>
      notify: (title: string, body: string) => void
    }
  }
}

export default function TitleBar() {
  const api = window.desktopAPI
  const [maxed, setMaxed] = useState(false)

  useEffect(() => {
    if (!api?.isDesktop) return
    api.isMaximized().then(setMaxed)
    return api.onMaximizeChange(setMaxed)
  }, [])

  if (!api?.isDesktop) return null

  return (
    <div className="h-9 shrink-0 flex items-center justify-between px-3 border-b border-line bg-card select-none"
      style={{ WebkitAppRegion: 'drag' } as any}>
      <div className="flex items-center gap-2 text-[12px]">
        <div className="w-5 h-5 rounded-md bg-gradient-to-br from-brand to-[#9B5CF6] grid place-items-center text-white font-black text-[10px]">AI</div>
        <span className="font-semibold">AI Creator Studio</span>
        <span className="px-2 py-0.5 rounded-full bg-brand-50 text-brand text-[10px] font-medium dark:bg-brand/20">桌面端 · CLI Agent</span>
      </div>
      <div className="flex items-center gap-1" style={{ WebkitAppRegion: 'no-drag' } as any}>
        <button onClick={() => api.openExternal('http://127.0.0.1:8000')} title="在浏览器打开网页版"
          className="h-7 px-2 rounded-lg text-[11px] text-sub hover:bg-soft hover:text-ink flex items-center gap-1">
          <Globe className="w-3.5 h-3.5" />网页版
        </button>
        <button onClick={() => api.minimize()} className="w-8 h-7 grid place-items-center rounded-lg hover:bg-soft text-sub"><Minus className="w-3.5 h-3.5" /></button>
        <button onClick={() => api.maximize()} className="w-8 h-7 grid place-items-center rounded-lg hover:bg-soft text-sub">{maxed ? <Copy className="w-3 h-3" /> : <Square className="w-3 h-3" />}</button>
        <button onClick={() => api.close()} className="w-8 h-7 grid place-items-center rounded-lg hover:bg-risk hover:text-white text-sub"><X className="w-3.5 h-3.5" /></button>
      </div>
    </div>
  )
}
