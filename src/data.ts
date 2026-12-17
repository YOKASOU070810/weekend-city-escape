import { shallowRef } from 'vue'
import { distanceKm, type Atlas, type Place, type Shape } from './geo'

export type Photo = { image?: string; image_caption?: string }
export type Item = Photo & {
  name: string
  level?: string
  category?: string
  summary: string
  sources?: string[]
  gallery?: Photo[]
  city?: string
}
export type Guide = {
  county_name: string
  full_name: string
  description?: string
  description_sources?: string[]
  attractions: Item[]
  food: Item[]
  cover_image?: string
  cover_caption?: string
}
export type Credit = {
  file: string
  author?: string
  publisher?: string
  license?: string
  license_url?: string
  source: string
  source_image?: string
  changes?: string
}
type Snack = { name: string; source: string; image?: string }
type Scene = { image?: string; caption?: string; source?: string; attraction?: string }
type Supplement = {
  additions: Record<string, Scene & { snack?: Snack; more?: Scene }>
  credits: Record<string, Credit>
  foods: Record<string, Snack[]>
  dishPhotos?: {
    city: Record<string, string>
    county: Record<string, Record<string, string>>
  }
}
export type Forecast = {
  county_id: string
  weather: string
  weather_code: number
  date: string
  low_c: number | null
  high_c: number | null
}
type Locations = { origins: Place[]; counties: Place[] }
export const materials = './素材/'
let localGallery = false
export function pic(path?: string) {
  if (!path) return undefined
  if (path.startsWith('@local/')) {
    const file = path.slice(7)
    return localGallery ? './本地图库/' + file : credits.value[file]?.source_image
  }
  return path.startsWith('@photos/') ? './' + path.slice(1) : materials + path
}
export const locations = shallowRef<Locations>({ origins: [], counties: [] })
export const guides = shallowRef<Record<string, Guide>>({})
export const weather = shallowRef<Record<string, Forecast>>({})
export const credits = shallowRef<Record<string, Credit>>({})
export const official = shallowRef<Record<string, string>>({})
export const country = shallowRef<Atlas>()
export const forecastDate = shallowRef('')
export const travelError = shallowRef(false)
const provinceCache = new Map<string, Promise<Atlas>>()
type ProvinceIndex = Record<string, { name: string; file: string }>
let index: ProvinceIndex

async function json<T>(path: string): Promise<T> {
  const response = await fetch(path)
  if (!response.ok) throw Error(path + ' ' + response.status)
  return response.json()
}
export async function loadMap() {
  const [areas, points, lookup] = await Promise.all([
    json<Atlas>('./atlas/country.json'),
    json<Locations>(materials + '地图和行政区划数据/locations.json'),
    json<ProvinceIndex>('./atlas/index.json'),
  ])
  index = lookup
  locations.value = points
  country.value = areas
}
export async function loadGuides() {
  travelError.value = false
  try {
    const [main, links, photos, extra, offline] = await Promise.all([
      json<{ counties: Record<string, Guide> }>(materials + '县区旅游资料/nationwide-tourism.json'),
      json<{ county_id: string; official_url: string }[]>(materials + '县区旅游资料/tourism.json'),
      json<Credit[]>(materials + '景点和小吃图片/image-credits.json'),
      json<Supplement>('./atlas/guide-extra.json'),
      json<{ local: boolean }>('./本地图库/ready.json').catch(() => ({ local: false })),
    ])
    localGallery = offline.local
    credits.value = { ...Object.fromEntries(photos.map((p) => [p.file, p])), ...extra.credits }
    enrich(main.counties, extra)
    guides.value = main.counties
    official.value = Object.fromEntries(links.map((p) => [p.county_id, p.official_url]))
  } catch (err) {
    travelError.value = true
    console.error(err)
  }
}
function enrich(data: Record<string, Guide>, extra: Supplement) {
  const cities = new Map(locations.value.origins.map((c) => [c.id, c]))
  for (const place of locations.value.counties) {
    const id = place.id
    const g = data[id]
    const row = extra.additions[id]
    const city = cities.get(place.parent_id)
    const location = [...new Set(place.full_name.split(' ').slice(0, -1))]
      .join('')
      .replace(/重庆城区|重庆郊县/, '')
    if (row?.image) {
      g.cover_image = row.image
      g.cover_caption = row.caption
      for (const scene of [row, row.more]) {
        if (!scene?.attraction || !scene.image) continue
        const known = g.attractions.find((a) => a.name === scene.attraction)
        const item: Item = known || {
          name: scene.attraction,
          summary: location + ' · ' + place.name,
          sources: scene.source ? [scene.source] : [],
        }
        if (item.image) {
          item.gallery = [...(item.gallery || []), { image: scene.image, image_caption: scene.caption }]
        } else {
          item.image = scene.image
          item.image_caption = scene.caption
        }
        if (!known) {
          if (scene === row) g.attractions.unshift(item)
          else g.attractions.push(item)
        }
      }
    }
    if (row?.snack) {
      const s = row.snack
      const known = g.food.find((a) => a.name === s.name)
      if (known) known.image = s.image
      else
        g.food.push({
          name: s.name,
          summary: place.name + '的地方风味。',
          sources: [s.source],
          image: s.image,
        })
    }
    // An area-wide suggestion is deliberately distinct from a local specialty.
    const key = place.parent_id === '5002' ? '5001' : place.parent_id
    const foods = extra.foods[key]
    const area = key === '5001' ? '重庆市' : city?.name
    if (!g.food.length && foods && area) {
      const prefix = place.name.replace(/(?:县|区|市)$/, '')
      const relevant = foods.filter((s) => prefix.length > 1 && s.name.startsWith(prefix))
      const picks = [...new Set([...foods.filter((s) => s.image), ...relevant, ...foods])].slice(0, 2)
      g.food = picks.map((s) => ({
        name: s.name,
        image: s.image ?? extra.dishPhotos?.city[s.source],
        city: area,
        summary: area + ' · 地方小吃',
        sources: [s.source],
      }))
    } else if (g.food.length) {
      // Preserve the original order in both the bubble and the guide when filling photo gaps.
      g.food = sortedItems(g.food)
      for (const item of g.food) {
        if (!item.image) item.image = extra.dishPhotos?.county[id]?.[item.name]
      }
    }
    if (!g.description) {
      const points = g.attractions.slice(0, 2).map((a) => '「' + a.name + '」')
      let text = place.name + '位于' + location
      if (city && !city.name.startsWith('重庆') && city.name !== place.name) {
        const diff = distanceKm(city.center, place.center)
        const dx = (place.center[0] - city.center[0]) * Math.cos((place.center[1] * Math.PI) / 180)
        const angle = Math.atan2(place.center[1] - city.center[1], dx)
        const direction = ['东', '东北', '北', '西北', '西', '西南', '南', '东南'][
          (Math.round((angle * 4) / Math.PI) + 8) % 8
        ]
        if (city.name.endsWith('市')) {
          const bearing = direction.length === 1 ? '以' + direction : direction + '方向'
          text +=
            diff > 5 ? '，在市中心' + bearing + '约 ' + Math.round(diff) + ' 公里处' : '，靠近城市中心'
        }
      }
      g.description =
        text + '。' + (points.length ? '周末来这里，可以从' + points.join('、') + '逛起。' : '')
    }
  }
}
export async function loadForecast() {
  try {
    const data = await json<{ forecast_date: string; records: Forecast[] }>(
      materials + '次日天气/weather.json',
    )
    forecastDate.value = data.forecast_date
    weather.value = Object.fromEntries(data.records.map((p) => [p.county_id, p]))
  } catch (err) {
    console.warn('天气数据加载失败', err)
  }
}
export async function boundaries(counties: Place[]): Promise<Shape[]> {
  const ids = new Set(counties.map((p) => p.id))
  const provinces = [...new Set(counties.map((p) => p.id.slice(0, 2) + '0000'))]
  const loaded = await Promise.all(
    provinces.map((code) => {
      if (!provinceCache.has(code)) {
        const pending = json<Atlas>('./atlas/' + index[code].file).catch((error) => {
          provinceCache.delete(code)
          throw error
        })
        provinceCache.set(code, pending)
      }
      return provinceCache.get(code)!
    }),
  )
  return loaded.flatMap((a) => a.shapes.filter((s) => ids.has(s.id)))
}
export const sortedItems = (items: Item[]) =>
  [...items].sort((a, b) => Number(!!b.image) - Number(!!a.image))
export function tomorrow() {
  return new Date(Date.now() + (24 + 8) * 3600_000).toISOString().slice(0, 10)
}
