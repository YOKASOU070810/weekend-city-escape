<script setup lang="ts">
import { computed, ref, watch, onMounted, nextTick } from 'vue'
import { Search, Check, Shuffle } from 'lucide-vue-next'
import { locations } from './data'
import { short, region } from './geo'
const props = defineProps<{ current?: string }>()
const emit = defineEmits<{ depart: [id: string] }>()
const input = ref<HTMLInputElement>()
const filter = ref('')
const keywords = ref<Record<string, string[]>>({})
const list = ref<HTMLElement>()
const position = ref(-1)
const needle = computed(() => filter.value.toLowerCase().replace(/\s/g, ''))
const cities = computed(() => {
  const all = locations.value.origins
  return all.filter(
    (c) =>
      !needle.value ||
      c.full_name.replaceAll(' ', '').includes(needle.value) ||
      keywords.value[c.id]?.some((w) => w.startsWith(needle.value)),
  )
})
const districts = computed(() => {
  const term = needle.value
  if (!term || /^[a-z]$/.test(term)) return []
  return locations.value.counties
    .filter((p) => {
      if (p.name === p.full_name.split(' ').at(-2)) return false
      return (
        p.name.includes(term) ||
        p.full_name.replaceAll(' ', '').endsWith(term) ||
        keywords.value[p.id]?.some((w) => w.startsWith(term))
      )
    })
    .sort((a, b) => Number(b.name === term) - Number(a.name === term))
})
const matches = computed(() => [...cities.value, ...districts.value])
const byProvince = computed(() => {
  const groups = new Map<string, typeof cities.value>()
  for (const city of cities.value) {
    const province = city.full_name.split(' ')[0]
    if (!groups.has(province)) groups.set(province, [])
    groups.get(province)!.push(city)
  }
  return groups
})
function random() {
  const pool = locations.value.origins.filter((o) => o.id !== props.current)
  emit('depart', pool[Math.floor(Math.random() * pool.length)].id)
}
function step(n: number) {
  position.value = Math.max(0, Math.min(matches.value.length - 1, position.value + n))
  nextTick(() => list.value?.querySelector('.highlight')?.scrollIntoView({ block: 'nearest' }))
}
function choose(e: KeyboardEvent) {
  if (!e.isComposing && matches.value.length) emit('depart', matches.value[Math.max(position.value, 0)].id)
}
watch(filter, () => {
  position.value = 0
  if (list.value) list.value.scrollTop = 0
})
onMounted(async () => {
  input.value?.focus()
  try {
    const res = await fetch('./atlas/names.json')
    if (res.ok) keywords.value = await res.json()
  } catch {
    // Chinese names are available from locations.json even without the pinyin index.
  }
})
</script>
<template>
  <label class="filter">
    <Search :size="19" />
    <input
      ref="input"
      type="search"
      aria-label="出发城市"
      placeholder="输入城市、县区、拼音或首字母"
      v-model="filter"
      @keydown.down.prevent="step(1)"
      @keydown.up.prevent="step(-1)"
      @keydown.enter="choose"
    />
  </label>
  <div class="city-meta">
    <span>{{
      needle ? '找到 ' + matches.length + ' 个出发地' : cities.length + ' 个城市 · 可搜索县区'
    }}</span>
    <button @click="random"><Shuffle :size="14" />随机出发</button>
  </div>
  <div class="cities-list" ref="list">
    <div v-for="[province, group] in byProvince" :key="province" class="province-row">
      <b>{{ province }}</b>
      <div>
        <button
          v-for="p in group"
          :key="p.id"
          :class="{ highlight: cities[position]?.id === p.id, selected: p.id === props.current }"
          @click="emit('depart', p.id)"
        >
          {{ short(p) }}<Check v-if="p.id === current" :size="13" />
        </button>
      </div>
    </div>
    <div v-if="districts.length" class="province-row county-matches">
      <b>县区</b>
      <div>
        <button
          v-for="p in districts"
          :key="p.id"
          :class="{ highlight: matches[position]?.id === p.id, selected: p.id === props.current }"
          @click="emit('depart', p.id)"
        >
          {{ p.name }} <small>{{ region(p) }}</small><Check v-if="p.id === current" :size="13" />
        </button>
      </div>
    </div>
    <div class="empty" v-if="!matches.length"><p>没有匹配的出发地，试试省份、城市或县区名。</p></div>
  </div>
</template>
