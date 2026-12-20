<script setup lang="ts">
import { ref, computed, nextTick, onMounted, onBeforeUnmount, watch, shallowRef } from 'vue'
import {
  ArrowLeft,
  ArrowRight,
  BookOpen,
  ChevronDown,
  ChevronRight,
  CircleHelp,
  Compass,
  Heart,
  MapPin,
  Mountain,
  Search,
  X,
  Soup,
  Signpost,
  Clock3,
  Route,
  Shuffle,
  Check,
  List,
  RotateCw,
  Map as MapIcon,
} from 'lucide-vue-next'
import {
  loadMap,
  loadGuides,
  loadForecast,
  boundaries,
  country,
  guides,
  locations,
  pic,
  sortedItems,
  travelError,
  forecastDate,
} from './data'
import { nearby, region, short, time, km, bands, type Shape, type Place, type Destination } from './geo'
import AtlasMap from './AtlasMap.vue'
import Weather from './Weather.vue'
import Guide from './Guide.vue'
import CityPicker from './CityPicker.vue'

const map = ref<InstanceType<typeof AtlasMap>>()
const modal = ref<HTMLDialogElement>()
const dialog = ref<'help' | 'favorites' | 'cities'>()
const mapError = ref(false),
  areaError = ref(false)
const origin = shallowRef<Place>()
const areas = shallowRef<Shape[]>([])
const activeId = ref(''),
  hover = ref(''),
  zoomed = ref(false),
  fullList = ref(false)
const guideId = ref(''),
  band = ref(-1),
  filter = ref(''),
  sort = ref('推荐')
const loaded = ref(false)
const sideList = ref<HTMLElement>()
const notice = ref('')
const storeKey = 'weekend-county-favorites-v1'
type Saved = { origin: string; id: string }
const favorites = ref<Saved[]>([])
try {
  const items = JSON.parse(localStorage.getItem(storeKey) || '[]')
  if (Array.isArray(items)) favorites.value = items.filter((v) => v?.origin && v?.id)
} catch {}
const departures = computed(
  () => new Map([...locations.value.origins, ...locations.value.counties].map((p) => [p.id, p])),
)
const counties = computed(() => (origin.value ? nearby(origin.value, locations.value.counties) : []))
const active = computed(() => counties.value.find((d) => d.id === activeId.value))
const data = computed(() => guides.value[activeId.value])
const guide = computed(() => counties.value.find((d) => d.id === guideId.value))
const saved = computed(() => favorites.value.some((v) => v.id === activeId.value))
const isLoading = computed(() => origin.value && !areas.value.length && !areaError.value)
const choices = computed(() => {
  const term = filter.value.trim().toLowerCase()
  const candidates = counties.value.filter((d) => {
    if (band.value !== -1 && d.band !== band.value) return false
    const g = guides.value[d.id]
    if (sort.value === '有小吃' && !g?.food.length) return false
    if (!term || d.full_name.includes(term)) return true
    return g && [...g.attractions, ...g.food].some((x) => x.name.toLowerCase().includes(term))
  })
  function score(d: Destination) {
    const g = guides.value[d.id]
    if (!g) return 0
    const rating = Math.max(0, ...g.attractions.map((a) => parseInt(a.level || '0') || 0))
    return (
      rating * 3 +
      Math.min(g.attractions.length, 5) +
      Math.min(g.food.filter((a) => !a.city).length, 2) * 2 +
      Number(!!g.cover_image)
    )
  }
  if (sort.value === '推荐') candidates.sort((a, b) => score(b) - score(a))
  if (term) candidates.sort((a, b) => Number(b.name.includes(term)) - Number(a.name.includes(term)))
  return candidates
})
const savedTrips = computed(() =>
  favorites.value.flatMap((f) => {
    const point = departures.value.get(f.origin)
    const dest = locations.value.counties.find((p) => p.id === f.id)
    return point && dest ? [{ point, dest }] : []
  }),
)
let serial = 0
let timer: ReturnType<typeof setTimeout>
function say(msg: string) {
  notice.value = msg
  clearTimeout(timer)
  timer = setTimeout(() => (notice.value = ''), 2200)
}
function close() {
  modal.value?.close()
  dialog.value = undefined
}
async function show(type: typeof dialog.value) {
  dialog.value = type
  await nextTick()
  if (!modal.value?.open) modal.value?.showModal()
  modal.value?.querySelector('input')?.focus()
}
function heart(id: string) {
  const idx = favorites.value.findIndex((f) => f.id === id)
  if (idx < 0 && origin.value) favorites.value.unshift({ origin: origin.value.id, id })
  else if (idx >= 0) favorites.value.splice(idx, 1)
  try {
    localStorage.setItem(storeKey, JSON.stringify(favorites.value))
    say(idx < 0 ? '已收藏目的地' : '已取消收藏')
  } catch {
    say('浏览器禁止保存，收藏只在本次访问有效')
  }
}
function pick(id: string) {
  if (activeId.value === id && id) map.value?.focus(id)
  activeId.value = id
  hover.value = ''
  fullList.value = false
}
function changeBand(n: number) {
  band.value = n
  if (active.value && n >= 0 && active.value.band !== n) pick('')
}
function resetList() {
  sort.value = '推荐'
  filter.value = ''
  band.value = -1
}
watch([filter, sort, band], () => {
  if (sideList.value) sideList.value.scrollTop = 0
})
function depart(id: string) {
  close()
  if (id === origin.value?.id && !guide.value) {
    resetList()
    map.value?.recenter()
    return
  }
  location.hash = '/explore/' + id
}
function national() {
  close()
  if (!origin.value) {
    map.value?.recenter()
    return
  }
  location.hash = '/'
}
function showDetail(id: string, from = origin.value?.id) {
  close()
  if (!from) return
  const detail = '#/guide/' + from + '/' + id
  if (location.hash !== detail) {
    const back = location.hash === '#/explore/' + from
    history.pushState({ back }, '', detail)
    route()
  }
}
function back() {
  if (history.state?.back) history.back()
  else if (origin.value) {
    history.replaceState(null, '', '#/explore/' + origin.value.id)
    route()
  }
}
async function refreshAreas() {
  const n = ++serial
  areaError.value = false
  try {
    const shapes = await boundaries(counties.value)
    if (n !== serial) return
    if (shapes.length !== counties.value.length) throw Error('County boundary count')
    areas.value = shapes
    if (activeId.value) await nextTick(() => map.value?.focus(activeId.value))
  } catch (error) {
    console.error(error)
    if (n === serial) areaError.value = true
  }
}
async function route() {
  if (!country.value) return
  close()
  const [, mode, id, cid] = location.hash.split('/')
  const city = ['explore', 'guide'].includes(mode) ? departures.value.get(id) : undefined
  if (city?.id !== origin.value?.id) {
    ++serial
    areas.value = []
    areaError.value = false
    activeId.value = ''
    resetList()
    if (sideList.value) sideList.value.scrollTop = 0
    origin.value = city
    if (city) refreshAreas()
  }
  if (mode === 'guide' && counties.value.some((d) => d.id === cid)) {
    guideId.value = cid
    activeId.value = cid
  } else guideId.value = ''
  if ((mode && !city) || (mode === 'guide' && !guideId.value)) {
    history.replaceState(null, '', city ? '#/explore/' + city.id : '#/')
    say('未找到这个目的地，请重新选择')
  }
  fullList.value = false
  hover.value = ''
  document.title = (guide.value?.name || (city ? short(city) + '周边' : '探索地图')) + ' · 周末城市逃离计划'
  if (activeId.value && !guideId.value) nextTick(() => map.value?.focus(activeId.value, 0))
}
function keydown(e: KeyboardEvent) {
  if (e.key !== 'Escape' || dialog.value) return
  if (guide.value) {
    if (!document.querySelector('dialog[open]')) back()
    return
  }
  fullList.value = false
  map.value?.clear()
}
// Let the landing page finish painting first. Deep links and early interactions
// bypass the wait. Guide enrichment needs the location index from loadMap().
let travelStarted = false
function startTravel() {
  if (!loaded.value || travelStarted) return
  travelStarted = true
  window.removeEventListener('load', startTravel)
  loadGuides()
  loadForecast()
}
watch([origin, dialog], startTravel)
async function start() {
  try {
    mapError.value = false
    await loadMap()
    loaded.value = true
    route()
    if (origin.value || dialog.value || document.readyState === 'complete') startTravel()
    else window.addEventListener('load', startTravel, { once: true })
  } catch (error) {
    console.error(error)
    mapError.value = true
  }
}
onMounted(() => {
  start()
  window.addEventListener('hashchange', route)
  window.addEventListener('keydown', keydown)
})
onBeforeUnmount(() => {
  window.removeEventListener('load', startTravel)
  window.removeEventListener('hashchange', route)
  window.removeEventListener('keydown', keydown)
})
</script>

<template>
  <main class="shell" :class="{ exploring: origin, reading: guide, zoomed }">
    <header class="topbar">
      <button class="brand" @click="national"><img src="/mark.svg" alt="" />周末城市逃离计划</button>
      <nav>
        <button :class="{ navOn: !guide }" @click="guide ? back() : national()"><MapIcon />探索地图</button>
        <button @click="show('favorites')" aria-label="我的收藏">
          <Heart /><span>我的收藏</span><em v-if="savedTrips.length">{{ savedTrips.length }}</em>
        </button>
        <i></i>
        <button @click="show('help')" aria-label="使用指南"><CircleHelp /><span>使用指南</span></button>
      </nav>
    </header>
    <section class="map-page" v-show="!guide">
      <AtlasMap
        v-if="country"
        ref="map"
        :origin="origin"
        :nearby="counties"
        :shapes="areas"
        :active="active"
        :band="band"
        :hover-id="hover"
        @zoomed="zoomed = $event"
        @pick="pick"
        @depart="depart"
        @filter="changeBand"
      >
        <article v-if="active && !guide" class="bubble" aria-label="目的地概览">
          <header>
            <div>
              <small>{{ region(active) }}</small>
              <h2>{{ active.name }}</h2>
            </div>
            <button
              aria-label="收藏目的地"
              :aria-pressed="saved"
              class="icon-btn"
              @click="heart(active.id)"
            >
              <Heart :class="{ liked: saved }" />
            </button>
            <button aria-label="关闭概览" class="icon-btn" @click="pick('')"><X /></button>
          </header>
          <div class="journey">
            <div>
              <span><Route />直线距离</span><b>{{ km(active.distance) }} km</b>
            </div>
            <div>
              <span><Clock3 />预计用时</span><b>{{ time(active.minutes) }}</b>
            </div>
          </div>
          <template v-if="data">
            <div class="brief">
              <span><Mountain />景点</span
              ><b>{{
                sortedItems(data.attractions)
                  .slice(0, 2)
                  .map((i) => i.name)
                  .join('、') || '暂无景点资料'
              }}</b>
            </div>
            <div class="brief">
              <span><Soup />小吃</span
              ><b
                ><em v-if="data.food[0]?.city" class="from-city">{{ data.food[0].city }}风味 · </em
                >{{
                  data.food
                    .slice(0, 2)
                    .map((i) => i.name)
                    .join('、') || '暂无特色小吃资料'
                }}</b
              >
            </div>
          </template>
          <button v-else-if="travelError" @click="loadGuides()">资料加载失败，点击重试</button>
          <Weather :id="active.id" />
          <button class="primary" @click="showDetail(active.id)">查看详情<ArrowRight :size="18" /></button>
        </article>
      </AtlasMap>
      <div class="intro" v-if="!origin">
        <div class="intro-text">
          <div class="english"><i></i> WEEKEND ESCAPE</div>
          <h1>
            周末去哪儿<span class="seal">出<br />遊</span>
          </h1>
          <p>从你的城市出发，探索 <b>300</b> 公里内的山河与烟火</p>
        </div>
        <button class="city-trigger" @click="show('cities')">
          <MapPin :size="21" /><span>搜索出发城市或县区</span><span class="go"><Search :size="20" /></span>
        </button>
        <p class="touch-help"><MapIcon :size="14" />点按城市出发 · 双指缩放地图</p>
      </div>
      <aside class="results" v-else :class="{ expanded: fullList, conceal: active }">
        <div class="side-head">
          <div class="toolbar">
            <button @click="national"><ArrowLeft />全国地图</button>
            <button @click="show('cities')"><Shuffle />切换城市</button>
          </div>
          <div class="result-title">
            <h2>{{ short(origin) }}<span>出发</span></h2>
            <button class="mobile-only icon-btn" aria-label="切换列表" @click="fullList = !fullList">
              <component :is="fullList ? ChevronDown : List" />
            </button>
          </div>
          <p>
            300 公里内，共 <b>{{ counties.length }}</b> 个县区
          </p>
          <div class="filter">
            <Search :size="17" /><input
              v-model="filter"
              type="search"
              placeholder="搜索县区、景点或小吃"
              aria-label="搜索县区、景点或小吃"
              @focus="fullList = true"
            />
          </div>
          <div class="order">
            <button
              v-for="mode in ['推荐', '距离最近', '有小吃']"
              :key="mode"
              :class="{ chosen: mode === sort }"
              @click="sort = mode"
            >
              {{ mode }}
            </button>
            <small>{{ choices.length }} 个</small>
          </div>
        </div>
        <div class="place-list" ref="sideList">
          <button
            v-for="d in choices"
            :key="d.id"
            class="place-entry"
            :data-dest="d.id"
            :class="{ chosen: d.id === activeId }"
            @mouseenter="hover = d.id"
            @mouseleave="hover = ''"
            @click="pick(d.id)"
          >
            <img
              v-if="guides[d.id]?.cover_image"
              :src="pic(guides[d.id].cover_image)"
              alt=""
              loading="lazy"
            />
            <span v-else class="no-pic"><Mountain /></span>
            <div>
              <h3>
                {{ d.name }} <small>{{ d.full_name.split(' ').at(-2) }}</small>
              </h3>
              <p>{{ guides[d.id]?.attractions[0]?.name || region(d) }}</p>
              <small
                ><i :style="{ background: bands[d.band] }"></i>{{ km(d.distance) }} km <span>·</span>
                {{ time(d.minutes) }}</small
              >
            </div>
            <ChevronRight :size="15" />
          </button>
          <div v-if="!choices.length" class="empty">
            <Compass />
            <p>没有找到相符的目的地</p>
            <button @click="resetList">查看全部县区</button>
          </div>
        </div>
        <button class="mobile-only primary" v-if="fullList" @click="fullList = false">
          <MapIcon />查看地图
        </button>
      </aside>
      <button v-if="mapError || areaError" class="status" @click="mapError ? start() : refreshAreas()">
        <RotateCw />地图加载失败，点击重试
      </button>
      <div class="status" role="status" v-else-if="!loaded || isLoading">
        <RotateCw class="spin" />正在绘制地图…
      </div>
    </section>
    <Guide
      v-if="guide && origin"
      :key="guide.id"
      :dest="guide"
      :origin="origin"
      :saved="saved"
      @back="back"
      @heart="heart(guide.id)"
      @notice="say"
    />
    <dialog ref="modal" class="panel" :class="dialog" @cancel="dialog = undefined" @click.self="close">
      <div class="panel-body">
        <header class="panel-heading">
          <h2>
            {{ dialog === 'help' ? '使用指南' : dialog === 'favorites' ? '我的收藏' : '选择出发地' }}
          </h2>
          <button class="icon-btn" aria-label="关闭" @click="close"><X /></button>
        </header>
        <CityPicker v-if="dialog === 'cities'" :current="origin?.id" @depart="depart" />
        <template v-else-if="dialog === 'favorites'">
          <div class="empty" v-if="!savedTrips.length">
            <Heart />
            <h3>还没有收藏目的地</h3>
            <p>在县区概览或详情中点亮爱心，就能在这里找到它。</p>
            <button class="primary" @click="close">继续探索<ArrowRight /></button>
          </div>
          <div v-else class="saved-list">
            <div v-for="{ point, dest } in savedTrips" :key="dest.id">
              <button class="place-entry" @click="showDetail(dest.id, point.id)">
                <img v-if="guides[dest.id]?.cover_image" :src="pic(guides[dest.id].cover_image)" alt="" />
                <div>
                  <h3>{{ dest.name }}</h3>
                  <p>{{ region(dest) }} · 从{{ short(point) }}出发</p>
                </div>
              </button>
              <button class="icon-btn" aria-label="移除收藏" @click="heart(dest.id)">
                <Heart class="liked" />
              </button>
            </div>
          </div>
        </template>
        <div class="instructions" v-else-if="dialog === 'help'">
          <div>
            <MapPin />
            <section>
              <h3>选一个出发地</h3>
              <p>
                在全国地图上双击城市，也可按城市名、县区名或拼音搜索出发地。滚轮缩放，按住拖动。手机上可以双指缩放，点按城市出发。
              </p>
            </section>
          </div>
          <div>
            <Signpost />
            <section>
              <h3>读懂距离颜色</h3>
              <p>
                以出发城市和县区中心点计算球面直线距离。每 50
                公里一种颜色，青绿最近，橙红最远。点击图例可筛选距离。预计用时按 80
                公里/小时换算，实际路线和路况会影响用时。
              </p>
            </section>
          </div>
          <div>
            <BookOpen />
            <section>
              <h3>挑选周末目的地</h3>
              <p>
                点选县区查看概览，放大后可看到更多县名。打开详情可浏览图文和来源。收藏保存在当前浏览器中。
              </p>
            </section>
          </div>
          <footer>
            地图与数据范围依据
            <a
              href="https://github.com/xiangyuecn/AreaCity-JsSpider-StatsGov"
              target="_blank"
              rel="noopener"
              >AreaCity</a
            >，共 {{ locations.origins.length }} 个城市起点、{{
              locations.counties.length.toLocaleString()
            }}
            个县区。县区也可作为搜索起点。港澳可作为出发地，目的地暂不含港澳、海南及台湾。地图仅供旅行探索。<br />
            天气由
            <a href="https://open-meteo.com/" target="_blank" rel="noopener">Open-Meteo</a>
            提供，按北京时间展示。请求失败时使用本地预报{{
              forecastDate ? '（' + forecastDate + '）' : ''
            }}。<br />
            部分景点来自
            <a href="https://mapi.aabb.live/" target="_blank" rel="noopener">中国景点数据库</a>、©
            <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener"
              >OpenStreetMap contributors</a
            >、Wikidata 和
            <a href="https://www.atlasofchina.com/data/" target="_blank" rel="noopener">Atlas of China</a
            >。图文出处见各地详情，开放信息以景区公告为准。
          </footer>
        </div>
      </div>
    </dialog>
    <div v-if="notice" class="toast" role="status"><Check :size="17" />{{ notice }}</div>
  </main>
</template>
