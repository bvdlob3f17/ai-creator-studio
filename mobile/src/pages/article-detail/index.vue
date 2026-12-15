<template>
  <view class="page-wrap">
    <view v-if="loading" class="card muted center-tip">正在加载作品详情…</view>
    <view v-else-if="article">
      <view v-if="slides.length" class="card">
        <view class="sec-title">图文卡片预览（{{ slides.length }} 张 · 点击放大）</view>
        <swiper class="slide-swiper" indicator-dots circular>
          <swiper-item v-for="s in slides" :key="s.id">
            <image :src="mediaUrl(s.url)" mode="aspectFit" class="slide-img" @tap="previewSlide(mediaUrl(s.url))" />
          </swiper-item>
        </swiper>
      </view>

      <view class="card">
        <view class="art-title">{{ article.title || '未命名作品' }}</view>
        <view class="tags" v-if="article.hashtags?.length">
          <text v-for="t in article.hashtags" :key="t" class="tag">#{{ t }}</text>
        </view>
        <view class="art-body">{{ article.body || '暂无正文内容' }}</view>
      </view>

      <button class="btn-primary" @tap="copyFull">一键复制标题与正文（发小红书）</button>
    </view>
  </view>
</template>

<script setup lang="ts">
import { onLoad } from '@dcloudio/uni-app'
import { ref } from 'vue'
import { buildMediaUrl } from '../../utils/env'
import { getAccessToken, http } from '../../utils/request'

const loading = ref(true)
const article = ref<any>(null)
const slides = ref<any[]>([])

function mediaUrl(p: string) {
  return buildMediaUrl(p, getAccessToken())
}

function previewSlide(cur: string) {
  const urls = slides.value.map((s) => mediaUrl(s.url))
  uni.previewImage({ urls, current: cur })
}

function copyFull() {
  if (!article.value) return
  const tags = (article.value.hashtags || []).map((t: string) => `#${t}`).join(' ')
  const full = `${article.value.title}\n\n${article.value.body}\n\n${tags}`.trim()
  uni.setClipboardData({ data: full })
}

onLoad(async (opts: any) => {
  const id = opts?.id
  if (!id) {
    loading.value = false
    return
  }
  try {
    const [art, vis] = await Promise.all([
      http.get(`/api/articles/${id}`),
      http.get(`/api/visuals/articles/${id}`),
    ])
    article.value = art
    slides.value = Array.isArray(vis) ? vis : []
  } catch (e: any) {
    uni.showToast({ title: e.message || '加载失败', icon: 'none' })
  } finally {
    loading.value = false
  }
})
</script>

<style scoped lang="scss">
.page-wrap {
  padding: 24rpx;
}
.center-tip {
  text-align: center;
  padding: 40rpx;
}
.sec-title {
  font-size: 28rpx;
  font-weight: 600;
  margin-bottom: 14rpx;
}
.slide-swiper {
  height: 620rpx;
  background: #f5f6fc;
  border-radius: 16rpx;
}
.slide-img {
  width: 100%;
  height: 100%;
}
.art-title {
  font-size: 34rpx;
  font-weight: 700;
  margin-bottom: 14rpx;
  line-height: 1.4;
}
.tags {
  display: flex;
  flex-wrap: wrap;
  gap: 10rpx;
  margin-bottom: 16rpx;
}
.tag {
  font-size: 22rpx;
  color: #6d5ef5;
  background: #f0eeff;
  padding: 4rpx 14rpx;
  border-radius: 999rpx;
}
.art-body {
  font-size: 27rpx;
  line-height: 1.65;
  white-space: pre-wrap;
  color: #252842;
}
</style>
