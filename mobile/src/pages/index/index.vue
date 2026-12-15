<template>
  <view class="page-wrap">
    <view class="hero-card">
      <view class="hero-top">
        <view>
          <view class="greet">你好，{{ auth.user?.display_name || auth.user?.username || 'AI 创作者' }}</view>
          <view class="sub-line">AI Creator Studio · {{ platformName }}</view>
        </view>
        <view class="pill">{{ overview?.running_workflows?.length ? `${overview.running_workflows.length} 任务运行中` : '工作台就绪' }}</view>
      </view>
    </view>

    <view class="kpi-grid">
      <view class="kpi-item">
        <view class="kpi-num">{{ overview?.intelligence_today ?? 0 }}</view>
        <view class="kpi-lbl">今日采集情报</view>
      </view>
      <view class="kpi-item">
        <view class="kpi-num">{{ overview?.topics_today ?? 0 }}</view>
        <view class="kpi-lbl">今日热点选题</view>
      </view>
      <view class="kpi-item">
        <view class="kpi-num">{{ overview?.articles_total ?? 0 }}</view>
        <view class="kpi-lbl">累计创作作品</view>
      </view>
      <view class="kpi-item">
        <view class="kpi-num">{{ overview?.published_total ?? 0 }}</view>
        <view class="kpi-lbl">已发布作品</view>
      </view>
    </view>

    <view class="card">
      <view class="sec-title">多端快捷入口</view>
      <view class="quick-grid">
        <view class="quick-btn" @tap="goTab('/pages/intelligence/index')">
          <view class="q-title">情报与RAG</view>
          <view class="muted">AI情报 / 爆款 / 知识库</view>
        </view>
        <view class="quick-btn" @tap="goTab('/pages/create/index')">
          <view class="q-title">AI 智能创作</view>
          <view class="muted">作品 / 智能体 / MCP</view>
        </view>
        <view class="quick-btn" @tap="goTab('/pages/service/index')">
          <view class="q-title">多模态客服</view>
          <view class="muted">图文视频 RAG 回复</view>
        </view>
        <view class="quick-btn" @tap="goTab('/pages/mine/index')">
          <view class="q-title">多端与账号</view>
          <view class="muted">后端配置 / 会话安全</view>
        </view>
      </view>
    </view>

    <view class="card">
      <view class="sec-header">
        <text class="sec-title">近期创作作品</text>
        <text class="link" @tap="goTab('/pages/create/index')">查看全部 ›</text>
      </view>
      <view v-if="articles.length === 0" class="empty-txt">暂无作品，前往「创作」Tab 快速新建或运行智能体剧本</view>
      <view
        v-for="a in articles"
        :key="a.id"
        class="art-row"
        @tap="openArticle(a.id)"
      >
        <view class="art-main">
          <view class="art-title">{{ a.title || '未命名草稿' }}</view>
          <view class="muted">{{ a.style }} · {{ a.word_count || 0 }} 字</view>
        </view>
        <view class="badge">{{ a.status }}</view>
      </view>
    </view>
  </view>
</template>

<script setup lang="ts">
import { onShow, onPullDownRefresh } from '@dcloudio/uni-app'
import { ref } from 'vue'
import { useAuthStore } from '../../stores/auth'
import { getPlatformName } from '../../utils/env'
import { http } from '../../utils/request'

const auth = useAuthStore()
const platformName = getPlatformName()
const overview = ref<any>({})
const articles = ref<any[]>([])

async function loadData() {
  try {
    const st = await auth.checkStatus()
    if (st?.enabled && !st?.authenticated) {
      uni.reLaunch({ url: '/pages/login/index' })
      return
    }
    const [ov, arts] = await Promise.all([
      http.get('/api/dashboard/overview'),
      http.get('/api/articles?limit=5'),
    ])
    overview.value = ov || {}
    articles.value = Array.isArray(arts) ? arts.slice(0, 5) : (arts?.items || []).slice(0, 5)
  } catch (e: any) {
    uni.showToast({ title: e.message || '加载失败', icon: 'none' })
  } finally {
    uni.stopPullDownRefresh()
  }
}

onShow(() => { loadData() })
onPullDownRefresh(() => { loadData() })

function goTab(url: string) {
  uni.switchTab({ url })
}

function openArticle(id: number) {
  uni.navigateTo({ url: `/pages/article-detail/index?id=${id}` })
}
</script>

<style scoped lang="scss">
.page-wrap {
  padding: 24rpx;
}
.hero-card {
  background: linear-gradient(135deg, #6d5ef5, #4f46e5);
  color: #ffffff;
  border-radius: 26rpx;
  padding: 30rpx;
  margin-bottom: 22rpx;
}
.hero-top {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 16rpx;
}
.greet {
  font-size: 36rpx;
  font-weight: 700;
}
.sub-line {
  font-size: 24rpx;
  opacity: 0.85;
  margin-top: 8rpx;
}
.pill {
  background: rgba(255, 255, 255, 0.2);
  padding: 8rpx 18rpx;
  border-radius: 999rpx;
  font-size: 22rpx;
  white-space: nowrap;
}
.kpi-grid {
  display: grid;
  grid-template-columns: repeat(2, 1fr);
  gap: 16rpx;
  margin-bottom: 22rpx;
}
.kpi-item {
  background: #ffffff;
  border-radius: 20rpx;
  padding: 22rpx;
  border: 1rpx solid #e9eaf6;
}
.kpi-num {
  font-size: 40rpx;
  font-weight: 700;
  color: #6d5ef5;
}
.kpi-lbl {
  font-size: 24rpx;
  color: #6c708c;
  margin-top: 4rpx;
}
.sec-title {
  font-size: 30rpx;
  font-weight: 700;
  margin-bottom: 16rpx;
}
.sec-header {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 12rpx;
}
.link {
  color: #6d5ef5;
  font-size: 24rpx;
}
.quick-grid {
  display: grid;
  grid-template-columns: repeat(2, 1fr);
  gap: 16rpx;
}
.quick-btn {
  background: #f5f6fc;
  border-radius: 18rpx;
  padding: 20rpx;
  border: 1rpx solid #e9eaf6;
}
.q-title {
  font-size: 28rpx;
  font-weight: 600;
  margin-bottom: 6rpx;
}
.art-row {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 18rpx 0;
  border-bottom: 1rpx solid #f1f2f9;
}
.art-row:last-child {
  border-bottom: none;
}
.art-main {
  flex: 1;
  min-width: 0;
  padding-right: 16rpx;
}
.art-title {
  font-size: 28rpx;
  font-weight: 600;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.empty-txt {
  text-align: center;
  padding: 36rpx 0;
  color: #6c708c;
  font-size: 24rpx;
}
</style>
