<template>
  <view class="cs-wrap">
    <!-- Top LLM Status & Quick Seed -->
    <view class="top-bar">
      <view class="llm-pill">
        <text>{{ llmInfo.llm_available ? `🤖 ${llmInfo.default_model_name}` : '知识库检索模式' }}</text>
      </view>
      <view class="seed-btn" @tap="seedDemoKb">{{ seeding ? '加载中…' : '一键加载示例商品库' }}</view>
    </view>

    <!-- Chat Thread -->
    <scroll-view scroll-y class="msg-scroll" :scroll-into-view="scrollAnchor">
      <view v-if="messages.length === 0" class="card empty-box">
        <view class="empty-title">全渠道多模态智能客服已就绪</view>
        <view class="muted">点击下方场景词（如「产品多少钱？发下价格图」），客服将先由大模型解答价格详情，再自动发出价格海报图或教学视频！</view>
      </view>

      <view v-for="m in messages" :key="m.id" :class="['msg-row', m.role === 'customer' ? 'row-right' : 'row-left']">
        <!-- Media Bubble -->
        <view v-if="m.role !== 'customer' && m.media_urls?.length" class="media-bubble">
          <view class="muted media-cap">{{ m.content }}</view>
          <view v-for="(mc, idx) in m.media_urls" :key="idx">
            <video v-if="mc.type === 'video'" :src="mediaUrl(mc.url)" controls class="cs-video" />
            <image v-else :src="mediaUrl(mc.url)" mode="widthFix" class="cs-img" @tap="previewImg(mediaUrl(mc.url))" />
          </view>
        </view>

        <!-- Text Bubble -->
        <view v-else :class="['bubble', m.role === 'customer' ? 'bubble-user' : 'bubble-bot']">
          <view v-if="m.role !== 'customer'" class="bot-meta">
            <text class="badge">{{ m.llm_model ? `${m.llm_model}` : '智能客服' }}</text>
            <text v-if="m.handoff_triggered" class="badge badge-warn">已转人工</text>
          </view>
          <view class="bubble-txt">{{ m.content }}</view>
          <view v-if="m.role !== 'customer'" class="bot-foot">
            置信度 {{ Math.round((m.confidence || 0) * 100) }}%
            <text v-if="m.citations?.length"> · 引用《{{ m.citations[0].doc_title }}》</text>
          </view>
        </view>
      </view>
      <view id="cs-bottom" style="height: 20rpx;" />
    </scroll-view>

    <!-- Quick Chips + Composer -->
    <view class="composer">
      <scroll-view scroll-x class="chips-scroll">
        <view class="chips-row">
          <view v-for="qp in quickPrompts" :key="qp.label" class="q-chip" @tap="sendMessage(qp.text)">
            {{ qp.label }}
          </view>
        </view>
      </scroll-view>
      <view class="inp-row">
        <button class="upload-btn" @tap="chooseImage">+</button>
        <input v-model="input" class="chat-inp" placeholder="输入客户问题，或点 + 传图…" @confirm="sendMessage()" />
        <button class="btn-primary send-btn" :disabled="sending" @tap="sendMessage()">
          {{ sending ? '…' : '发送' }}
        </button>
      </view>
    </view>
  </view>
</template>

<script setup lang="ts">
import { onShow } from '@dcloudio/uni-app'
import { nextTick, ref } from 'vue'
import { buildMediaUrl } from '../../utils/env'
import { getAccessToken, http, uploadFileToApi } from '../../utils/request'

const llmInfo = ref<any>({})
const convId = ref<number | null>(null)
const messages = ref<any[]>([])
const input = ref('')
const sending = ref(false)
const seeding = ref(false)
const pendingMedia = ref<string[]>([])
const scrollAnchor = ref('')

const quickPrompts = [
  { label: '你好', text: '你好' },
  { label: '产品多少钱？发下价格图', text: '产品多少钱？请把套餐价格表图片发我看下' },
  { label: '导出剪映草稿视频教程', text: '有导出剪映草稿的操作教程视频吗？' },
  { label: '投诉转人工', text: '我要投诉并申请退款，请转人工客服' },
]

function mediaUrl(p: string) {
  return buildMediaUrl(p, getAccessToken())
}

function previewImg(url: string) {
  uni.previewImage({ urls: [url], current: url })
}

async function initPage() {
  try {
    const [lm, convs] = await Promise.all([
      http.get('/api/cs/llm-models'),
      http.get('/api/cs/conversations'),
    ])
    llmInfo.value = lm || {}
    const list = convs?.items || []
    if (list.length && !convId.value) {
      convId.value = list[0].id
      await loadMessages()
    }
  } catch (e: any) {
    uni.showToast({ title: e.message || '加载失败', icon: 'none' })
  }
}

async function loadMessages() {
  if (!convId.value) return
  const res = await http.get(`/api/cs/conversations/${convId.value}/messages`)
  messages.value = res?.items || []
  await nextTick()
  scrollAnchor.value = 'cs-bottom'
}

onShow(() => { initPage() })

async function seedDemoKb() {
  if (seeding.value) return
  seeding.value = true
  try {
    const res = await http.post('/api/cs/seed-demo-kb', {})
    uni.showToast({ title: `已加载「${res.name}」`, icon: 'success' })
  } catch (e: any) {
    uni.showToast({ title: e.message || '加载失败', icon: 'none' })
  } finally {
    seeding.value = false
  }
}

function chooseImage() {
  uni.chooseImage({
    count: 1,
    success: async (res) => {
      const filePath = res.tempFilePaths?.[0]
      if (!filePath) return
      try {
        const up = await uploadFileToApi('/api/cs/upload-media', filePath)
        if (up?.url) {
          pendingMedia.value = [up.url]
          uni.showToast({ title: '图片已附带，点发送提问', icon: 'success' })
        }
      } catch (e: any) {
        uni.showToast({ title: e.message || '上传失败', icon: 'none' })
      }
    },
  })
}

async function sendMessage(preset?: string) {
  const txt = (preset ?? input.value).trim()
  if ((!txt && pendingMedia.value.length === 0) || sending.value) return
  sending.value = true
  try {
    const res = await http.post('/api/cs/chat', {
      message: txt,
      conversation_id: convId.value,
      platform: 'web_sandbox',
      attachment_urls: pendingMedia.value,
      use_llm: true,
    })
    if (!preset) input.value = ''
    pendingMedia.value = []
    convId.value = res.conversation_id
    await loadMessages()
  } catch (e: any) {
    uni.showToast({ title: e.message || '发送失败', icon: 'none' })
  } finally {
    sending.value = false
  }
}
</script>

<style scoped lang="scss">
.cs-wrap {
  display: flex;
  flex-direction: column;
  height: 100vh;
}
.top-bar {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 16rpx 24rpx;
  background: #ffffff;
  border-bottom: 1rpx solid #e9eaf6;
  gap: 12rpx;
}
.llm-pill {
  font-size: 22rpx;
  color: #15803d;
  background: #dcfce7;
  padding: 8rpx 16rpx;
  border-radius: 999rpx;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  flex: 1;
}
.seed-btn {
  font-size: 22rpx;
  color: #6d5ef5;
  background: #f0eeff;
  padding: 8rpx 18rpx;
  border-radius: 999rpx;
  font-weight: 600;
  white-space: nowrap;
}
.msg-scroll {
  flex: 1;
  padding: 20rpx 24rpx;
  box-sizing: border-box;
}
.empty-box {
  text-align: center;
  padding: 40rpx 28rpx;
}
.empty-title {
  font-size: 30rpx;
  font-weight: 700;
  margin-bottom: 12rpx;
}
.msg-row {
  display: flex;
  margin-bottom: 20rpx;
}
.row-right {
  justify-content: flex-end;
}
.row-left {
  justify-content: flex-start;
}
.bubble {
  max-width: 82%;
  padding: 20rpx 24rpx;
  border-radius: 22rpx;
  font-size: 27rpx;
  line-height: 1.5;
}
.bubble-user {
  background: #6d5ef5;
  color: #ffffff;
  border-bottom-right-radius: 6rpx;
}
.bubble-bot {
  background: #ffffff;
  border: 1rpx solid #e9eaf6;
  border-bottom-left-radius: 6rpx;
}
.bot-meta {
  display: flex;
  gap: 10rpx;
  margin-bottom: 10rpx;
}
.bubble-txt {
  white-space: pre-wrap;
}
.bot-foot {
  margin-top: 10rpx;
  padding-top: 8rpx;
  border-top: 1rpx solid #f1f2f9;
  font-size: 21rpx;
  color: #6c708c;
}
.media-bubble {
  max-width: 78%;
  background: #ffffff;
  border: 1rpx solid #e9eaf6;
  border-radius: 20rpx;
  padding: 16rpx;
}
.media-cap {
  margin-bottom: 10rpx;
}
.cs-img {
  width: 440rpx;
  border-radius: 14rpx;
}
.cs-video {
  width: 440rpx;
  height: 280rpx;
  border-radius: 14rpx;
}
.composer {
  background: #ffffff;
  border-top: 1rpx solid #e9eaf6;
  padding: 14rpx 20rpx calc(14rpx + env(safe-area-inset-bottom));
}
.chips-scroll {
  white-space: nowrap;
  margin-bottom: 12rpx;
}
.chips-row {
  display: inline-flex;
  gap: 12rpx;
}
.q-chip {
  font-size: 22rpx;
  padding: 8rpx 18rpx;
  border-radius: 999rpx;
  background: #f5f6fc;
  border: 1rpx solid #e0e2f2;
  color: #16182e;
}
.inp-row {
  display: flex;
  gap: 12rpx;
  align-items: center;
}
.upload-btn {
  width: 72rpx;
  height: 72rpx;
  line-height: 72rpx;
  padding: 0;
  border-radius: 16rpx;
  background: #f5f6fc;
  color: #16182e;
  font-size: 36rpx;
}
.chat-inp {
  flex: 1;
  height: 72rpx;
  background: #f5f6fc;
  border-radius: 16rpx;
  padding: 0 20rpx;
  font-size: 26rpx;
}
.send-btn {
  width: 130rpx;
  height: 72rpx;
  line-height: 72rpx;
  font-size: 26rpx;
}
</style>
