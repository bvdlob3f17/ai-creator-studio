"""Generate enterprise-grade vector app icons: desktop/icon.png, desktop/icon.ico, and frontend/public/favicon.svg."""
from __future__ import annotations
import io
from pathlib import Path
from PIL import Image
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]

ICON_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1024 1024" fill="none">
  <defs>
    <linearGradient id="bgGrad" x1="90" y1="60" x2="930" y2="960" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#1E1B4B"/>
      <stop offset="45%" stop-color="#4F46E5"/>
      <stop offset="82%" stop-color="#7C3AED"/>
      <stop offset="100%" stop-color="#C026D3"/>
    </linearGradient>
    <radialGradient id="topGlow" cx="0.28" cy="0.18" r="0.68">
      <stop offset="0%" stop-color="#A5B4FC" stop-opacity="0.45"/>
      <stop offset="100%" stop-color="#4F46E5" stop-opacity="0"/>
    </radialGradient>
    <radialGradient id="cornerGlow" cx="0.84" cy="0.82" r="0.52">
      <stop offset="0%" stop-color="#FB7185" stop-opacity="0.52"/>
      <stop offset="100%" stop-color="#7C3AED" stop-opacity="0"/>
    </radialGradient>
    <linearGradient id="glassCard" x1="250" y1="260" x2="774" y2="790" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#FFFFFF" stop-opacity="0.26"/>
      <stop offset="100%" stop-color="#FFFFFF" stop-opacity="0.08"/>
    </linearGradient>
    <linearGradient id="prismGrad" x1="370" y1="350" x2="670" y2="690" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#FFFFFF"/>
      <stop offset="100%" stop-color="#E0E7FF"/>
    </linearGradient>
    <linearGradient id="sparkGrad" x1="650" y1="180" x2="830" y2="360" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#FEF08A"/>
      <stop offset="55%" stop-color="#FDE047"/>
      <stop offset="100%" stop-color="#F9A8D4"/>
    </linearGradient>
    <filter id="softShadow" x="-12%" y="-12%" width="124%" height="128%">
      <feDropShadow dx="0" dy="18" stdDeviation="20" flood-color="#0F0B2E" flood-opacity="0.38"/>
    </filter>
    <filter id="sparkGlow" x="-40%" y="-40%" width="180%" height="180%">
      <feGaussianBlur stdDeviation="14" result="blur"/>
      <feMerge>
        <feMergeNode in="blur"/>
        <feMergeNode in="SourceGraphic"/>
      </feMerge>
    </filter>
  </defs>

  <!-- Squircle Base -->
  <rect x="44" y="44" width="936" height="936" rx="218" fill="url(#bgGrad)"/>
  <rect x="44" y="44" width="936" height="936" rx="218" fill="url(#topGlow)"/>
  <rect x="44" y="44" width="936" height="936" rx="218" fill="url(#cornerGlow)"/>
  <!-- Subtle Inner Specular Border -->
  <rect x="52" y="52" width="920" height="920" rx="210" stroke="#FFFFFF" stroke-opacity="0.22" stroke-width="4"/>

  <!-- Back Creative Canvas Layer (subtle tilted card) -->
  <g transform="rotate(-7 512 512)">
    <rect x="242" y="256" width="520" height="520" rx="116" fill="#FFFFFF" fill-opacity="0.09" stroke="#FFFFFF" stroke-opacity="0.16" stroke-width="3"/>
  </g>

  <!-- Main Frosted Media Studio Frame -->
  <g filter="url(#softShadow)">
    <rect x="236" y="252" width="532" height="532" rx="124" fill="url(#glassCard)" stroke="#FFFFFF" stroke-opacity="0.38" stroke-width="4"/>
  </g>

  <!-- Creative Play / Quill Prism Emblem -->
  <g filter="url(#softShadow)">
    <path d="M402 368 C402 347 425 334 443 345 L662 478 C680 489 680 515 662 526 L443 659 C425 670 402 657 402 636 Z" fill="url(#prismGrad)"/>
    <!-- Inner editorial nib slit / timeline cut accent -->
    <path d="M474 442 L566 502 L474 562" stroke="#4F46E5" stroke-width="26" stroke-linecap="round" stroke-linejoin="round" fill="none" stroke-opacity="0.88"/>
  </g>

  <!-- Bottom Timeline / Typography Rhythm Bars -->
  <rect x="330" y="704" width="144" height="20" rx="10" fill="#FFFFFF" fill-opacity="0.72"/>
  <rect x="492" y="704" width="84" height="20" rx="10" fill="#FDE047" fill-opacity="0.88"/>
  <rect x="594" y="704" width="60" height="20" rx="10" fill="#FFFFFF" fill-opacity="0.48"/>

  <!-- Luminous 4-Point AI Spark Star -->
  <g filter="url(#sparkGlow)">
    <path d="M748 168 C754 226 774 246 832 252 C774 258 754 278 748 336 C742 278 722 258 664 252 C722 246 742 226 748 168 Z" fill="url(#sparkGrad)"/>
  </g>
  <!-- Companion Micro Sparkle -->
  <path d="M824 342 C827 362 835 370 855 373 C835 376 827 384 824 404 C821 384 813 376 793 373 C813 370 821 362 824 342 Z" fill="#FFFFFF" fill-opacity="0.92"/>
</svg>
"""


def main() -> None:
    desktop_dir = ROOT / "desktop"
    fe_public = ROOT / "frontend" / "public"
    fe_public.mkdir(parents=True, exist_ok=True)
    desktop_dir.mkdir(parents=True, exist_ok=True)

    # Save scalable favicon SVG
    (fe_public / "favicon.svg").write_text(ICON_SVG, encoding="utf-8")

    # Render 1024x1024 transparent PNG via Chromium
    html = f"""<!doctype html><html><body style="margin:0;background:transparent;width:1024px;height:1024px;overflow:hidden;">{ICON_SVG}</body></html>"""
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": 1024, "height": 1024}, device_scale_factor=1)
        page.set_content(html)
        png_bytes = page.screenshot(omit_background=True)
        browser.close()

    master = Image.open(io.BytesIO(png_bytes)).convert("RGBA")
    png_512 = master.resize((512, 512), Image.LANCZOS)
    png_512.save(desktop_dir / "icon.png", format="PNG")

    master.save(
        desktop_dir / "icon.ico",
        format="ICO",
        sizes=[(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)],
    )
    print("Generated icons:", desktop_dir / "icon.png", desktop_dir / "icon.ico", fe_public / "favicon.svg")


if __name__ == "__main__":
    main()
