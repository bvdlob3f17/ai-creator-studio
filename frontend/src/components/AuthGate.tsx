import { useEffect, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Eye, EyeOff, ShieldCheck, Sparkles, UserPlus, LogIn, CheckCircle2 } from 'lucide-react'
import { api, authStorage } from '../services/api'
import BrandLogo from './BrandLogo'
import { Card, Loading, Spinner, cn } from './ui'

function passwordStrength(pwd: string): { label: string; score: number; color: string } {
  let s = 0
  if (pwd.length >= 6) s++
  if (pwd.length >= 10) s++
  if (/[A-Z]/.test(pwd) && /[a-z]/.test(pwd)) s++
  if (/[0-9]/.test(pwd) && /[^A-Za-z0-9]/.test(pwd)) s++
  if (s <= 1) return { label: '弱', score: 33, color: 'bg-risk' }
  if (s <= 2) return { label: '中', score: 66, color: 'bg-warn' }
  return { label: '强', score: 100, color: 'bg-ok' }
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
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)

  const { data, isLoading } = useQuery({
    queryKey: ['auth-status'],
    queryFn: () => api.get('/api/auth/status'),
    retry: false,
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
      <div className="h-screen grid place-items-center bg-bg">
        <Loading text="正在校验工作台身份…" />
      </div>
    )
  }

  if (!data?.enabled || data?.authenticated) {
    return <>{children}</>
  }

  const handleLogin = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!account.trim() || !password) return
    setBusy(true)
    setErr('')
    try {
      const res = await api.post('/api/auth/login', { account: account.trim(), password })
      if (res.access_token) authStorage.setTokens(res.access_token, res.refresh_token)
      await qc.invalidateQueries({ queryKey: ['auth-status'] })
      await qc.invalidateQueries({ queryKey: ['dashboard'] })
    } catch (ex: any) {
      setErr(ex.message || '账号或密码错误')
    } finally {
      setBusy(false)
    }
  }

  const handleRegister = async (e: React.FormEvent) => {
    e.preventDefault()
    if (password !== confirmPwd) {
      setErr('两次输入的密码不一致')
      return
    }
    setBusy(true)
    setErr('')
    try {
      const res = await api.post('/api/auth/register', {
        username: username.trim(),
        email: email.trim(),
        display_name: displayName.trim() || username.trim(),
        password,
      })
      if (res.access_token) authStorage.setTokens(res.access_token, res.refresh_token)
      await qc.invalidateQueries({ queryKey: ['auth-status'] })
      await qc.invalidateQueries({ queryKey: ['dashboard'] })
    } catch (ex: any) {
      setErr(ex.message || '注册失败')
    } finally {
      setBusy(false)
    }
  }

  const strength = passwordStrength(password)

  return (
    <div className="min-h-screen bg-bg grid place-items-center p-4">
      <Card className="w-full max-w-4xl overflow-hidden grid grid-cols-1 lg:grid-cols-12 shadow-2xl border-line/80">
        {/* Left Brand Showcase */}
        <div className="lg:col-span-5 p-8 text-white bg-gradient-to-br from-[#1E1B4B] via-[#4338CA] to-[#7C3AED] flex flex-col justify-between relative overflow-hidden">
          <div className="absolute -right-12 -bottom-12 w-56 h-56 rounded-full bg-pink-500/25 blur-3xl pointer-events-none" />
          <div className="space-y-5 relative z-10">
            <BrandLogo size={64} interactive />
            <div>
              <h1 className="text-[22px] font-bold tracking-tight">AI Creator Studio</h1>
              <p className="text-[13px] text-white/75 mt-1 leading-relaxed">
                面向 AI 技术博主的端到端智能内容创作、公众号排版与短视频切片工作台
              </p>
            </div>
            <div className="space-y-2.5 pt-2 text-[12px] text-white/90">
              {[
                '全球 AI 情报实时采集与爆款拆解',
                '小红书去 AI 味图文 + 1080×1440 视觉渲染',
                '微信公众号长文排版 + 一键富文本 / 草稿箱',
                '短视频 AI 高光切片 + 去气口 + 9:16 字幕',
              ].map((feat) => (
                <div key={feat} className="flex items-center gap-2">
                  <CheckCircle2 className="w-4 h-4 text-amber-300 shrink-0" />
                  <span>{feat}</span>
                </div>
              ))}
            </div>
          </div>
          <div className="pt-8 relative z-10 flex items-center gap-2 text-[11px] text-white/70">
            <ShieldCheck className="w-4 h-4 text-emerald-300 shrink-0" />
            <span>JWT HS256 签名鉴权 · 本地数据安全隔离</span>
          </div>
        </div>

        {/* Right Auth Form */}
        <div className="lg:col-span-7 p-7 sm:p-9 bg-card flex flex-col justify-center space-y-5">
          <div className="flex items-center justify-between gap-2">
            <div>
              <h2 className="text-[19px] font-bold">
                {data?.has_users === false
                  ? '初始化管理员账号'
                  : mode === 'login' ? '欢迎回来，请登录' : '注册新创作者账号'}
              </h2>
              <p className="text-[12px] text-sub mt-0.5">
                {data?.has_users === false
                  ? '首个注册账号将自动成为工作台管理员'
                  : '使用已注册账号登录，进入个人创作工作台'}
              </p>
            </div>
            {data?.allow_register && (
              <div className="flex bg-soft p-1 rounded-xl text-[12px]">
                <button
                  type="button"
                  onClick={() => { setMode('login'); setErr('') }}
                  className={cn('px-3 py-1.5 rounded-lg font-medium transition', mode === 'login' ? 'bg-card text-brand shadow-sm' : 'text-sub hover:text-ink')}
                >
                  登录
                </button>
                <button
                  type="button"
                  onClick={() => { setMode('register'); setErr('') }}
                  className={cn('px-3 py-1.5 rounded-lg font-medium transition', mode === 'register' ? 'bg-card text-brand shadow-sm' : 'text-sub hover:text-ink')}
                >
                  注册
                </button>
              </div>
            )}
          </div>

          {mode === 'login' ? (
            <form onSubmit={handleLogin} className="space-y-4">
              <div>
                <label className="label">用户名或邮箱</label>
                <input
                  className="input"
                  autoFocus
                  value={account}
                  onChange={(e) => setAccount(e.target.value)}
                  placeholder="输入用户名或注册邮箱"
                />
              </div>
              <div>
                <label className="label">密码</label>
                <div className="relative">
                  <input
                    type={showPwd ? 'text' : 'password'}
                    className="input pr-10"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    placeholder="输入登录密码"
                  />
                  <button
                    type="button"
                    onClick={() => setShowPwd(!showPwd)}
                    className="absolute right-2.5 top-1/2 -translate-y-1/2 text-sub hover:text-ink"
                  >
                    {showPwd ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                  </button>
                </div>
              </div>
              {err && <div className="rounded-xl bg-risk/10 border border-risk/30 px-3 py-2 text-[12px] text-risk">{err}</div>}
              <button type="submit" disabled={busy || !account.trim() || !password} className="btn-primary w-full justify-center h-10">
                {busy ? <Spinner className="w-4 h-4" /> : <><LogIn className="w-4 h-4" />登录工作台</>}
              </button>
            </form>
          ) : (
            <form onSubmit={handleRegister} className="space-y-3.5">
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label className="label">用户名 *</label>
                  <input className="input" autoFocus value={username} onChange={(e) => setUsername(e.target.value)} placeholder="3-32位字母/数字/中文" />
                </div>
                <div>
                  <label className="label">显示昵称（可选）</label>
                  <input className="input" value={displayName} onChange={(e) => setDisplayName(e.target.value)} placeholder="如：AI 专栏主理人" />
                </div>
              </div>
              <div>
                <label className="label">邮箱 *</label>
                <input type="email" className="input" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="creator@example.com" />
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div>
                  <label className="label">设置密码（≥6位）*</label>
                  <div className="relative">
                    <input
                      type={showPwd ? 'text' : 'password'}
                      className="input pr-9"
                      value={password}
                      onChange={(e) => setPassword(e.target.value)}
                      placeholder="至少 6 位字符"
                    />
                    <button type="button" onClick={() => setShowPwd(!showPwd)} className="absolute right-2.5 top-1/2 -translate-y-1/2 text-sub hover:text-ink">
                      {showPwd ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
                    </button>
                  </div>
                </div>
                <div>
                  <label className="label">确认密码 *</label>
                  <input
                    type={showPwd ? 'text' : 'password'}
                    className="input"
                    value={confirmPwd}
                    onChange={(e) => setConfirmPwd(e.target.value)}
                    placeholder="再次输入密码"
                  />
                </div>
              </div>
              {password && (
                <div className="space-y-1">
                  <div className="flex justify-between text-[11px] text-sub">
                    <span>密码强度</span>
                    <span>{strength.label}</span>
                  </div>
                  <div className="h-1.5 rounded-full bg-soft overflow-hidden">
                    <div className={cn('h-full transition-all duration-300', strength.color)} style={{ width: `${strength.score}%` }} />
                  </div>
                </div>
              )}
              {err && <div className="rounded-xl bg-risk/10 border border-risk/30 px-3 py-2 text-[12px] text-risk">{err}</div>}
              <button
                type="submit"
                disabled={busy || !username.trim() || !email.trim() || password.length < 6}
                className="btn-primary w-full justify-center h-10"
              >
                {busy ? <Spinner className="w-4 h-4" /> : <><UserPlus className="w-4 h-4" />{data?.has_users === false ? '创建管理员并进入' : '注册并登录'}</>}
              </button>
            </form>
          )}
        </div>
      </Card>
    </div>
  )
}
