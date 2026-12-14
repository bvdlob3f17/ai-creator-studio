import { useState } from 'react'
import { Check, Copy } from 'lucide-react'
import { cn } from './ui'

function renderInline(text: string) {
  const tokens = text.split(/(\*\*[^*]+\*\*|`[^`]+`|\[[^\]]+\]\(https?:\/\/[^)]+\)|\*[^*]+\*)/g)
  return tokens.map((tok, i) => {
    if (tok.startsWith('**') && tok.endsWith('**') && tok.length > 4) {
      return <strong key={i} className="font-semibold text-ink">{tok.slice(2, -2)}</strong>
    }
    if (tok.startsWith('`') && tok.endsWith('`') && tok.length > 2) {
      return (
        <code key={i} className="px-1.5 py-0.5 mx-0.5 rounded bg-soft text-brand text-[12px] font-mono">
          {tok.slice(1, -1)}
        </code>
      )
    }
    const linkMatch = tok.match(/^\[([^\]]+)\]\((https?:\/\/[^)]+)\)$/)
    if (linkMatch) {
      return (
        <a
          key={i}
          href={linkMatch[2]}
          target="_blank"
          rel="noopener noreferrer"
          className="text-brand underline underline-offset-2 hover:opacity-80"
        >
          {linkMatch[1]}
        </a>
      )
    }
    if (tok.startsWith('*') && tok.endsWith('*') && tok.length > 2) {
      return <em key={i} className="italic">{tok.slice(1, -1)}</em>
    }
    return <span key={i}>{tok}</span>
  })
}

function CodeBlock({ lang, code }: { lang: string; code: string }) {
  const [copied, setCopied] = useState(false)
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(code)
      setCopied(true)
      setTimeout(() => setCopied(false), 1600)
    } catch { /* ignore */ }
  }
  return (
    <div className="my-2.5 rounded-xl border border-line bg-[#0F1224] text-slate-100 overflow-hidden text-[12px]">
      <div className="flex items-center justify-between px-3 py-1.5 bg-white/5 border-b border-white/10 text-[11px] text-slate-300">
        <span className="font-mono uppercase tracking-wider">{lang || 'code'}</span>
        <button
          type="button"
          onClick={copy}
          className="inline-flex items-center gap-1 hover:text-white transition-colors"
        >
          {copied ? <><Check className="w-3 h-3 text-emerald-400" />已复制</> : <><Copy className="w-3 h-3" />复制代码</>}
        </button>
      </div>
      <pre className="p-3 overflow-x-auto font-mono leading-relaxed">
        <code>{code}</code>
      </pre>
    </div>
  )
}

export default function MarkdownRenderer({ content, className }: { content: string; className?: string }) {
  const src = (content || '').replace(/\r\n/g, '\n')
  if (!src.trim()) return null

  const segments = src.split(/(```[A-Za-z0-9_+\-]*\n[\s\S]*?```)/g)

  return (
    <div className={cn('space-y-1.5 text-[13.5px] leading-relaxed text-ink', className)}>
      {segments.map((seg, sIdx) => {
        if (seg.startsWith('```') && seg.endsWith('```')) {
          const nl = seg.indexOf('\n')
          const lang = nl > 3 ? seg.slice(3, nl).trim() : 'text'
          const code = nl > -1 ? seg.slice(nl + 1, -3).trimEnd() : seg.slice(3, -3)
          return <CodeBlock key={sIdx} lang={lang} code={code} />
        }

        const lines = seg.split('\n')
        const blocks: React.ReactNode[] = []
        let i = 0
        while (i < lines.length) {
          const line = lines[i]
          const trimmed = line.trim()

          if (!trimmed) {
            i++
            continue
          }
          if (/^---+$/.test(trimmed)) {
            blocks.push(<hr key={`${sIdx}_${i}`} className="my-2.5 border-line" />)
            i++
            continue
          }
          if (trimmed.startsWith('### ')) {
            blocks.push(<h4 key={`${sIdx}_${i}`} className="text-[14px] font-bold text-ink pt-1.5">{renderInline(trimmed.slice(4))}</h4>)
            i++
            continue
          }
          if (trimmed.startsWith('## ')) {
            blocks.push(<h3 key={`${sIdx}_${i}`} className="text-[15px] font-bold text-ink pt-2">{renderInline(trimmed.slice(3))}</h3>)
            i++
            continue
          }
          if (trimmed.startsWith('# ')) {
            blocks.push(<h2 key={`${sIdx}_${i}`} className="text-[16px] font-bold text-ink pt-2">{renderInline(trimmed.slice(2))}</h2>)
            i++
            continue
          }
          if (trimmed.startsWith('> ')) {
            blocks.push(
              <blockquote key={`${sIdx}_${i}`} className="border-l-3 border-brand/50 pl-3 py-1 my-1 bg-soft/45 rounded-r-lg text-sub text-[12.5px]">
                {renderInline(trimmed.slice(2))}
              </blockquote>
            )
            i++
            continue
          }
          if (/^[-*]\s+/.test(trimmed)) {
            const items: string[] = []
            while (i < lines.length && /^[-*]\s+/.test(lines[i].trim())) {
              items.push(lines[i].trim().replace(/^[-*]\s+/, ''))
              i++
            }
            blocks.push(
              <ul key={`${sIdx}_ul_${i}`} className="list-disc pl-5 space-y-1">
                {items.map((it, idx) => <li key={idx}>{renderInline(it)}</li>)}
              </ul>
            )
            continue
          }
          if (/^\d+\.\s+/.test(trimmed)) {
            const items: string[] = []
            while (i < lines.length && /^\d+\.\s+/.test(lines[i].trim())) {
              items.push(lines[i].trim().replace(/^\d+\.\s+/, ''))
              i++
            }
            blocks.push(
              <ol key={`${sIdx}_ol_${i}`} className="list-decimal pl-5 space-y-1">
                {items.map((it, idx) => <li key={idx}>{renderInline(it)}</li>)}
              </ol>
            )
            continue
          }

          blocks.push(<p key={`${sIdx}_${i}`} className="leading-relaxed">{renderInline(trimmed)}</p>)
          i++
        }
        return <div key={sIdx} className="space-y-1.5">{blocks}</div>
      })}
    </div>
  )
}
