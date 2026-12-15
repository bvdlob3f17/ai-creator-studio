<template>
  <view class="page-wrap">
    <view class="seg">
      <view :class="['seg-item', tab === 'articles' ? 'seg-active' : '']" @tap="switchTab('articles')">作品草稿</view>
      <view :class="['seg-item', tab === 'agent' ? 'seg-active' : '']" @tap="switchTab('agent')">AI 智能体</view>
      <view :class="['seg-item', tab === 'tools' ? 'seg-active' : '']" @tap="switchTab('tools')">MCP 工具库</view>
    </view>

    <!-- Articles & Quick Draft -->
    <view v-if="tab === 'articles'">
      <view class="card quick-create">
        <input v-model="newTitle" class="inp" placeholder="输入作品标题快速新建草稿…" />
        <button class="btn-primary create-btn" :disabled="busy" @tap="createDraft">新建作品</button>
      </view>
      <view v-for="a in articles" :key="a.id" class="card" @tap="openArticle(a.id)">
        <view class="row-top">
          <text class="badge">{{ a.style || '图文' }}</text>
          <text class="badge badge-ok">{{ a.status }}</text>
        </view>
        <view class="row-title">{{ a.title || '未命名作品' }}</view>
        <view class="muted">{{ (a.body || '').slice(0, 90) || '点击进入查看详情与配图…' }}</view>
      </view>
    </view>

    <!-- AI Agent Mobile Console -->
    <view v-else-if="tab === 'agent'">
      <view class="card">
        <view class="row-top">
          <text class="sec-sub">AI 智能体（HTTP / CLI）</text>
          <text class="badge" @tap="newAgentSession">+ 新建会话</text>
        </view>
        <view class="chips">
          <view class="chip" @tap="runAgentPrompt('请结合今天的高价值 AI 情报，写一篇去 AI 味的小红书种草文案（含标题和话题）。')">
            生成小红书种草文案
          </view>
          <view class="chip" @tap="runAgentPrompt('帮我策划 3 个爆款 AI 工具选题与封面主标题。')">
            爆款选题头脑风暴
          </view>
        </view>
        <textarea v-model="agentPrompt" class="ta" placeholder="输入指令让 AI 智能体帮你创作或策划…" />
        <button class="btn-primary" :disabled="agentBusy || !agentPrompt.trim()" @tap="runAgentPrompt()">
          {{ agentBusy ? '智能体执行中…' : '发送给 AI 智能体' }}
        </button>
      </view>

      <view v-for="m in agentMsgs" :key="m.id" class="card">
        <view class="row-top">
          <text :class="['badge', m.role === 'user' ? '' : 'badge-ok']">{{ m.role === 'user' ? '我的指令' : `智能体 (${m.engine})` }}</text>
          <text v-if="m.duration_ms" class="muted">{{ (m.duration_ms / 1000).toFixed(1) }}s</text>
        </view>
        <view class="msg-body">{{ m.content || '…' }}</view>
      </view>
    </view>

    <!-- MCP / Skills Hub -->
    <view v-else>
      <view v-for="t in tools" :key="t.id" class="card">
        <view class="row-top">
          <text class="row-title">{{ t.name }}</text>
          <text :class="['badge', t.enabled ? 'badge-ok' : '']">{{ t.ext_type }} · {{ t.enabled ? '已启用' : '已停用' }}</text>
        </view>
        <view class="muted desc">{{ t.description }}</view>
        <view class="tool-actions">
          <button class="btn-soft sm-btn" @tap="toggleTool(t)">{{ t.enabled ? '停用' : '启用' }}</button>
          <button class="btn-soft sm-btn" @tap="testTool(t.id)">连通测试</button>
        </view>
      </view>
    </view>
  </view>
</template>

<script setup lang="ts">
import { onShow, onPullDownRefresh } from '@dcloudio/uni-app'
import { ref } from 'vue'
import { http } from '../../utils/request'

const tab = ref<'articles' | 'agent' | 'tools'>('articles')
const busy = ref(false)
const newTitle = ref('')
const articles = ref<any[]>([])

const activeSid = ref<number | null>(null)
const agentPrompt = ref('')
const agentBusy = ref(false)
const agentMsgs = ref<any[]>([])

const tools = ref<any[]>([])

function switchTab(next: 'articles' | 'agent' | 'tools') {
  tab.value = next
  loadTab()
}

async function loadTab() {
  try {
    if (tab.value === 'articles') {
      const res = await http.get('/api/articles?limit=20')
      articles.value = Array.isArray(res) ? res : (res?.items || [])
    } else if (tab.value === 'agent') {
      const sess = await http.get('/api/agent/sessions')
      if (sess?.length) {
        activeSid.value = activeSid.value || sess[0].id
        const det = await http.get(`/api/agent/sessions/${activeSid.value}`)
        agentMsgs.value = det?.messages || []
      }
    } else {
      const res = await http.get('/api/tools')
      tools.value = res?.items || []
    }
  } catch (e: any) {
    uni.showToast({ title: e.message || '加载失败', icon: 'none' })
  } finally {
    uni.stopPullDownRefresh()
  }
}

onShow(() => { loadTab() })
onPullDownRefresh(() => { loadTab() })

async function createDraft() {
  if (!newTitle.value.trim()) {
    uni.showToast({ title: '请输入标题', icon: 'none' })
    return
  }
  busy.value = true
  try {
    const a = await http.post('/api/articles', { title: newTitle.value.trim() })
    newTitle.value = ''
    uni.navigateTo({ url: `/pages/article-detail/index?id=${a.id}` })
  } catch (e: any) {
    uni.showToast({ title: e.message || '创建失败', icon: 'none' })
  } finally {
    busy.value = false
  }
}

function openArticle(id: number) {
  uni.navigateTo({ url: `/pages/article-detail/index?id=${id}` })
}

async function newAgentSession() {
  const s = await http.post('/api/agent/sessions', { title: '移动端 Agent 任务', engine: 'http_llm' })
  activeSid.value = s.id
  agentMsgs.value = []
  uni.showToast({ title: '已新建会话', icon: 'success' })
}

async function runAgentPrompt(preset?: string) {
  const q = (preset || agentPrompt.value).trim()
  if (!q || agentBusy.value) return
  agentBusy.value = true
  if (!preset) agentPrompt.value = ''
  try {
    if (!activeSid.value) {
      const s = await http.post('/api/agent/sessions', { title: q.slice(0, 20), engine: 'http_llm' })
      activeSid.value = s.id
    }
    await http.post(`/api/agent/sessions/${activeSid.value}/chat`, { prompt: q, include_intel: true })
    const det = await http.get(`/api/agent/sessions/${activeSid.value}`)
    agentMsgs.value = det?.messages || []
  } catch (e: any) {
    uni.showToast({ title: e.message || '执行失败', icon: 'none' })
  } finally {
    agentBusy.value = false
  }
}

async function toggleTool(t: any) {
  await http.patch(`/api/tools/${t.id}`, { enabled: !t.enabled })
  loadTab()
}

async function testTool(id: number) {
  const r = await http.post(`/api/tools/${id}/test`, {})
  uni.showToast({ title: r.message || '测试完成', icon: r.ok ? 'success' : 'none' })
}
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
.quick-create {
  display: flex;
  gap: 12rpx;
  align-items: center;
}
.inp {
  flex: 1;
  height: 76rpx;
  background: #f5f6fc;
  border-radius: 14rpx;
  padding: 0 20rpx;
  font-size: 26rpx;
}
.create-btn {
  width: 170rpx;
  height: 76rpx;
  line-height: 76rpx;
  font-size: 26rpx;
}
.row-top {
  display: flex;
  justify-content: space-between;
  align-items: center;
  margin-bottom: 10rpx;
}
.row-title {
  font-size: 29rpx;
  font-weight: 600;
  margin-bottom: 6rpx;
}
.sec-sub {
  font-size: 28rpx;
  font-weight: 600;
}
.chips {
  display: flex;
  flex-wrap: wrap;
  gap: 12rpx;
  margin: 12rpx 0;
}
.chip {
  font-size: 22rpx;
  padding: 8rpx 18rpx;
  border-radius: 999rpx;
  background: #f0eeff;
  color: #6d5ef5;
}
.ta {
  width: 100%;
  height: 150rpx;
  background: #f5f6fc;
  border-radius: 14rpx;
  padding: 16rpx;
  box-sizing: border-box;
  margin-bottom: 16rpx;
  font-size: 26rpx;
}
.msg-body {
  font-size: 26rpx;
  line-height: 1.6;
  white-space: pre-wrap;
}
.desc {
  margin-bottom: 14rpx;
  line-height: 1.4;
}
.tool-actions {
  display: flex;
  gap: 14rpx;
}
.sm-btn {
  flex: 1;
  height: 64rpx;
  line-height: 64rpx;
  font-size: 24rpx;
}
</style>
