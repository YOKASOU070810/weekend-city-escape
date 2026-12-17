import type { Point } from './geo'
import type { Forecast } from './data'
import { tomorrow } from './data'

const codes: Record<number, string> = {
  0: '晴',
  1: '晴间多云',
  2: '多云',
  3: '阴',
  45: '雾',
  48: '雾凇',
  51: '毛毛雨',
  53: '毛毛雨',
  55: '毛毛雨',
  56: '冻毛毛雨',
  57: '冻毛毛雨',
  61: '小雨',
  63: '中雨',
  65: '大雨',
  66: '冻雨',
  67: '冻雨',
  71: '小雪',
  73: '中雪',
  75: '大雪',
  77: '米雪',
  80: '阵雨',
  81: '阵雨',
  82: '强阵雨',
  85: '阵雪',
  86: '强阵雪',
  95: '雷雨',
  96: '雷雨伴冰雹',
  99: '雷雨伴冰雹',
}
// Inverse of the GCJ-02 conversion in the supplied weather collector, by iteration.
export function forecastPoint([lon, lat]: Point): Point {
  let lng = lon,
    north = lat
  const { PI: pi, sin, cos, sqrt, abs } = Math
  for (let i = 0; i < 2; i++) {
    const x = lng - 105,
      y = north - 35
    const shared = ((20 * sin(6 * x * pi) + 20 * sin(2 * x * pi)) * 2) / 3
    let dy = -100 + 2 * x + 3 * y + 0.2 * y * y + 0.1 * x * y + 0.2 * sqrt(abs(x))
    dy +=
      shared +
      ((20 * sin(y * pi) + 40 * sin((y * pi) / 3) + 160 * sin((y * pi) / 12) + 320 * sin((y * pi) / 30)) *
        2) /
        3
    let dx = 300 + x + 2 * y + 0.1 * x * x + 0.1 * x * y + 0.1 * sqrt(abs(x))
    dx +=
      shared +
      ((20 * sin(x * pi) + 40 * sin((x * pi) / 3) + 150 * sin((x * pi) / 12) + 300 * sin((x * pi) / 30)) *
        2) /
        3
    const rad = (north * pi) / 180,
      e = 0.006693421622965943,
      scale = 1 - e * sin(rad) ** 2
    lng = lon - (dx * 180 * sqrt(scale)) / (6378245 * cos(rad) * pi)
    north = lat - (dy * 180 * scale ** 1.5) / (6378245 * (1 - e) * pi)
  }
  return [lng, north]
}
export type Update = Forecast & { fetched: number; now: string; temp: number; observed: string }
const pending = new Map<string, Promise<Update>>()
const cache = new Map<string, Update>()
export function fresh(id: string) {
  const record = cache.get(id)
  if (record?.date === tomorrow() && Date.now() - record.fetched < 600_000) return record
}
export function liveForecast(id: string, center: Point, force = false): Promise<Update> {
  const old = fresh(id)
  if (!force && old) return Promise.resolve(old)
  const inProgress = pending.get(id)
  if (inProgress) return inProgress
  const [lng, lat] = forecastPoint(center)
  const url = new URL('https://api.open-meteo.com/v1/forecast')
  url.search = new URLSearchParams({
    longitude: lng.toFixed(5),
    latitude: lat.toFixed(5),
    timezone: 'Asia/Shanghai',
    forecast_days: '2',
    current: 'weather_code,temperature_2m',
    daily: 'weather_code,temperature_2m_min,temperature_2m_max',
  }).toString()
  const controller = new AbortController()
  const timeout = setTimeout(() => controller.abort(), 8500)
  const request = fetch(url, { signal: controller.signal, cache: 'no-store' })
    .then(async (r) => {
      if (!r.ok) throw Error('weather ' + r.status)
      const { daily, current } = await r.json()
      const date = tomorrow(),
        t = daily.time.indexOf(date)
      const high = daily.temperature_2m_max[t],
        low = daily.temperature_2m_min[t],
        code = daily.weather_code[t]
      if (
        t < 0 ||
        !codes[code] ||
        !codes[current.weather_code] ||
        ![high, low, current.temperature_2m].every(Number.isFinite) ||
        high < low
      )
        throw Error('Invalid forecast')
      const record: Update = {
        county_id: id,
        weather: codes[code],
        weather_code: code,
        date,
        low_c: low,
        high_c: high,
        observed: current.time.slice(11, 16),
        fetched: Date.now(),
        now: codes[current.weather_code],
        temp: current.temperature_2m,
      }
      cache.set(id, record)
      return record
    })
    .finally(() => {
      pending.delete(id)
      clearTimeout(timeout)
    })
  pending.set(id, request)
  return request
}
