<script setup lang="ts">
import { computed, ref } from 'vue'
import {
  ArrowLeft,
  ArrowUpRight,
  MapPin,
  Heart,
  Share2,
  Navigation,
  Mountain,
  Soup,
  BookOpen,
  Route,
  Clock3,
  ChevronRight,
  ChevronLeft,
  X,
  ChevronDown,
  Images,
  Expand,
  ExternalLink,
} from 'lucide-vue-next'
import { type Place, type Destination, km, time, region, short } from './geo'
import { guides, credits, official, sortedItems, pic, travelError, loadGuides } from './data'
import Weather from './Weather.vue'
const props = defineProps<{ origin: Place; dest: Destination; saved: boolean }>()
const emit = defineEmits<{ back: []; heart: []; notice: [msg: string] }>()
const g = computed(() => guides.value[props.dest.id])
const dialog = ref<HTMLDialogElement>()
const pos = ref(0)
const more = ref<Record<string, boolean>>({})
const groups = computed(() =>
  g.value
    ? [
        { label: '值得一去', key: 'attractions', icon: Mountain, items: sortedItems(g.value.attractions) },
        { label: '特色小吃', key: 'food', icon: Soup, items: g.value.food },
      ]
    : [],
)
const allImages = computed(() => {
  const all = new Map<string, string>()
  if (g.value?.cover_image) all.set(g.value.cover_image, g.value.cover_caption || props.dest.name)
  for (const s of groups.value)
    for (const d of s.items)
      for (const p of [d, ...(d.gallery || [])]) if (p.image) all.set(p.image, p.image_caption || d.name)
  return [...all].map(([image, caption]) => ({
    image,
    caption,
    credit: credits.value[image.split('/').at(-1)!],
  }))
})
const current = computed(() => allImages.value[pos.value])
function view(image?: string) {
  if (!image) return
  pos.value = Math.max(
    0,
    allImages.value.findIndex((v) => v.image === image),
  )
  dialog.value?.showModal()
}
function advance(step: number) {
  pos.value = (pos.value + step + allImages.value.length) % allImages.value.length
}
async function share() {
  try {
    await navigator.clipboard.writeText(location.href)
    emit('notice', '已复制目的地链接')
  } catch {
    const text = document.createElement('textarea')
    text.value = location.href
    document.body.appendChild(text)
    text.select()
    const success = document.execCommand('copy')
    text.remove()
    emit('notice', success ? '已复制目的地链接' : '请复制浏览器地址栏中的链接')
  }
}
const sources = computed(() => {
  const result = new Set(g.value?.description_sources)
  for (const group of groups.value)
    for (const item of group.items) for (const url of item.sources || []) result.add(url)
  return [...result].filter((v) => /^https?:\/\//.test(v))
})
const host = (url: string) => new URL(url).hostname.replace(/^www\./, '')
</script>

<template>
  <article class="guide">
    <div class="hero" :class="{ illustrated: !g?.cover_image }">
      <img
        v-if="g?.cover_image"
        :src="pic(g.cover_image)"
        :alt="g.cover_caption || dest.name"
        @click="view(g.cover_image)"
      />
      <div class="guide-wrap hero-inner">
        <div class="guide-tools">
          <button @click="emit('back')"><ArrowLeft />返回地图</button>
          <button @click="emit('heart')" :aria-pressed="saved">
            <Heart :class="{ liked: saved }" />{{ saved ? '已收藏' : '收藏' }}
          </button>
          <button @click="share"><Share2 />分享</button>
        </div>
        <div class="hero-name">
          <span><MapPin :size="17" />{{ region(dest) }}</span>
          <h1>{{ dest.name }}</h1>
          <button v-if="g?.cover_image" class="photo-button" @click="view(g.cover_image)">
            <Images :size="16" />{{ g.cover_caption || dest.name }} · {{ allImages.length }} 张
          </button>
        </div>
      </div>
    </div>
    <div class="guide-wrap detail-layout" v-if="g">
      <aside>
        <section>
          <h3><Navigation />从{{ short(origin) }}出发</h3>
          <div class="line-stat">
            <span><Route />直线距离</span><b>{{ km(dest.distance) }} km</b>
          </div>
          <div class="line-stat">
            <span><Clock3 />预计用时</span><b>{{ time(dest.minutes) }}</b>
          </div>
          <Weather :id="dest.id" />
        </section>
        <section>
          <h3><BookOpen />当地简介</h3>
          <p v-if="g.description">{{ g.description }}</p>
          <p v-else>
            {{ dest.name }}位于{{ region(dest).replaceAll(' · ', '') }}，距{{ short(origin) }}约
            {{ km(dest.distance) }} 公里。{{
              g.attractions.length
                ? '当地可游览' +
                  g.attractions
                    .slice(0, 2)
                    .map((x) => '「' + x.name + '」')
                    .join('、') +
                  '。'
                : ''
            }}
          </p>
          <a
            v-if="official[dest.id]"
            :href="official[dest.id]"
            target="_blank"
            rel="noopener noreferrer"
            class="outbound"
            >查看官方介绍<ArrowUpRight
          /></a>
        </section>
      </aside>
      <div class="guide-main">
        <section v-for="group in groups" :key="group.key" class="guide-section">
          <h2>
            <component :is="group.icon" />{{ group.label
            }}<em v-if="group.items[0]?.city" class="from-city">{{ group.items[0].city }}风味</em
            ><small>{{ group.items.length }}</small>
          </h2>
          <div
            class="cards"
            :class="{
              single: group.items.length === 1,
              lead: group.items.length > 1 && group.items.filter((x) => x.image).length === 1,
            }"
          >
            <article
              v-for="(item, i) in group.items.slice(0, more[group.key] ? undefined : 4)"
              :key="i"
              :class="{ landscape: !!item.image }"
            >
              <button v-if="item.image" @click="view(item.image)">
                <img :src="pic(item.image)" :alt="item.image_caption || item.name" loading="lazy" />
                <span><Images v-if="item.gallery?.length" /><Expand v-else /></span>
              </button>
              <div>
                <h3>
                  {{ item.name }}<small v-if="item.level">{{ item.level }}</small>
                </h3>
                <p>{{ item.summary }}</p>
                <a
                  v-if="item.sources?.[0]"
                  :href="item.sources[0]"
                  target="_blank"
                  rel="noopener noreferrer"
                  >资料来源 <ExternalLink :size="12"
                /></a>
              </div>
            </article>
          </div>
          <p class="missing" v-if="!group.items.length">
            暂无{{ group.key === 'food' ? '特色小吃' : '景点' }}资料
          </p>
          <button v-if="group.items.length > 4" class="more" @click="more[group.key] = !more[group.key]">
            {{ more[group.key] ? '收起' : '查看全部 ' + group.items.length + ' 项'
            }}<ChevronDown :size="16" />
          </button>
        </section>
      </div>
      <details class="references">
        <summary>图文来源与图片署名</summary>
        <ul>
          <li v-for="{ image, caption, credit } in allImages" :key="image">
            <button @click="view(image)">{{ caption }}</button>
            <template v-if="credit">
              ·
              <a :href="credit.source" target="_blank" rel="noopener noreferrer">{{
                credit.author || credit.publisher || '查看出处'
              }}</a>
              ·
              <a
                v-if="credit.license_url"
                :href="credit.license_url"
                target="_blank"
                rel="noopener noreferrer"
                >{{ credit.license }}</a
              >
              <span v-else>{{ credit.license }}</span>
              <span v-if="credit.changes"> · {{ credit.changes }}</span>
            </template>
          </li>
          <li>
            文字与名录
            <a v-for="(url, i) in sources" :key="url" :href="url" target="_blank" rel="noopener noreferrer"
              >{{ i + 1 }}. {{ host(url) }}　</a
            >
          </li>
          <li>
            天气 <a href="https://open-meteo.com/" target="_blank" rel="noopener">Open-Meteo</a> · 景点资料
            © OpenStreetMap contributors，Wikidata，中国景点数据库，Atlas of
            China。开放情况请以景区公告为准。
          </li>
        </ul>
      </details>
    </div>
    <button v-else-if="travelError" class="status" @click="loadGuides">资料加载失败，点击重试</button>
    <p v-else class="status">正在加载目的地…</p>
    <dialog
      ref="dialog"
      class="viewer"
      @click.self="dialog?.close()"
      @keydown.left.prevent="advance(-1)"
      @keydown.right.prevent="advance(1)"
    >
      <button aria-label="关闭大图" class="close-photo" @click="dialog?.close()"><X /></button>
      <figure v-if="current">
        <img :src="pic(current.image)" :alt="current.caption" />
        <figcaption>
          <b>{{ current.caption }}</b>　{{ pos + 1 }} / {{ allImages.length }}
          <p v-if="current.credit">
            <a :href="current.credit.source" target="_blank" rel="noopener noreferrer">{{
              current.credit.author || current.credit.publisher || '原图出处'
            }}</a>
            ·
            <a
              v-if="current.credit.license_url"
              :href="current.credit.license_url"
              target="_blank"
              rel="noopener noreferrer"
              >{{ current.credit.license }}</a
            >
            <span v-else>{{ current.credit.license }}</span>
          </p>
        </figcaption>
      </figure>
      <template v-if="allImages.length > 1">
        <button class="prev" aria-label="上一张" @click="advance(-1)"><ChevronLeft /></button>
        <button class="next" aria-label="下一张" @click="advance(1)"><ChevronRight /></button>
      </template>
    </dialog>
  </article>
</template>
