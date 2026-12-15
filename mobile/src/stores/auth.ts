import { defineStore } from 'pinia'
import { clearTokens, getAccessToken, http, saveTokens } from '../utils/request'

const USER_KEY = 'acs_mobile_user'

export const useAuthStore = defineStore('auth', {
  state: () => ({
    user: null as any,
    token: '' as string,
  }),
  getters: {
    isAuthenticated: (s) => Boolean(s.token),
  },
  actions: {
    hydrate() {
      this.token = getAccessToken()
      try {
        const raw = uni.getStorageSync(USER_KEY)
        if (raw) this.user = typeof raw === 'string' ? JSON.parse(raw) : raw
      } catch { /* ignore */ }
    },
    setUser(u: any) {
      this.user = u
      if (u) uni.setStorageSync(USER_KEY, JSON.stringify(u))
      else uni.removeStorageSync(USER_KEY)
    },
    async checkStatus(): Promise<any> {
      const st = await http.get('/api/auth/status')
      if (st.user) this.setUser(st.user)
      return st
    },
    async login(account: string, password: string) {
      const res = await http.post('/api/auth/login', { account, password, remember_me: true })
      saveTokens(res.access_token, res.refresh_token)
      this.token = res.access_token
      this.setUser(res.user)
      return res
    },
    async register(payload: { username: string; email: string; display_name?: string; password: string }) {
      const res = await http.post('/api/auth/register', { ...payload, remember_me: true })
      saveTokens(res.access_token, res.refresh_token)
      this.token = res.access_token
      this.setUser(res.user)
      return res
    },
    async logout() {
      try {
        await http.post('/api/auth/logout', {})
      } catch { /* ignore */ }
      clearTokens()
      this.token = ''
      this.setUser(null)
      uni.reLaunch({ url: '/pages/login/index' })
    },
    async logoutAll() {
      await http.post('/api/auth/logout-all', {})
      clearTokens()
      this.token = ''
      this.setUser(null)
      uni.reLaunch({ url: '/pages/login/index' })
    },
  },
})
