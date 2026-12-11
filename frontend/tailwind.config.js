/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  darkMode: 'class',
  theme: {
    extend: {
      colors: {
        bg: 'rgb(var(--bg) / <alpha-value>)',
        card: 'rgb(var(--card) / <alpha-value>)',
        ink: 'rgb(var(--ink) / <alpha-value>)',
        sub: 'rgb(var(--sub) / <alpha-value>)',
        line: 'rgb(var(--line) / <alpha-value>)',
        soft: 'rgb(var(--soft) / <alpha-value>)',
        brand: { DEFAULT: '#6D5EF5', 50: '#F1EFFF', 100: '#E6E3FF', 600: '#5B4BE0' },
        coral: { DEFAULT: '#FF4D5E', 50: '#FFF0F1' },
        ok: '#18A874',
        warn: '#F59E0B',
        risk: '#EF4444',
      },
      fontFamily: { sans: ['Inter', '"Noto Sans SC"', '"Microsoft YaHei"', 'system-ui', 'sans-serif'] },
      boxShadow: { card: '0 1px 2px rgba(31,35,80,.04), 0 8px 24px rgba(31,35,80,.05)' },
    },
  },
  plugins: [],
}
