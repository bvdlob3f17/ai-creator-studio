import { cn } from './ui'

export default function BrandLogo({ size = 36, interactive = true, className = '' }: { size?: number; interactive?: boolean; className?: string }) {
  return (
    <div
      style={{ width: size, height: size }}
      className={cn(
        'relative shrink-0 select-none rounded-[22%] transition-all duration-300',
        interactive && 'group cursor-pointer hover:scale-105 hover:-rotate-2 hover:shadow-[0_8px_22px_rgba(109,94,245,0.42)] active:scale-95',
        className
      )}
    >
      <svg viewBox="0 0 1024 1024" fill="none" className="w-full h-full drop-shadow-sm">
        <defs>
          <linearGradient id="acsBg" x1="90" y1="60" x2="930" y2="960" gradientUnits="userSpaceOnUse">
            <stop offset="0%" stopColor="#1E1B4B" />
            <stop offset="45%" stopColor="#4F46E5" />
            <stop offset="82%" stopColor="#7C3AED" />
            <stop offset="100%" stopColor="#C026D3" />
          </linearGradient>
          <radialGradient id="acsCorner" cx="0.84" cy="0.82" r="0.52">
            <stop offset="0%" stopColor="#FB7185" stopOpacity="0.52" />
            <stop offset="100%" stopColor="#7C3AED" stopOpacity="0" />
          </radialGradient>
          <linearGradient id="acsGlass" x1="250" y1="260" x2="774" y2="790" gradientUnits="userSpaceOnUse">
            <stop offset="0%" stopColor="#FFFFFF" stopOpacity="0.28" />
            <stop offset="100%" stopColor="#FFFFFF" stopOpacity="0.1" />
          </linearGradient>
        </defs>
        <rect x="44" y="44" width="936" height="936" rx="218" fill="url(#acsBg)" />
        <rect x="44" y="44" width="936" height="936" rx="218" fill="url(#acsCorner)" />
        <rect x="52" y="52" width="920" height="920" rx="210" stroke="#FFFFFF" strokeOpacity="0.24" strokeWidth="6" />
        <g transform="rotate(-7 512 512)">
          <rect x="242" y="256" width="520" height="520" rx="116" fill="#FFFFFF" fillOpacity="0.1" />
        </g>
        <rect x="236" y="252" width="532" height="532" rx="124" fill="url(#acsGlass)" stroke="#FFFFFF" strokeOpacity="0.4" strokeWidth="6" />
        <path d="M402 368 C402 347 425 334 443 345 L662 478 C680 489 680 515 662 526 L443 659 C425 670 402 657 402 636 Z" fill="#FFFFFF" />
        <path d="M474 442 L566 502 L474 562" stroke="#4F46E5" strokeWidth="30" strokeLinecap="round" strokeLinejoin="round" fill="none" />
        <rect x="330" y="704" width="144" height="22" rx="11" fill="#FFFFFF" fillOpacity="0.75" />
        <rect x="492" y="704" width="84" height="22" rx="11" fill="#FDE047" fillOpacity="0.92" />
        <rect x="594" y="704" width="60" height="22" rx="11" fill="#FFFFFF" fillOpacity="0.5" />
        <path
          className={interactive ? 'origin-[748px_252px] transition-transform duration-300 group-hover:scale-110 group-hover:rotate-12' : ''}
          d="M748 168 C754 226 774 246 832 252 C774 258 754 278 748 336 C742 278 722 258 664 252 C722 246 742 226 748 168 Z"
          fill="#FDE047"
        />
      </svg>
    </div>
  )
}
