import { useEffect, useRef, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import {
  Eye, EyeOff, ShieldCheck, UserPlus, LogIn, CheckCircle2,
  User, Mail, Lock, Sparkles, Radar, PenSquare, Scissors
} from 'lucide-react'
import { api, authStorage } from '../services/api'
import BrandLogo from './BrandLogo'
import TitleBar from './TitleBar'
import { Loading, Spinner, cn } from './ui'

function passwordStrength(pwd: string): { label: string; score: number; color: string } {
  let s = 0
  if (pwd.length >= 6) s++
  if (pwd.length >= 10) s++
  if (/[A-Z]/.test(pwd) && /[a-z]/.test(pwd)) s++
  if (/[0-9]/.test(pwd) && /[^A-Za-z0-9]/.test(pwd)) s++
  if (s <= 1) return { label: '弱', score: 33, color: 'bg-rose-500' }
  if (s <= 2) return { label: '中', score: 66, color: 'bg-amber-400' }
  return { label: '强', score: 100, color: 'bg-emerald-400' }
}

export default function AuthGate({ children }: { children: React.ReactNode }) {
  const qc = useQueryClient()
  const [mode, setMode] = useState<'login' | 'register'>('login')
  const [account, setAccount] = useState('')
  const [username, setUsername] = useState('')
  const [email, setEmail] = useState('')
  const [displayName, setDisplayName] = useState('')
  const [password, setPassword] = useState('')
  const [confirmPwd, setConfirmPwd] = useState('')
  const [showPwd, setShowPwd] = useState(false)
  const [rememberMe, setRememberMe] = useState(true)
  const [err, setErr] = useState('')
  const [errKey, setErrKey] = useState(0)
  const [busy, setBusy] = useState(false)
  const [unlocked, setUnlocked] = useState(false)

  const heroImgRef = useRef<HTMLDivElement>(null)
  const rightPaneRef = useRef<HTMLDivElement>(null)

  const { data, isLoading, isError, error, refetch } = useQuery({
    queryKey: ['auth-status'],
    queryFn: () => api.get('/api/auth/status'),
    retry: 1,
  })

  useEffect(() => {
    const onUnauth = () => qc.invalidateQueries({ queryKey: ['auth-status'] })
    window.addEventListener('acs:unauthorized', onUnauth)
    return () => window.removeEventListener('acs:unauthorized', onUnauth)
  }, [qc])

  useEffect(() => {
    if (data && data.has_users === false) {
      setMode('register')
    }
  }, [data?.has_users])

  if (isLoading) {
    return (
      <div className="h-screen w-screen flex flex-col bg-[#090B1A] text-white">
        <TitleBar />
        <div className="flex-1 grid place-items-center">
          <Loading text="正在校验工作台身份…" />
        </div>
      </div>
    )
  }

  if (isError || !data) {
    return (
      <div className="h-screen w-screen flex flex-col bg-[#090B1A] text-white">
        <TitleBar />
        <div className="flex-1 grid place-items-center p-6">
          <div className="w-full max-w-md rounded-2xl border border-white/15 bg-white/[0.06] backdrop-blur-xl p-6 text-center space-y-4">
            <BrandLogo size={44} className="mx-auto" />
            <div className="space-y-1.5">
              <div className="text-[17px] font-bold">无法连接到工作台服务</div>
              <div className="text-[13px] text-white/65 leading-relaxed">
                {(error as any)?.message || '网络请求失败，请检查网络连接或稍后重试。'}
              </div>
            </div>
            <button
              type="button"
              onClick={() => refetch()}
              className="w-full h-10 rounded-xl bg-gradient-to-r from-indigo-600 to-violet-600 hover:brightness-110 text-white font-semibold text-[13px] transition"
            >
              重新连接
            </button>
          </div>
        </div>
      </div>
    )
  }

  if (!data.enabled || (data.authenticated && !unlocked)) {
    return <>{children}</>
  }

  const triggerError = (msg: string) => {
    setErr(msg)
    setErrKey((k) => k + 1)
  }

  const celebrateAndEnter = async () => {
    setUnlocked(true)
    setTimeout(async () => {
      await qc.invalidateQueries({ queryKey: ['auth-status'] })
      await qc.invalidateQueries({ queryKey: ['dashboard'] })
      setUnlocked(false)
    }, 580)
  }

  const handleLogin = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!account.trim() || !password) return
    setBusy(true)
    setErr('')
    try {
      const res = await api.post('/api/auth/login', { account: account.trim(), password, remember_me: rememberMe })
      if (res.access_token) authStorage.setTokens(res.access_token, res.refresh_token, rememberMe)
      await celebrateAndEnter()
    } catch (ex: any) {
      triggerError(ex.message || '账号或密码错误')
    } finally {
      setBusy(false)
    }
  }

  const handleRegister = async (e: React.FormEvent) => {
    e.preventDefault()
    const uname = username.trim()
    const em = email.trim()
    if (!/^[A-Za-z0-9_.\-\u4e00-\u9fa5]{3,32}$/.test(uname)) {
      triggerError('用户名需为 3-32 位字母、数字、下划线或中文（不能含空格）')
      return
    }
    if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(em)) {
      triggerError('请输入有效的邮箱地址')
      return
    }
    if (password.length < 6) {
      triggerError('密码长度至少需要 6 位')
      return
    }
    if (password !== confirmPwd) {
      triggerError('两次输入的密码不一致')
      return
    }
    setBusy(true)
    setErr('')
    try {
      const res = await api.post('/api/auth/register', {
        username: uname,
        email: em,
        display_name: displayName.trim() || uname,
        password,
        remember_me: true,
      })
      if (res.access_token) authStorage.setTokens(res.access_token, res.refresh_token, true)
      await celebrateAndEnter()
    } catch (ex: any) {
      triggerError(ex.message || '注册失败')
    } finally {
      setBusy(false)
    }
  }

  const onHeroMove = (e: React.MouseEvent<HTMLDivElement>) => {
    if (!heroImgRef.current) return
    const rect = e.currentTarget.getBoundingClientRect()
    const nx = ((e.clientX - rect.left) / rect.width - 0.5) * -14
    const ny = ((e.clientY - rect.top) / rect.height - 0.5) * -10
    heroImgRef.current.style.transform = `translate3d(${nx.toFixed(1)}px, ${ny.toFixed(1)}px, 0)`
  }

  const onRightMove = (e: React.MouseEvent<HTMLDivElement>) => {
    if (!rightPaneRef.current) return
    const rect = e.currentTarget.getBoundingClientRect()
    rightPaneRef.current.style.setProperty('--mx', `${e.clientX - rect.left}px`)
    rightPaneRef.current.style.setProperty('--my', `${e.clientY - rect.top}px`)
  }

  const strength = passwordStrength(password)

  return (
    <div className="h-screen w-screen overflow-hidden flex flex-col bg-[#090B1A] text-white select-none">
      <TitleBar />

      <div className="flex-1 min-h-0 grid grid-cols-1 lg:grid-cols-12 relative">
        {/* LEFT 58%: Full-Bleed Realistic Studio Hero */}
        <div
          onMouseMove={onHeroMove}
          className="lg:col-span-7 relative hidden lg:flex flex-col justify-between p-10 xl:p-12 overflow-hidden"
        >
          {/* Animated Studio Backdrop + Parallax */}
          <div ref={heroImgRef} className="absolute inset-0 transition-transform duration-300 ease-out pointer-events-none">
            <img
              src="/auth-studio-bg.jpg"
              alt="AI Creator Studio Workspace"
              className="w-full h-full object-cover auth-ken-burns opacity-90"
            />
          </div>
          {/* Vignette & Ambient Lighting Scrim */}
          <div className="absolute inset-0 bg-gradient-to-t from-[#090B1A] via-[#090B1A]/45 to-[#090B1A]/65 pointer-events-none" />
          <div className="absolute inset-0 bg-gradient-to-r from-[#090B1A]/75 via-transparent to-[#0E1122]/85 pointer-events-none" />

          {/* Top Brand Lockup */}
          <div className="relative z-10 flex items-center justify-between">
            <div className="flex items-center gap-3.5">
              <BrandLogo size={44} interactive />
              <div>
                <div className="font-bold text-[18px] tracking-tight flex items-center gap-2">
                  <span>AI Creator Studio</span>
                  <span className="text-[11px] font-medium px-2.5 py-0.5 rounded-full bg-white/10 border border-white/15 text-indigo-200 backdrop-blur-md">
                    Enterprise Suite
                  </span>
                </div>
                <div className="text-[12px] text-white/60">AI 博主全栈智能创作与运营平台</div>
              </div>
            </div>
          </div>

          {/* Bottom Editorial Copy + 3 Frosted Studio Cards */}
          <div className="relative z-10 space-y-6 max-w-2xl">
            <div className="space-y-2.5">
              <div className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-indigo-500/20 border border-indigo-400/30 text-[12px] text-indigo-200 backdrop-blur-md">
                <Sparkles className="w-3.5 h-3.5 text-amber-300" />
                <span>情报采集 · 图文排版 · 视频切片 · 自动运营</span>
              </div>
              <h1 className="text-[32px] xl:text-[36px] font-bold tracking-tight leading-tight">
                用 AI 驱动你的<span className="bg-gradient-to-r from-indigo-300 via-violet-200 to-amber-200 bg-clip-text text-transparent">全栈内容创作工厂</span>
              </h1>
              <p className="text-[14px] text-white/70 leading-relaxed max-w-xl">
                从全球前沿 AI 情报追踪与爆款拆解出发，一站式生成小红书图文、微信公众号深度排版长文与 9:16 带字幕短视频切片。
              </p>
            </div>

            <div className="grid grid-cols-3 gap-3">
              {[
                { icon: Radar, title: '全球情报与爆款', desc: '多源实时追踪 + 视频帧/语音拆解', tint: 'text-sky-300 bg-sky-500/15' },
                { icon: PenSquare, title: '双端图文创作', desc: '小红书去 AI 味 + 公众号内联排版', tint: 'text-violet-300 bg-violet-500/15' },
                { icon: Scissors, title: '视频切片工坊 V2', desc: '爆款模仿 + 去气口 + 剪映草稿导出', tint: 'text-amber-300 bg-amber-500/15' },
              ].map((item) => (
                <div
                  key={item.title}
                  className="group rounded-2xl p-3.5 bg-white/[0.06] hover:bg-white/[0.11] border border-white/10 hover:border-white/25 backdrop-blur-xl transition-all duration-200 hover:-translate-y-0.5"
                >
                  <div className={cn('w-8 h-8 rounded-xl grid place-items-center mb-2.5 transition-transform duration-200 group-hover:scale-110', item.tint)}>
                    <item.icon className="w-4 h-4" />
                  </div>
                  <div className="font-semibold text-[13px] text-white">{item.title}</div>
                  <div className="text-[11px] text-white/60 mt-0.5 leading-snug">{item.desc}</div>
                </div>
              ))}
            </div>

            <div className="flex items-center gap-2 text-[11px] text-white/50 pt-1">
              <ShieldCheck className="w-4 h-4 text-emerald-400 shrink-0" />
              <span>JWT HS256 签名鉴权 · Argon2id 加密存储 · Refresh 轮换防护</span>
            </div>
          </div>
        </div>

        {/* RIGHT 42%: Full-Height Architectural Auth Surface */}
        <div
          ref={rightPaneRef}
          onMouseMove={onRightMove}
          className="lg:col-span-5 relative flex flex-col justify-between bg-[#0E1122] lg:border-l border-white/10 overflow-y-auto"
          style={{
            backgroundImage: 'radial-gradient(480px circle at var(--mx, 50%) var(--my, 35%), rgba(109, 94, 245, 0.14), transparent 70%)',
          }}
        >
          {/* Mobile Compact Header */}
          <div className="lg:hidden flex items-center gap-2.5 px-6 pt-6">
            <BrandLogo size={36} interactive />
            <div>
              <div className="font-bold text-[16px]">AI Creator Studio</div>
              <div className="text-[11px] text-white/60">Enterprise Creator Suite</div>
            </div>
          </div>

          {/* Center Form Container */}
          <div className="w-full max-w-[420px] mx-auto px-6 sm:px-9 py-8 my-auto space-y-6 auth-fade-up" key={mode}>
            <div className="space-y-1.5">
              <h2 className="text-[24px] font-bold tracking-tight">
                {data?.has_users === false
                  ? '初始化管理员账号'
                  : mode === 'login' ? '欢迎回来，请登录' : '创建创作者账号'}
              </h2>
              <p className="text-[13px] text-white/60">
                {data?.has_users === false
                  ? '首个注册账号将自动成为工作台管理员，立即开启创作'
                  : mode === 'login' ? '使用已注册的用户名或邮箱登录工作台' : '填写以下信息完成注册并自动登录'}
              </p>
            </div>

            {/* Animated Segmented Switcher */}
            {data?.allow_register && (
              <div className="relative grid grid-cols-2 bg-white/[0.06] p-1 rounded-xl border border-white/10 text-[13px]">
                <div
                  className={cn(
                    'absolute top-1 bottom-1 w-[calc(50%-4px)] rounded-lg bg-gradient-to-r from-indigo-600 to-violet-600 shadow-md transition-transform duration-300 ease-out',
                    mode === 'register' ? 'translate-x-[calc(100%+4px)]' : 'translate-x-0'
                  )}
                />
                <button
                  type="button"
                  onClick={() => { setMode('login'); setErr('') }}
                  className={cn('relative z-10 py-2 rounded-lg font-medium transition-colors', mode === 'login' ? 'text-white' : 'text-white/60 hover:text-white')}
                >
                  账号登录
                </button>
                <button
                  type="button"
                  onClick={() => { setMode('register'); setErr('') }}
                  className={cn('relative z-10 py-2 rounded-lg font-medium transition-colors', mode === 'register' ? 'text-white' : 'text-white/60 hover:text-white')}
                >
                  注册账号
                </button>
              </div>
            )}

            {mode === 'login' ? (
              <form onSubmit={handleLogin} className="space-y-4">
                <div>
                  <label className="text-[12px] font-medium text-white/75 mb-1.5 block">用户名或邮箱</label>
                  <div className="relative group">
                    <User className="w-4 h-4 absolute left-3.5 top-1/2 -translate-y-1/2 text-white/40 group-focus-within:text-indigo-400 transition-colors" />
                    <input
                      className="w-full h-11 rounded-xl bg-white/[0.05] border border-white/15 pl-10 pr-3.5 text-[13px] text-white placeholder:text-white/35 outline-none transition-all focus:border-indigo-400 focus:bg-white/[0.08] focus:ring-2 focus:ring-indigo-500/25"
                      autoFocus
                      value={account}
                      onChange={(e) => setAccount(e.target.value)}
                      placeholder="输入用户名或注册邮箱"
                    />
                  </div>
                </div>
                <div>
                  <label className="text-[12px] font-medium text-white/75 mb-1.5 block">登录密码</label>
                  <div className="relative group">
                    <Lock className="w-4 h-4 absolute left-3.5 top-1/2 -translate-y-1/2 text-white/40 group-focus-within:text-indigo-400 transition-colors" />
                    <input
                      type={showPwd ? 'text' : 'password'}
                      className="w-full h-11 rounded-xl bg-white/[0.05] border border-white/15 pl-10 pr-10 text-[13px] text-white placeholder:text-white/35 outline-none transition-all focus:border-indigo-400 focus:bg-white/[0.08] focus:ring-2 focus:ring-indigo-500/25"
                      value={password}
                      onChange={(e) => setPassword(e.target.value)}
                      placeholder="输入登录密码"
                    />
                    <button
                      type="button"
                      onClick={() => setShowPwd(!showPwd)}
                      className="absolute right-3 top-1/2 -translate-y-1/2 text-white/45 hover:text-white transition-colors"
                    >
                      {showPwd ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                    </button>
                  </div>
                </div>

                <div className="flex items-center justify-between text-[12px] text-white/65">
                  <label className="inline-flex items-center gap-2 cursor-pointer select-none hover:text-white transition-colors">
                    <input
                      type="checkbox"
                      checked={rememberMe}
                      onChange={(e) => setRememberMe(e.target.checked)}
                      className="w-4 h-4 rounded border-white/20 bg-white/10 accent-indigo-500"
                    />
                    <span>保持登录 14 天</span>
                  </label>
                  <span className="text-[11px] text-white/40">防爆破保护已启用</span>
                </div>

                {err && (
                  <div key={errKey} className="auth-shake rounded-xl bg-rose-500/15 border border-rose-500/35 px-3.5 py-2.5 text-[12px] text-rose-200">
                    {err}
                  </div>
                )}

                <button
                  type="submit"
                  disabled={busy || !account.trim() || !password}
                  className="auth-btn-shimmer w-full h-11 rounded-xl bg-gradient-to-r from-indigo-600 via-violet-600 to-fuchsia-600 hover:brightness-110 text-white font-semibold text-[14px] shadow-[0_8px_24px_rgba(99,102,241,0.38)] transition-all active:scale-[0.98] disabled:opacity-50 disabled:cursor-not-allowed flex items-center justify-center gap-2"
                >
                  {busy ? <Spinner className="w-4 h-4" /> : <><LogIn className="w-4 h-4" />登录进入工作台</>}
                </button>
              </form>
            ) : (
              <form onSubmit={handleRegister} className="space-y-3.5">
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  <div>
                    <label className="text-[12px] font-medium text-white/75 mb-1.5 block">用户名 *</label>
                    <div className="relative group">
                      <User className="w-4 h-4 absolute left-3 top-1/2 -translate-y-1/2 text-white/40 group-focus-within:text-indigo-400 transition-colors" />
                      <input
                        className="w-full h-11 rounded-xl bg-white/[0.05] border border-white/15 pl-9 pr-3 text-[13px] text-white placeholder:text-white/35 outline-none transition-all focus:border-indigo-400 focus:bg-white/[0.08] focus:ring-2 focus:ring-indigo-500/25"
                        autoFocus
                        value={username}
                        onChange={(e) => setUsername(e.target.value)}
                        placeholder="3-32位字符"
                      />
                    </div>
                  </div>
                  <div>
                    <label className="text-[12px] font-medium text-white/75 mb-1.5 block">显示昵称（可选）</label>
                    <input
                      className="w-full h-11 rounded-xl bg-white/[0.05] border border-white/15 px-3.5 text-[13px] text-white placeholder:text-white/35 outline-none transition-all focus:border-indigo-400 focus:bg-white/[0.08] focus:ring-2 focus:ring-indigo-500/25"
                      value={displayName}
                      onChange={(e) => setDisplayName(e.target.value)}
                      placeholder="如：AI 专栏主理人"
                    />
                  </div>
                </div>

                <div>
                  <label className="text-[12px] font-medium text-white/75 mb-1.5 block">邮箱 *</label>
                  <div className="relative group">
                    <Mail className="w-4 h-4 absolute left-3.5 top-1/2 -translate-y-1/2 text-white/40 group-focus-within:text-indigo-400 transition-colors" />
                    <input
                      type="email"
                      className="w-full h-11 rounded-xl bg-white/[0.05] border border-white/15 pl-10 pr-3.5 text-[13px] text-white placeholder:text-white/35 outline-none transition-all focus:border-indigo-400 focus:bg-white/[0.08] focus:ring-2 focus:ring-indigo-500/25"
                      value={email}
                      onChange={(e) => setEmail(e.target.value)}
                      placeholder="creator@example.com"
                    />
                  </div>
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                  <div>
                    <label className="text-[12px] font-medium text-white/75 mb-1.5 block">设置密码（≥6位）*</label>
                    <div className="relative group">
                      <Lock className="w-4 h-4 absolute left-3 top-1/2 -translate-y-1/2 text-white/40 group-focus-within:text-indigo-400 transition-colors" />
                      <input
                        type={showPwd ? 'text' : 'password'}
                        className="w-full h-11 rounded-xl bg-white/[0.05] border border-white/15 pl-9 pr-9 text-[13px] text-white placeholder:text-white/35 outline-none transition-all focus:border-indigo-400 focus:bg-white/[0.08] focus:ring-2 focus:ring-indigo-500/25"
                        value={password}
                        onChange={(e) => setPassword(e.target.value)}
                        placeholder="至少 6 位"
                      />
                      <button
                        type="button"
                        onClick={() => setShowPwd(!showPwd)}
                        className="absolute right-2.5 top-1/2 -translate-y-1/2 text-white/45 hover:text-white"
                      >
                        {showPwd ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                      </button>
                    </div>
                  </div>
                  <div>
                    <label className="text-[12px] font-medium text-white/75 mb-1.5 block">确认密码 *</label>
                    <input
                      type={showPwd ? 'text' : 'password'}
                      className="w-full h-11 rounded-xl bg-white/[0.05] border border-white/15 px-3.5 text-[13px] text-white placeholder:text-white/35 outline-none transition-all focus:border-indigo-400 focus:bg-white/[0.08] focus:ring-2 focus:ring-indigo-500/25"
                      value={confirmPwd}
                      onChange={(e) => setConfirmPwd(e.target.value)}
                      placeholder="再次输入密码"
                    />
                  </div>
                </div>

                {password && (
                  <div className="space-y-1">
                    <div className="flex justify-between text-[11px] text-white/60">
                      <span>密码强度</span>
                      <span>{strength.label}</span>
                    </div>
                    <div className="h-1.5 rounded-full bg-white/10 overflow-hidden">
                      <div className={cn('h-full transition-all duration-300', strength.color)} style={{ width: `${strength.score}%` }} />
                    </div>
                  </div>
                )}

                <div className="flex items-center justify-between text-[12px] text-white/65">
                  <label className="inline-flex items-center gap-2 cursor-pointer select-none hover:text-white transition-colors">
                    <input
                      type="checkbox"
                      checked={rememberMe}
                      onChange={(e) => setRememberMe(e.target.checked)}
                      className="w-4 h-4 rounded border-white/20 bg-white/10 accent-indigo-500"
                    />
                    <span>保持登录 14 天</span>
                  </label>
                  <span className="text-[11px] text-white/40">防爆破保护已启用</span>
                </div>

                {err && (
                  <div key={errKey} className="auth-shake rounded-xl bg-rose-500/15 border border-rose-500/35 px-3.5 py-2.5 text-[12px] text-rose-200">
                    {err}
                  </div>
                )}

                <button
                  type="submit"
                  disabled={busy || !username.trim() || !email.trim() || password.length < 6}
                  className="auth-btn-shimmer w-full h-11 rounded-xl bg-gradient-to-r from-indigo-600 via-violet-600 to-fuchsia-600 hover:brightness-110 text-white font-semibold text-[14px] shadow-[0_8px_24px_rgba(99,102,241,0.38)] transition-all active:scale-[0.98] disabled:opacity-50 disabled:cursor-not-allowed flex items-center justify-center gap-2"
                >
                  {busy ? <Spinner className="w-4 h-4" /> : <><UserPlus className="w-4 h-4" />{data?.has_users === false ? '创建管理员并进入' : '注册并进入工作台'}</>}
                </button>
              </form>
            )}
          </div>

          <div className="px-6 py-4 text-center text-[11px] text-white/40 border-t border-white/5">
            AI Creator Studio · JWT HS256 Protected Workspace
          </div>
        </div>

        {/* Unlock Celebration Overlay */}
        {unlocked && (
          <div className="absolute inset-0 z-50 bg-[#090B1A]/90 backdrop-blur-xl grid place-items-center auth-fade-up">
            <div className="text-center space-y-4">
              <div className="relative w-20 h-20 mx-auto grid place-items-center">
                <span className="absolute inset-0 rounded-full border-2 border-emerald-400/60 auth-pulse-ring" />
                <div className="w-16 h-16 rounded-full bg-emerald-500/20 border border-emerald-400/50 grid place-items-center text-emerald-300 shadow-[0_0_32px_rgba(16,185,129,0.45)]">
                  <CheckCircle2 className="w-8 h-8" />
                </div>
              </div>
              <div>
                <div className="text-[18px] font-bold">身份验证通过</div>
                <div className="text-[13px] text-white/65 mt-1">正在载入你的 AI 创作工作台…</div>
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  )
}
