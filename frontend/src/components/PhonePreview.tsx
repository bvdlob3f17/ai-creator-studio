import { useState } from 'react'
import { ChevronLeft, ChevronRight, Heart, Star, MessageCircle, Share2, Image as ImgIcon } from 'lucide-react'
import { cn } from './ui'

/** Xiaohongshu-style note preview inside a phone frame. Slides are the real rendered PNGs. */
export default function PhonePreview({ title, body, hashtags, images, nickname = 'AI 创作者', index, onIndex }: {
  title: string; body: string; hashtags: string[]; images: string[]; nickname?: string; index?: number; onIndex?: (i: number) => void
}) {
  const [inner, setInner] = useState(0)
  const i = index ?? inner
  const set = (n: number) => { const v = Math.max(0, Math.min(images.length - 1, n)); onIndex ? onIndex(v) : setInner(v) }
  return (
    <div className="mx-auto w-[300px] rounded-[40px] border-[7px] border-[#1c1c28] bg-white text-[#222] shadow-2xl overflow-hidden relative" style={{ height: 610 }}>
      <div className="absolute top-0 left-1/2 -translate-x-1/2 w-24 h-5 bg-[#1c1c28] rounded-b-2xl z-10" />
      <div className="h-8 flex items-end justify-between px-6 pb-0.5 text-[10px] font-semibold"><span>9:41</span><span>5G ▮▮▮</span></div>
      <div className="flex items-center gap-2 px-3 py-1.5">
        <ChevronLeft className="w-4 h-4" />
        <div className="w-6 h-6 rounded-full bg-gradient-to-br from-brand to-coral grid place-items-center text-white text-[9px] font-bold">AI</div>
        <div className="text-[11px] font-medium flex-1 truncate">{nickname}</div>
        <div className="text-[10px] text-[#ff2442] border border-[#ff2442] rounded-full px-2 py-0.5">关注</div>
      </div>
      <div className="overflow-y-auto" style={{ height: 470 }}>
        <div className="relative bg-[#f3f3f6]" style={{ aspectRatio: '3/4' }}>
          {images.length ? <img src={images[i]} className="w-full h-full object-cover" alt="" /> : <div className="w-full h-full grid place-items-center text-[#aaa] text-xs"><ImgIcon className="w-8 h-8" /></div>}
          {images.length > 1 && (<>
            <button className="absolute left-1 top-1/2 -translate-y-1/2 bg-black/30 text-white rounded-full p-0.5" onClick={() => set(i - 1)}><ChevronLeft className="w-4 h-4" /></button>
            <button className="absolute right-1 top-1/2 -translate-y-1/2 bg-black/30 text-white rounded-full p-0.5" onClick={() => set(i + 1)}><ChevronRight className="w-4 h-4" /></button>
            <div className="absolute top-2 right-2 bg-black/40 text-white text-[10px] px-1.5 rounded-full">{i + 1}/{images.length}</div>
            <div className="absolute bottom-2 left-0 right-0 flex justify-center gap-1">{images.map((_, k) => <span key={k} className={cn('w-1.5 h-1.5 rounded-full', k === i ? 'bg-[#ff2442]' : 'bg-white/70')} />)}</div>
          </>)}
        </div>
        <div className="p-3">
          <div className="font-semibold text-[13px] leading-snug">{title || '（标题）'}</div>
          <div className="text-[11px] mt-2 leading-relaxed whitespace-pre-wrap text-[#444]">{body || '（正文）'}</div>
          <div className="text-[11px] mt-2 text-[#13386c] leading-relaxed">{hashtags.map((h) => `#${h}`).join(' ')}</div>
        </div>
      </div>
      <div className="absolute bottom-0 left-0 right-0 h-10 border-t border-[#eee] bg-white flex items-center justify-between px-3 text-[10px] text-[#777]">
        <div className="bg-[#f3f3f6] rounded-full px-3 py-1 w-28">说点什么…</div>
        <span className="flex items-center gap-0.5"><Heart className="w-3.5 h-3.5" />赞</span>
        <span className="flex items-center gap-0.5"><Star className="w-3.5 h-3.5" />收藏</span>
        <span className="flex items-center gap-0.5"><MessageCircle className="w-3.5 h-3.5" />评论</span>
        <Share2 className="w-3.5 h-3.5" />
      </div>
    </div>
  )
}
