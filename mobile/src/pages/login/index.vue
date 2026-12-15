<template>
  <view class="login-wrap">
    <view class="hero">
      <view class="brand-badge">AI Creator Studio</view>
      <view class="hero-title">全栈内容创作与多端运营工作台</view>
      <view class="hero-sub">当前运行端：{{ platformName }} · JWT 安全鉴权</view>
    </view>

    <view class="card form-card">
      <view class="seg">
        <view :class="['seg-item', mode === 'login' ? 'seg-active' : '']" @tap="mode = 'login'">账号登录</view>
        <view :class="['seg-item', mode === 'register' ? 'seg-active' : '']" @tap="mode = 'register'">注册账号</view>
      </view>

      <view v-if="mode === 'login'" class="fields">
        <input v-model="account" class="inp" placeholder="用户名或邮箱" />
        <input v-model="password" class="inp" password placeholder="登录密码" />
        <button class="btn-primary submit-btn" :disabled="busy" @tap="onLogin">
          {{ busy ? '登录中…' : '登录进入工作台' }}
        </button>
      </view>

      <view v-else class="fields">
        <input v-model="username" class="inp" placeholder="用户名（3-32位）" />
        <input v-model="displayName" class="inp" placeholder="显示昵称（可选）" />
        <input v-model="email" class="inp" placeholder="邮箱（creator@example.com）" />
        <input v-model="password" class="inp" password placeholder="设置密码（至少6位）" />
        <input v-model="confirmPwd" class="inp" password placeholder="确认密码" />
        <button class="btn-primary submit-btn" :disabled="busy" @tap="onRegister">
          {{ busy ? '创建中…' : '注册并进入工作台' }}
        </button>
      </view>

      <view class="server-toggle" @tap="showServer = !showServer">
        <text class="muted">{{ showServer ? '收起服务器配置 ▲' : '小程序 / App 连接电脑端后端配置 ▼' }}</text>
      </view>
      <view v-if="showServer" class="server-box">
        <input v-model="serverUrl" class="inp" placeholder="如 http://192.168.1.100:8000（H5 可留空）" />
        <button class="btn-soft" @tap="saveServer">保存服务器地址</button>
      </view>
    </view>
  </view>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useAuthStore } from '../../stores/auth'
import { getPlatformName, getServerBaseUrl, setServerBaseUrl } from '../../utils/env'

const auth = useAuthStore()
const platformName = getPlatformName()
const mode = ref<'login' | 'register'>('login')
const account = ref('')
const username = ref('')
const displayName = ref('')
const email = ref('')
const password = ref('')
const confirmPwd = ref('')
const busy = ref(false)
const showServer = ref(false)
const serverUrl = ref(getServerBaseUrl())

onMounted(async () => {
  try {
    const st = await auth.checkStatus()
    if (st && st.has_users === false) mode.value = 'register'
    if (st && st.authenticated) {
      uni.switchTab({ url: '/pages/index/index' })
    }
  } catch { /* ignore */ }
})

function saveServer() {
  setServerBaseUrl(serverUrl.value)
  uni.showToast({ title: '服务器地址已保存', icon: 'success' })
}

async function onLogin() {
  if (!account.value.trim() || !password.value) {
    uni.showToast({ title: '请输入账号和密码', icon: 'none' })
    return
  }
  busy.value = true
  try {
    await auth.login(account.value.trim(), password.value)
    uni.switchTab({ url: '/pages/index/index' })
  } catch (e: any) {
    uni.showToast({ title: e.message || '登录失败', icon: 'none' })
  } finally {
    busy.value = false
  }
}

async function onRegister() {
  if (!username.value.trim() || !email.value.trim() || password.value.length < 6) {
    uni.showToast({ title: '请完整填写注册信息（密码至少6位）', icon: 'none' })
    return
  }
  if (password.value !== confirmPwd.value) {
    uni.showToast({ title: '两次密码不一致', icon: 'none' })
    return
  }
  busy.value = true
  try {
    await auth.register({
      username: username.value.trim(),
      email: email.value.trim(),
      display_name: displayName.value.trim() || username.value.trim(),
      password: password.value,
    })
    uni.switchTab({ url: '/pages/index/index' })
  } catch (e: any) {
    uni.showToast({ title: e.message || '注册失败', icon: 'none' })
  } finally {
    busy.value = false
  }
}
</script>

<style scoped lang="scss">
.login-wrap {
  min-height: 100vh;
  background: linear-gradient(160deg, #0b0e23 0%, #1c1845 55%, #0f132c 100%);
  padding: 90rpx 32rpx 48rpx;
}
.hero {
  color: #ffffff;
  margin-bottom: 44rpx;
}
.brand-badge {
  display: inline-block;
  padding: 8rpx 20rpx;
  border-radius: 999rpx;
  background: rgba(109, 94, 245, 0.35);
  border: 1rpx solid rgba(165, 180, 252, 0.35);
  font-size: 24rpx;
  margin-bottom: 18rpx;
}
.hero-title {
  font-size: 40rpx;
  font-weight: 700;
  line-height: 1.3;
}
.hero-sub {
  font-size: 24rpx;
  color: rgba(255, 255, 255, 0.72);
  margin-top: 10rpx;
}
.form-card {
  padding: 30rpx;
}
.seg {
  display: flex;
  background: #f3f1ff;
  border-radius: 16rpx;
  padding: 6rpx;
  margin-bottom: 24rpx;
}
.seg-item {
  flex: 1;
  text-align: center;
  padding: 14rpx 0;
  border-radius: 12rpx;
  font-size: 26rpx;
  color: #6c708c;
}
.seg-active {
  background: #ffffff;
  color: #6d5ef5;
  font-weight: 600;
}
.fields {
  display: flex;
  flex-direction: column;
  gap: 18rpx;
}
.inp {
  height: 82rpx;
  border: 1rpx solid #e0e2f2;
  border-radius: 16rpx;
  padding: 0 24rpx;
  font-size: 28rpx;
  background: #fafbff;
}
.submit-btn {
  margin-top: 8rpx;
}
.server-toggle {
  margin-top: 24rpx;
  text-align: center;
}
.server-box {
  margin-top: 16rpx;
  display: flex;
  flex-direction: column;
  gap: 12rpx;
}
</style>
