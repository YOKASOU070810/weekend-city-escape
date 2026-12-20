<script setup lang="ts">
import { computed, ref, shallowRef, onMounted, onBeforeUnmount, watch, nextTick } from 'vue'
import { select } from 'd3-selection'
import { zoom, zoomIdentity, type ZoomTransform, type D3ZoomEvent } from 'd3-zoom'
import 'd3-transition'
import { Plus, Minus, Scan, MapPin, Mouse, ArrowRight, X } from 'lucide-vue-next'
import { country, locations } from './data'
import {
  bands,
  project,
  short,
  km,
  time,
  type Point,
  type Place,
  type Destination,
  type Shape,
} from './geo'
import { cityLabels, countyLabels, type Area } from './labels'
import mountains from './art/mountains.webp'
const props = defineProps<{
  origin?: Place
  nearby: Destination[]
  shapes: Shape[]
  active?: Destination
  band: number
  hoverId?: string
}>()
const emit = defineEmits<{
  depart: [id: string]
  pick: [id: string]
  filter: [band: number]
  zoomed: [value: boolean]
}>()
const svg = ref<SVGSVGElement>()
const width = ref(0),
  height = ref(0)
const view = shallowRef(zoomIdentity)
const homeScale = ref(1)
const hover = ref('')
const cursor = ref<Point>([0, 0])
const armed = ref('')
const group = zoom<SVGSVGElement, unknown>()
let resize: ResizeObserver
const isSmall = computed(() => width.value <= 760)
const ratio = computed(() => view.value.k / homeScale.value)
const areaFont = computed(() =>
  Math.min(15, Math.max(10, Math.round(10 + Math.log2(Math.max(0.8, view.value.k)) * 1.45))),
)
const lookup = computed(() => new Map(props.nearby.map((x) => [x.id, x])))
const areas = computed<Area[]>(() =>
  props.shapes
    .filter((s) => lookup.value.has(s.id))
    .map((s) => ({ ...s, place: lookup.value.get(s.id)! }))
    .sort((a, b) => b.size - a.size),
)
const focusArea = computed(() =>
  areas.value.find((a) => a.id === (props.active?.id || props.hoverId || hover.value)),
)
const cityPoints = computed(() =>
  props.origin
    ? []
    : cityLabels(view.value, ratio.value, locations.value.origins, width.value, height.value),
)
const origPt = computed<Point>(() => (props.origin ? project(props.origin.center) : [0, 0]))
const originScreen = computed(() => view.value.apply(origPt.value))
const labels = computed(() =>
  props.origin
    ? countyLabels(view.value, areas.value, origPt.value, width.value, height.value, areaFont.value)
    : [],
)
const armedPlace = computed(() => locations.value.origins.find((x) => x.id === armed.value))
const hoverPlace = computed(() => lookup.value.get(hover.value))
const homeBounds = computed(() => country.value!.bounds)
const localInset = computed(() =>
  isSmall.value ? 0 : Math.min(390, Math.max(310, width.value * 0.26)) + 30,
)
const localCenter = computed<Point>(() => [
  (width.value + localInset.value) / 2 - (isSmall.value ? 0 : 15),
  height.value / 2 - (isSmall.value ? 28 : 32),
])
const extent = computed(() => {
  const [x, y] = origPt.value
  if (!areas.value.length) return [x - 340, y - 340, x + 340, y + 340]
  return areas.value.reduce(
    ([l, t, r, b], { box }) => [
      Math.min(l, box[0]),
      Math.min(t, box[1]),
      Math.max(r, box[2]),
      Math.max(b, box[3]),
    ],
    [x - 160, y - 160, x + 160, y + 160],
  )
})
const localScale = computed(() => {
  const [l, t, r, b] = extent.value
  const w = width.value - localInset.value - (isSmall.value ? 20 : 115)
  const h = height.value - (isSmall.value ? 182 : 118)
  return Math.max(0.18, Math.min(w / (r - l), h / (b - t)))
})
const localView = computed(() => {
  const [l, t, r, b] = extent.value
  return pointAt([(l + r) / 2, (t + b) / 2], localScale.value, localCenter.value)
})
const scaleBar = computed(() => {
  const length =
    [2000, 1000, 500, 300, 200, 100, 50, 30, 20, 10, 5, 2, 1].find((n) => n * view.value.k < 102) || 1
  return { km: length, width: length * view.value.k }
})
const palette = ['#68b5a7', '#9dcebb', '#79bfa9', '#b2d6bd', '#8bc9bb', '#93cead']
const colors: Record<string, number> = {
  '65': 2,
  '54': 1,
  '63': 4,
  '15': 5,
  '62': 3,
  '51': 2,
  '53': 4,
  '23': 2,
  '22': 1,
  '21': 4,
  '13': 2,
  '14': 1,
  '37': 4,
  '61': 0,
  '41': 3,
  '42': 2,
  '43': 1,
  '45': 2,
  '44': 4,
  '36': 0,
  '33': 2,
  '32': 0,
  '34': 5,
  '35': 3,
  '50': 4,
  '52': 3,
}
const pointAt = (p: Point, k: number, at: Point) =>
  zoomIdentity.translate(at[0] - p[0] * k, at[1] - p[1] * k).scale(k)
const home = computed(() => {
  const [l, t, r, b] = homeBounds.value
  const w = width.value,
    h = height.value
  const mobile = isSmall.value
  const left = mobile ? 14 : Math.max(w * 0.306, w < 996 ? 285 : 350)
  const right = mobile ? 14 : w * 0.075
  const top = mobile ? Math.min(h * 0.27, 178) : Math.max(16, h * 0.047)
  const bot = mobile ? Math.max(68, h * 0.225) : Math.max(56, h * 0.11)
  const k = Math.min((w - left - right) / (r - l), (h - top - bot) / (b - t))
  return pointAt([(l + r) / 2, (t + b) / 2], k, [(w + left - right) / 2, (h + top - bot) / 2])
})
const duration = (t: number) => (window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 0 : t)
function move(v: ZoomTransform, ms = 540) {
  if (!svg.value) return
  const el = select(svg.value).interrupt()
  if (!duration(ms)) el.call(group.transform, v)
  else el.transition().duration(ms).call(group.transform, v)
}
function recenter(ms = 540) {
  armed.value = ''
  hover.value = ''
  if (props.active) emit('pick', '')
  move(props.origin ? localView.value : home.value, ms)
}
function zoomBy(factor: number) {
  const center = props.origin ? localCenter.value : ([width.value / 2, height.value / 2] as Point)
  const target = props.origin
    ? center
    : home.value.apply([
        (homeBounds.value[0] + homeBounds.value[2]) / 2,
        (homeBounds.value[1] + homeBounds.value[3]) / 2,
      ])
  select(svg.value!).interrupt().transition().duration(duration(260)).call(group.scaleBy, factor, target)
}
function layout() {
  if (!svg.value) return
  const { width: w, height: h } = svg.value.getBoundingClientRect()
  if (!w || !h || (Math.abs(width.value - w) < 1 && Math.abs(height.value - h) < 1)) return
  width.value = w
  height.value = h
  homeScale.value = home.value.k
  const [l, t, r, b] = homeBounds.value
  group
    .extent([
      [0, 0],
      [w, h],
    ])
    .scaleExtent([homeScale.value * 0.85, 85])
    .translateExtent([
      [l - 1300, t - 900],
      [r + 1300, b + 900],
    ])
  move(props.origin ? localView.value : home.value, 0)
  if (props.active)
    nextTick(() => {
      if (props.active) focus(props.active.id, 0)
    })
}
const selectedPoint = computed<Point>(() => {
  const a = areas.value.find((p) => p.id === props.active?.id)
  return a?.center || (props.active ? project(props.active.center) : origPt.value)
})
const pin = computed(() => view.value.apply(selectedPoint.value))
const bubbleLeft = ref(false)
function focus(id: string, ms = 420) {
  const place = lookup.value.get(id)
  if (!place) return
  const a = areas.value.find((s) => s.id === id)
  const center = a?.center ?? project(place.center)
  const k = Math.max(view.value.k, localScale.value, Math.min(12, 17 / (a?.size || 9)))
  const before = view.value.apply(center)
  const { value: w } = width,
    { value: h } = height
  let x = before[0],
    y = before[1]
  if (isSmall.value) {
    x = w / 2
    y = Math.max(85, (h - 315) / 2)
  } else {
    const start = localInset.value
    bubbleLeft.value = x > (start + w) / 2
    x = Math.min(w - (bubbleLeft.value ? 76 : 373), Math.max(start + (bubbleLeft.value ? 368 : 12), x))
    y = Math.min(h - 230, Math.max(198, y))
  }
  move(pointAt(center, k, [x, y]), ms)
}
function arm(id: string, e: MouseEvent) {
  if (e.detail === 0 || isSmall.value || e.detail >= 2 || armed.value === id) emit('depart', id)
  else armed.value = id
}
function onZoom(e: D3ZoomEvent<SVGSVGElement, unknown>) {
  view.value = e.transform
  hover.value = ''
  if (e.sourceEvent) {
    armed.value = ''
    if (props.active) emit('pick', '')
  }
}
function cityBackground(id: string, e: MouseEvent) {
  if (props.origin) return
  const local = view.value.invert([e.offsetX, e.offsetY])
  const rank = (city: Place) => {
    const [x, y] = project(city.center)
    return Math.hypot(x - local[0], y - local[1])
  }
  const closest = locations.value.origins
    .filter((p) => p.parent_id === id)
    .sort((a, b) => rank(a) - rank(b))[0]
  if (closest) emit('depart', closest.id)
}
function selectArea(id: string) {
  if (props.band >= 0 && lookup.value.get(id)?.band !== props.band) emit('filter', -1)
  hover.value = ''
  emit('pick', id)
}
function hoverArea(id: string, e: MouseEvent) {
  hover.value = id
  cursor.value = [
    Math.min(width.value - 170, Math.max(6, e.offsetX + 16)),
    Math.min(height.value - 80, Math.max(6, e.offsetY + 18)),
  ]
}
function clear() {
  armed.value = ''
  if (props.active) emit('pick', '')
}
onMounted(() => {
  group
    .filter((e) => e.type !== 'dblclick' && (!e.ctrlKey || e.type === 'wheel') && !e.button)
    .clickDistance(4)
    .on('zoom', onZoom)
  select(svg.value!).call(group).on('dblclick.zoom', null)
  resize = new ResizeObserver(layout)
  resize.observe(svg.value!)
  layout()
})
watch(
  () => props.origin?.id,
  () => {
    armed.value = ''
    hover.value = ''
    move(props.origin ? localView.value : home.value, 740)
  },
)
watch(
  () => props.shapes,
  (shapes) => {
    if (shapes.length && props.origin && !props.active) move(localView.value, 560)
  },
)
watch(
  () => props.active?.id,
  (id) => {
    if (id) focus(id)
  },
)
watch(
  () =>
    !!props.origin ||
    Math.abs(ratio.value - 1) > 0.13 ||
    Math.abs(view.value.x - home.value.x) > 50 ||
    Math.abs(view.value.y - home.value.y) > 50,
  (changed) => emit('zoomed', changed),
)
onBeforeUnmount(() => {
  resize?.disconnect()
  if (svg.value) select(svg.value).interrupt().on('.zoom', null)
})
defineExpose({ recenter, focus, clear })
</script>
<template>
  <div class="atlas" :class="{ localized: origin }">
    <svg
      class="land"
      ref="svg"
      width="100%"
      height="100%"
      aria-label="中国城市探索地图"
      @click="clear"
      @mouseleave="hover = ''"
    >
      <defs>
        <pattern
          id="paint"
          patternUnits="userSpaceOnUse"
          :x="homeBounds[0] - 1"
          :y="homeBounds[1] - 1"
          :width="homeBounds[2] - homeBounds[0] + 2"
          :height="homeBounds[3] - homeBounds[1] + 2"
        >
          <image
            :href="mountains"
            :width="homeBounds[2] - homeBounds[0] + 2"
            :height="homeBounds[3] - homeBounds[1] + 2"
            preserveAspectRatio="none"
          />
        </pattern>
      </defs>
      <g :transform="view.toString()" fill-rule="evenodd" stroke-linejoin="round">
        <g class="provinces">
          <path :d="country!.outline" class="rim" />
          <path
            v-if="!origin"
            :d="country!.outline"
            fill="none"
            stroke="#fffcde"
            stroke-width="4"
            vector-effect="non-scaling-stroke"
          />
          <g
            v-for="(s, i) in country!.shapes"
            :key="s.id"
            class="province"
            @dblclick.stop="cityBackground(s.id, $event)"
          >
            <path :d="s.path" :fill="origin ? '#d5dfcf' : palette[colors[s.id] ?? i % 6]" />
            <path :d="s.path" class="wash" fill="url(#paint)" />
          </g>
          <path class="coast" :d="country!.outline" />
        </g>
        <g v-if="origin">
          <path
            v-for="a in areas"
            :key="a.id"
            class="county"
            :data-area="a.id"
            :aria-label="a.place.name"
            :class="{ muted: band !== -1 && a.place.band !== band }"
            :d="a.path"
            :fill="bands[a.place.band]"
            @click.stop="selectArea(a.id)"
            @mousemove="hoverArea(a.id, $event)"
            @mouseleave="hover = ''"
          />
          <path v-if="focusArea" :d="focusArea.path" class="selected-area" />
        </g>
      </g>
      <g v-if="!origin" class="city-names">
        <g
          v-for="p in cityPoints"
          :key="p.id"
          :data-city="p.id"
          :aria-label="p.name"
          role="button"
          :transform="'translate(' + p.x + ',' + p.y + ')'"
          class="city"
          :class="{ armed: armed === p.id, dot: p.dot }"
          @click.stop="arm(p.id, $event)"
          @dblclick.stop="emit('depart', p.id)"
        >
          <circle :r="isSmall ? 9 : 8" fill="transparent" />
          <circle class="bead" :r="p.dot ? 2.3 : isSmall ? 3.1 : 4" />
          <text v-if="!p.dot" :x="p.dx" :y="p.dy">{{ p.name }}</text>
          <title>{{ p.name }} · {{ isSmall ? '点按' : '双击' }}出发</title>
        </g>
      </g>
      <g v-else class="county-names" :font-size="areaFont">
        <text
          v-for="p in labels"
          :key="p.id"
          :x="p.x"
          :y="p.y"
          :opacity="band === -1 || lookup.get(p.id)?.band === band ? 1 : 0.29"
          @click.stop="selectArea(p.id)"
          @mousemove="hoverArea(p.id, $event)"
          @mouseleave="hover = ''"
        >
          {{ p.name }}
        </text>
        <g class="origin-marker" :transform="'translate(' + originScreen.join(',') + ')'">
          <ellipse rx="10" ry="4" fill="#214738" opacity=".23" />
          <path
            d="M0 0C-2-3-12-12-12-20a12 12 0 1 1 24 0C12-12 2-3 0 0Z"
            fill="#153f3c"
            stroke="white"
            stroke-width="2"
          />
          <circle cy="-20" r="4.7" fill="#fff9db" />
        </g>
      </g>
    </svg>
    <div
      v-if="armedPlace && !origin"
      class="armed-tip"
      :style="{
        left: Math.min(width - 105, Math.max(105, view.applyX(project(armedPlace.center)[0]))) + 'px',
        top: Math.max(66, view.applyY(project(armedPlace.center)[1])) + 'px',
      }"
    >
      <button @click="emit('depart', armed)">
        <MapPin :size="16" />从{{ short(armedPlace) }}出发<ArrowRight :size="16" />
      </button>
      <button @click="armed = ''" aria-label="关闭"><X :size="14" /></button>
    </div>
    <div
      v-if="hoverPlace && !active && !isSmall"
      class="hover-tip"
      :style="{ left: cursor[0] + 'px', top: cursor[1] + 'px' }"
    >
      <strong>{{ hoverPlace.name }}</strong><span
        >{{ km(hoverPlace.distance) }} km · {{ time(hoverPlace.minutes) }}</span
      >
    </div>
    <div
      v-if="active"
      class="anchor"
      :class="{ leftward: bubbleLeft }"
      :style="{ left: pin[0] + 'px', top: pin[1] + 'px' }"
    >
      <i class="pin-dot"></i><slot />
    </div>
    <div class="map-controls">
      <button class="tool" aria-label="复位地图" title="复位地图" @click="recenter()">
        <Scan :size="21" />
      </button>
      <div class="tool">
        <button title="放大" aria-label="放大" :disabled="view.k >= 85" @click="zoomBy(1.55)">
          <Plus :size="22" />
        </button>
        <button title="缩小" aria-label="缩小" :disabled="ratio <= 0.86" @click="zoomBy(0.645)">
          <Minus :size="22" />
        </button>
      </div>
    </div>
    <div class="scale">
      <span :style="{ width: scaleBar.width + 'px' }">{{ scaleBar.km }} km</span>
    </div>
    <div v-if="origin" class="legend">
      <button class="all-bands" :class="{ on: band === -1 }" @click="emit('filter', -1)">全部距离</button>
      <div class="swatches">
        <button
          v-for="(color, i) in bands"
          :key="color"
          :class="{ off: band !== -1 && band !== i }"
          :title="i * 50 + ' – ' + (i + 1) * 50 + ' 公里'"
          :aria-label="i * 50 + ' 至 ' + (i + 1) * 50 + ' 公里'"
          :aria-pressed="band === i"
          @click="emit('filter', band === i ? -1 : i)"
        >
          <i :style="{ background: color }"></i><span>{{ i * 50 }}</span>
        </button>
        <span>300 km</span>
      </div>
    </div>
    <div v-else class="instruction">
      <Mouse :size="16" /><span>双击城市出发</span><i></i><span>滚轮缩放</span><i></i><span>拖动地图</span>
    </div>
    <button
      v-if="!origin"
      class="compass"
      title="复位地图"
      aria-label="指北针，复位地图"
      @click="recenter()"
    >
      <svg viewBox="0 0 100 110">
        <circle cx="50" cy="60" r="34" fill="none" stroke="currentColor" stroke-width=".9" />
        <circle
          cx="50"
          cy="60"
          r="30"
          fill="none"
          stroke="currentColor"
          stroke-width="3"
          stroke-dasharray=".65 4.06"
        />
        <g v-for="a in [45, 135, 225, 315]" :key="a" :transform="'rotate(' + a + ' 50 60)'">
          <path d="M46 60L50 33 54 60" fill="#88744d" />
        </g>
        <g v-for="a in [0, 90, 180, 270]" :key="a" :transform="'rotate(' + a + ' 50 60)'">
          <path d="M42 60L50 17 58 60" stroke="currentColor" stroke-width=".8" fill="#fff4d9" />
          <path d="M50 60V17L58 60" :fill="a === 0 ? '#b3482b' : 'currentColor'" />
        </g>
        <circle cx="50" cy="60" r="4" fill="#b3482b" stroke="#fff4d9" stroke-width="2" />
        <text
          text-anchor="middle"
          x="50"
          y="14"
          font-size="15"
          font-weight="bold"
          font-family="Georgia"
          fill="currentColor"
        >
          N
        </text>
      </svg>
    </button>
  </div>
</template>
