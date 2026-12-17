<script setup lang="ts">
import { computed, shallowRef, ref, watch, onBeforeUnmount } from 'vue'
import { RefreshCw } from 'lucide-vue-next'
import { locations } from './data'
import { liveForecast, fresh, type Update } from './forecast'
import {
  Sun,
  CloudSun,
  Cloud,
  CloudRain,
  Snowflake,
  CloudLightning,
  CloudFog,
  CloudOff,
} from 'lucide-vue-next'
import { weather, tomorrow, forecastDate } from './data'
const props = defineProps<{ id: string }>()
const online = shallowRef<Update>()
const loading = ref(false),
  failed = ref(false)
const info = computed(() => online.value || weather.value[props.id])
const forecastDay = ref(tomorrow())
const currentDate = computed(
  () =>
    info.value?.date === forecastDay.value && (online.value || forecastDate.value === forecastDay.value),
)
let seq = 0
async function update(force = false) {
  const id = props.id,
    key = ++seq
  const county = locations.value.counties.find((c) => c.id === id)
  if (!county) return
  online.value = fresh(id)
  loading.value = true
  failed.value = false
  try {
    const data = await liveForecast(id, county.center, force)
    if (key === seq) online.value = data
  } catch {
    if (key === seq) failed.value = true
  } finally {
    if (key === seq) loading.value = false
  }
}
watch(
  () => props.id,
  () => update(),
  { immediate: true },
)
function refreshIfNeeded() {
  forecastDay.value = tomorrow()
  if (!document.hidden && !loading.value && !fresh(props.id)) update()
}
const tick = setInterval(refreshIfNeeded, 60000)
document.addEventListener('visibilitychange', refreshIfNeeded)
window.addEventListener('online', refreshIfNeeded)
onBeforeUnmount(() => {
  clearInterval(tick)
  document.removeEventListener('visibilitychange', refreshIfNeeded)
  window.removeEventListener('online', refreshIfNeeded)
  seq++
})
const icon = computed(() => {
  if (!info.value) return CloudOff
  const n = info.value.weather_code
  if (n === 0) return Sun
  if (n <= 2) return CloudSun
  if (n === 3) return Cloud
  if (n <= 48) return CloudFog
  if (n >= 95) return CloudLightning
  if ((n >= 71 && n <= 77) || n === 85 || n === 86) return Snowflake
  return CloudRain
})
const temperature = (temp: number | null) => (temp == null ? '—' : temp + '℃')
</script>
<template>
  <div class="weather">
    <component :is="icon" :size="23" />
    <div aria-live="polite">
      <template v-if="info">
        <div class="temperatures">
          <b>{{ currentDate ? '明天' : info.date }}</b>
          <span>{{ info.weather }}</span><span
            >{{ temperature(info.low_c) }} ~ {{ temperature(info.high_c) }}</span
          >
        </div>
      </template>
      <span v-else-if="!loading">暂无天气资料</span>
      <small v-if="loading">正在更新天气…</small>
      <small v-else-if="failed"
        >更新失败 · {{ info ? '缓存 ' + info.date + (currentDate ? '' : '（未更新）') : '点击重试' }}</small
      >
      <small v-else-if="online"
        >当前 {{ online.now }} {{ temperature(online.temp) }} · {{ online.observed }} 更新 · 明天
        {{ online.date.slice(5).replace('-', '/') }}</small
      >
    </div>
    <button title="刷新天气" aria-label="刷新天气" :disabled="loading" @click="update(true)">
      <RefreshCw :size="14" :class="{ spin: loading }" />
    </button>
  </div>
</template>
