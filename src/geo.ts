export type Point = [number, number]
export type Place = {
  id: string
  name: string
  full_name: string
  parent_id: string
  center: Point
}
export type Destination = Place & { distance: number; minutes: number; band: number }
export type Shape = {
  id: string
  path: string
  center: Point
  size: number
  box: [number, number, number, number]
}
export type Atlas = { shapes: Shape[]; bounds: [number, number, number, number]; outline?: string }
export const radius = 300
export const speed = 80
const R = 6371.0088
const deg = Math.PI / 180
// Albers equal-area conic, standard parallels 25°N and 47°N. Units in km.
const n = (Math.sin(25 * deg) + Math.sin(47 * deg)) / 2
const c = Math.cos(25 * deg) ** 2 + 2 * n * Math.sin(25 * deg)
export function project([lon, lat]: Point): Point {
  const rho = (R * Math.sqrt(c - 2 * n * Math.sin(lat * deg))) / n
  const theta = n * (lon - 105) * deg
  return [rho * Math.sin(theta), rho * Math.cos(theta) - 9000]
}
export function distanceKm([lon, lat]: Point, [x, y]: Point) {
  const a =
    Math.sin(((y - lat) * deg) / 2) ** 2 +
    Math.cos(lat * deg) * Math.cos(y * deg) * Math.sin(((x - lon) * deg) / 2) ** 2
  return 2 * R * Math.asin(Math.sqrt(Math.min(a, 1)))
}
export function nearby(origin: Place, counties: Place[]): Destination[] {
  return counties
    .flatMap((county) => {
      const distance = distanceKm(origin.center, county.center)
      if (distance > radius) return []
      return [
        {
          ...county,
          distance,
          minutes: Math.round((distance / speed) * 60),
          band: Math.max(0, Math.ceil(distance / 50) - 1),
        },
      ]
    })
    .sort((a, b) => a.distance - b.distance)
}
export const short = (city: Place) =>
  city.name === '重庆城区' ? '重庆' : city.name.replace(/(?:特别行政区|地区|市)$/, '')
export const region = (county: Place) => [...new Set(county.full_name.split(' ').slice(0, -1))].join(' · ')
export const time = (m: number) =>
  m === 0
    ? '不足 1 分钟'
    : [m >= 60 ? Math.floor(m / 60) + ' 小时' : '', m % 60 ? (m % 60) + ' 分钟' : '']
        .filter(Boolean)
        .join(' ')
export const km = (d: number) => d.toFixed(1).replace(/\.0$/, '')
export const bands = ['#35a897', '#8dcda0', '#d6df84', '#ffd375', '#f6a163', '#e67557']
