<template>
  <view class="page-wrap">
    <view class="seg">
      <view :class="['seg-item', tab === 'intel' ? 'seg-active' : '']" @tap="switchTab('intel')">全球 AI 情报</view>
      <view :class="['seg-item', tab === 'viral' ? 'seg-active' : '']" @tap="switchTab('viral')">爆款拆解</view>
      <view :class="['seg-item', tab === 'rag' ? 'seg-active' : '']" @tap="switchTab('rag')">知识库 RAG</view>
    </view>

    <view class="search-bar">
      <input v-model="query" class="search-inp" :placeholder="tab === 'rag' ? '输入问题测试知识库 RAG 检索…' : '搜索关键词…'" @confirm="loadTab" />
      <button class="btn-soft search-btn" @tap="loadTab">搜索</button>
    </view>

    <view v-if="loading" class="muted center-tip">正在加载数据…</view>

    <!-- Global AI Intelligence -->
    <view v-else-if="tab === 'intel'">
      <view v-if="intelList.length === 0" class="card muted center-tip">暂无匹配情报</view>
      <view v-for="it in intelList" :key="it.id" class="card item-card">
        <view class="item-top">
          <text class="badge">{{ it.category || 'AI' }}</text>
          <text class="muted">{{ it.source_name }} · 重要度 {{ Math.round((it.importance || 0) * 100) }}</text>
        </view>
        <view class="item-title">{{ it.title_zh || it.title }}</view>
        <view class="item-desc">{{ it.summary_zh || it.summary || '' }}</view>
      </view>
    </view>

    <!-- Viral Cases -->
    <view v-else-if="tab === 'viral'">
      <view v-if="viralList.length === 0" class="card muted center-tip">暂无爆款拆解案例</view>
      <view v-for="vc in viralList" :key="vc.id" class="card item-card">
        <view class="item-top">
          <text class="badge badge-ok">{{ vc.analysis?.credibility_tag || vc.platform || '爆款' }}</text>
          <text class="muted">赞 {{ vc.likes || 0 }} · 藏 {{ vc.favorites || 0 }}</text>
        </view>
        <view class="item-title">{{ vc.title }}</view>
        <view class="item-desc" v-if="vc.analysis?.monetization">变现方式：{{ vc.analysis.monetization }}</view>
        <view class="item-desc" v-if="vc.analysis?.what_they_did">{{ vc.analysis.what_they_did }}</view>
      </view>
    </view>

    <!-- Knowledge Base RAG -->
    <view v-else>
      <view class="card">
        <view class="sec-sub">已建知识库（{{ kbList.length }}）</view>
        <view v-for="kb in kbList" :key="kb.id" class="kb-row">
          <text class="kb-name">{{ kb.name }}</text>
          <text class="muted">{{ kb.doc_count }} 文档 · {{ kb.chunk_count }} 分块</text>
        </view>
      </view>

      <view v-if="ragHits.length === 0" class="card muted center-tip">输入问题并点击搜索，即可体验多模态知识库 RAG 召回</view>
      <view v-for="(h, idx) in ragHits" :key="h.chunk_id" class="card item-card">
        <view class="item-top">
          <text class="badge">Top {{ idx + 1 }} · {{ h.modality }}</text>
          <text class="muted">置信度 {{ (h.score * 100).toFixed(1) }}%</text>
        </view>
        <view class="item-title">《{{ h.doc_title }}》</view>
        <view class="item-desc">{{ h.content }}</view>
        <image v-if="h.media_url && h.modality === 'image'" :src="mediaUrl(h.media_url)" mode="aspectFit" class="rag-img" />
      </view>
    </view>
  </view>
</template>

<script setup lang="ts">
import { onShow, onPullDownRefresh } from '@dcloudio/uni-app'
import { ref } from 'vue'
import { buildMediaUrl } from '../../utils/env'
import { getAccessToken, http } from '../../utils/request'

const tab = ref<'intel' | 'viral' | 'rag'>('intel')
const query = ref('')
const loading = ref(false)
const intelList = ref<any[]>([])
const viralList = ref<any[]>([])
const kbList = ref<any[]>([])
const ragHits = ref<any[]>([])

function mediaUrl(p: string) {
  return buildMediaUrl(p, getAccessToken())
}

function switchTab(next: 'intel' | 'viral' | 'rag') {
  tab.value = next
  loadTab()
}

async function loadTab() {
  loading.value = true
  try {
    if (tab.value === 'intel') {
      const q = query.value.trim() ? `&q=${encodeURIComponent(query.value.trim())}` : ''
      const res = await http.get(`/api/intelligence?limit=20${q}`)
      intelList.value = Array.isArray(res) ? res : (res?.items || [])
    } else if (tab.value === 'viral') {
      const res = await http.get('/api/viral/cases?limit=20')
      const rows = Array.isArray(res) ? res : (res?.items || [])
      const q = query.value.trim().toLowerCase()
      viralList.value = q ? rows.filter((x: any) => JSON.stringify(x).toLowerCase().includes(q)) : rows
    } else {
      const kbs = await http.get('/api/knowledge/bases')
      kbList.value = (kbs?.items || []).filter((k: any) => k.name !== '__CS_MULTIMODAL_EVAL_BENCHMARK__')
      if (query.value.trim()) {
        const sr = await http.post('/api/knowledge/search', { query: query.value.trim(), top_k: 5 })
        ragHits.value = sr?.items || []
      }
    }
  } catch (e: any) {
    uni.showToast({ title: e.message || '加载失败', icon: 'none' })
  } finally {
    loading.value = false
    uni.stopPullDownRefresh()
  }
}

onShow(() => { loadTab() })
onPullDownRefresh(() => { loadTab() })
</script>

<style scoped lang="scss">
.page-wrap {
  padding: 20rpx 24rpx;
}
.seg {
  display: flex;
  background: #e9eaf6;
  border-radius: 18rpx;
  padding: 6rpx;
  margin-bottom: 18rpx;
}
.seg-item {
  flex: 1;
  text-align: center;
  padding: 14rpx 0;
  border-radius: 14rpx;
  font-size: 25rpx;
  color: #6c708c;
}
.seg-active {
  background: #ffffff;
  color: #6d5ef5;
  font-weight: 600;
}
.search-bar {
  display: flex;
  gap: 12rpx;
  margin-bottom: 20rpx;
}
.search-inp {
  flex: 1;
  height: 70rpx;
  background: #ffffff;
  border-radius: 16rpx;
  padding: 0 22rpx;
  border: 1rpx solid #e9eaf6;
  font-size: 26rpx;
}
.search-btn {
  width: 130rpx;
}
.center-tip {
  text-align: center;
  padding: 40rpx 20rpx;
}
.item-top {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 10rpx;
}
.item-title {
  font-size: 29rpx;
  font-weight: 600;
  margin-bottom: 8rpx;
  line-height: 1.4;
}
.item-desc {
  font-size: 24rpx;
  color: #555975;
  line-height: 1.5;
}
.sec-sub {
  font-size: 26rpx;
  font-weight: 600;
  margin-bottom: 12rpx;
}
.kb-row {
  display: flex;
  justify-content: space-between;
  padding: 10rpx 0;
  border-bottom: 1rpx solid #f1f2f9;
}
.kb-row:last-child {
  border-bottom: none;
}
.kb-name {
  font-size: 26rpx;
  font-weight: 500;
}
.rag-img {
  width: 100%;
  height: 280rpx;
  margin-top: 12rpx;
  border-radius: 14rpx;
  background: #fafbff;
}
</style>
