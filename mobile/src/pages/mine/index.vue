<template>
  <view class="page-wrap">
    <view class="card profile-card">
      <view class="avatar">{{ (auth.user?.display_name || auth.user?.username || 'A').slice(0, 1).toUpperCase() }}</view>
      <view class="p-info">
        <view class="p-name">{{ auth.user?.display_name || auth.user?.username || '创作者' }}</view>
        <view class="muted">{{ auth.user?.email || '已认证用户' }} · {{ auth.user?.role === 'admin' ? '管理员' : '成员' }}</view>
      </view>
      <view class="badge">{{ platformName }}</view>
    </view>

    <view class="card">
      <view class="sec-title">多端后端地址配置</view>
      <view class="muted tip">H5 端留空即可复用当前域名；微信小程序 / App 需填入电脑局域网 IP 或公网域名（如 http://192.168.1.100:8000）。</view>
      <input v-model="serverUrl" class="inp" placeholder="http://127.0.0.1:8000（H5 可留空）" />
      <view class="btn-row">
        <button class="btn-soft flex1" @tap="saveAndTest">保存并测试连通性</button>
      </view>
    </view>

    <view class="card">
      <view class="sec-title">活跃登录会话（{{ sessions.length }}）</view>
      <view v-for="s in sessions.slice(0, 4)" :key="s.id" class="sess-row">
        <text class="sess-ua">{{ s.ip_addr || '127.0.0.1' }} · {{ (s.user_agent || 'Client').slice(0, 24) }}</text>
        <text class="muted">{{ s.is_current ? '当前设备' : '其他设备' }}</text>
      </view>
      <view class="btn-row">
        <button class="btn-soft flex1" @tap="onLogoutAll">下线全部设备</button>
        <button class="btn-danger flex1" @tap="onLogout">退出当前登录</button>
      </view>
    </view>
  </view>
</template>

<script setup lang="ts">
import { onShow } from '@dcloudio/uni-app'
import { ref } from 'vue'
import { useAuthStore } from '../../stores/auth'
import { getPlatformName, getServerBaseUrl, setServerBaseUrl } from '../../utils/env'
import { http } from '../../utils/request'

const auth = useAuthStore()
const platformName = getPlatformName()
const serverUrl = ref(getServerBaseUrl())
const sessions = ref<any[]>([])

onShow(async () => {
  try {
    sessions.value = await http.get('/api/auth/sessions')
  } catch { /* ignore */ }
})

async function saveAndTest() {
  setServerBaseUrl(serverUrl.value)
  try {
    const h = await http.get('/api/health')
    uni.showToast({ title: h?.ok ? '后端连通正常 ✓' : '连通成功', icon: 'success' })
  } catch (e: any) {
    uni.showToast({ title: e.message || '连接失败', icon: 'none' })
  }
}

function onLogoutAll() {
  uni.showModal({
    title: '确认操作',
    content: '确定下线所有已登录设备吗？',
    success: (r) => { if (r.confirm) auth.logoutAll() },
  })
}

function onLogout() {
  auth.logout()
}
</script>

<style scoped lang="scss">
.page-wrap {
  padding: 24rpx;
}
.profile-card {
  display: flex;
  align-items: center;
  gap: 20rpx;
}
.avatar {
  width: 96rpx;
  height: 96rpx;
  border-radius: 50%;
  background: linear-gradient(135deg, #6d5ef5, #7c3aed);
  color: #ffffff;
  font-size: 40rpx;
  font-weight: 700;
  display: flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}
.p-info {
  flex: 1;
  min-width: 0;
}
.p-name {
  font-size: 32rpx;
  font-weight: 700;
  margin-bottom: 4rpx;
}
.sec-title {
  font-size: 29rpx;
  font-weight: 700;
  margin-bottom: 10rpx;
}
.tip {
  margin-bottom: 16rpx;
  line-height: 1.45;
}
.inp {
  height: 78rpx;
  background: #f5f6fc;
  border: 1rpx solid #e0e2f2;
  border-radius: 16rpx;
  padding: 0 22rpx;
  margin-bottom: 18rpx;
  font-size: 26rpx;
}
.sess-row {
  display: flex;
  justify-content: space-between;
  padding: 12rpx 0;
  border-bottom: 1rpx solid #f1f2f9;
  font-size: 24rpx;
}
.btn-row {
  display: flex;
  gap: 16rpx;
  margin-top: 18rpx;
}
.flex1 {
  flex: 1;
}
.btn-danger {
  background: #fee2e2;
  color: #dc2626;
  border-radius: 16rpx;
  font-size: 26rpx;
  font-weight: 600;
  height: 70rpx;
  line-height: 70rpx;
  border: none;
}
</style>
