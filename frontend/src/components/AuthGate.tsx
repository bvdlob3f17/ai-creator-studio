import { useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Lock } from 'lucide-react'
import { api } from '../services/api'
import { Card, Loading, Spinner } from './ui'

export default function AuthGate({ children }: { children: React.ReactNode }) {
  const qc = useQueryClient()
  const [password, setPassword] = useState('')
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)

  const { data, isLoading } = useQuery({
    queryKey: ['auth-status'],
    queryFn: () => api.get('/api/auth/status'),
    retry: false,
  })

  if (isLoading) {
    return (
      <div className="h-screen grid place-items-center bg-bg">
        <Loading />
      </div>
    )
  }

  if (!data?.enabled || data?.authenticated) {
    return <>{children}</>
  }

  const submit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!password.trim()) return
    setBusy(true)
    setErr('')
    try {
      await api.post('/api/auth/login', { password })
      await qc.invalidateQueries({ queryKey: ['auth-status'] })
    } catch (ex: any) {
      setErr(ex.message || '密码错误')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="h-screen grid place-items-center bg-bg p-4">
      <Card className="w-full max-w-sm p-6 space-y-4">
        <div className="flex items-center gap-3">
          <div className="w-10 h-10 rounded-xl bg-gradient-to-br from-brand to-[#9B5CF6] grid place-items-center text-white shadow">
            <Lock className="w-5 h-5" />
          </div>
          <div>
            <div className="font-bold text-[16px]">AI Creator Studio</div>
            <div className="text-[12px] text-sub">请输入访问密码进入工作台</div>
          </div>
        </div>
        <form onSubmit={submit} className="space-y-3">
          <input
            type="password"
            className="input"
            autoFocus
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            placeholder="输入 APP_ACCESS_PASSWORD"
          />
          {err && <div className="text-[12px] text-risk">{err}</div>}
          <button type="submit" disabled={busy || !password.trim()} className="btn-primary w-full justify-center">
            {busy ? <Spinner className="w-4 h-4" /> : '解锁进入'}
          </button>
        </form>
      </Card>
    </div>
  )
}
