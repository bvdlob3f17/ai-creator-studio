<script setup lang="ts">
import { onLaunch } from '@dcloudio/uni-app'
import { useAuthStore } from './stores/auth'

onLaunch(() => {
  const auth = useAuthStore()
  auth.hydrate()
})
</script>

<style lang="scss">
page {
  background-color: #f5f6fc;
  color: #16182e;
  font-family: -apple-system, BlinkMacSystemFont, 'PingFang SC', 'Microsoft YaHei', sans-serif;
  font-size: 28rpx;
  box-sizing: border-box;
}

.card {
  background: #ffffff;
  border-radius: 24rpx;
  padding: 24rpx;
  margin-bottom: 20rpx;
  border: 1rpx solid #e9eaf6;
  box-shadow: 0 6rpx 20rpx rgba(22, 24, 46, 0.04);
}

.btn-primary {
  background: linear-gradient(135deg, #6d5ef5, #7c3aed);
  color: #ffffff;
  border-radius: 18rpx;
  font-size: 28rpx;
  font-weight: 600;
  border: none;
  padding: 0 28rpx;
  height: 80rpx;
  line-height: 80rpx;
  text-align: center;
}

.btn-soft {
  background: #f0eeff;
  color: #6d5ef5;
  border-radius: 16rpx;
  font-size: 26rpx;
  font-weight: 600;
  border: none;
  padding: 0 24rpx;
  height: 70rpx;
  line-height: 70rpx;
  text-align: center;
}

.badge {
  display: inline-flex;
  align-items: center;
  padding: 4rpx 14rpx;
  border-radius: 999rpx;
  font-size: 22rpx;
  font-weight: 500;
  background: #f0eeff;
  color: #6d5ef5;
}

.badge-ok {
  background: #dcfce7;
  color: #15803d;
}

.badge-warn {
  background: #fef3c7;
  color: #b45309;
}

.muted {
  color: #6c708c;
  font-size: 24rpx;
}
</style>
