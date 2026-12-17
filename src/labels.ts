import { project, short, type Point, type Place, type Destination, type Shape } from './geo'
import type { ZoomTransform } from 'd3-zoom'

export type Label = {
  id: string
  name: string
  x: number
  y: number
  dx: number
  dy: number
  dot?: boolean
}
type Box = [number, number, number, number]

function collides(a: Box, b: Box) {
  return a[0] < b[2] && a[2] > b[0] && a[1] < b[3] && a[3] > b[1]
}

export function cityLabels(
  projection: ZoomTransform,
  zoom: number,
  origins: Place[],
  w: number,
  h: number,
) {
  const result: Label[] = []
  const boxes: Box[] = []
  if (w > 760 && zoom < 1.16) {
    boxes.push([0, 0, Math.max(332, w * 0.304), h * 0.47], [w * 0.895, 0, w, Math.max(116, h * 0.158)])
  }
  const font = w <= 760 ? 11 : w < 1300 ? 13 : w >= 1700 ? 16 : 14
  // Provincial seats are listed first in the source. Reveal more as space opens up.
  const first = new Set<string>(),
    seats: Place[] = [],
    others: Place[] = []
  for (const city of origins) {
    if (first.has(city.parent_id)) others.push(city)
    else {
      first.add(city.parent_id)
      seats.push(city)
    }
  }
  const cities = [...seats, ...others]
  const gap = zoom < 1.4 ? 35 : zoom < 2.3 ? 17 : 4
  const seatPoints = seats.map((s) => projection.apply(project(s.center)))
  for (const [i, city] of cities.entries()) {
    const [x, y] = projection.apply(project(city.center))
    if (x < 0 || y < 0 || x > w || y > h) continue
    const name = short(city)
    const big = i < seats.length
    if (!big && zoom < 1.4 && name.length > 4) continue
    const width = (name.length * font) / 2 + 2
    const step = width + 5
    const neighbor =
      big && seatPoints.some(([px, py]) => px > x && px - x < step * 2 && Math.abs(py - y) < 21)
    const sign = neighbor ? -1 : 1
    const offsets = [
      [step * sign, 0],
      [-step * sign, 0],
      [0, -15],
      [0, 15],
      [step, -11],
      [-step, 11],
    ]
    let found = false
    const padding = big ? 1 : gap
    for (const [dx, dy] of offsets) {
      const box: Box = [
        Math.min(x - 5, x + dx - width),
        Math.min(y - 5, y + dy - font * 0.58),
        Math.max(x + 5, x + dx + width),
        Math.max(y + 5, y + dy + font * 0.58),
      ]
      const padded: Box = [box[0] - padding, box[1] - padding, box[2] + padding, box[3] + padding]
      if (
        box[0] < 1 ||
        box[2] > w - 1 ||
        box[1] < 1 ||
        box[3] > h - 1 ||
        boxes.some((b) => collides(b, padded))
      )
        continue
      result.push({ id: city.id, name, x, y, dx, dy })
      boxes.push(box)
      found = true
      break
    }
    if (!found && (big || zoom >= 1.5) && !boxes.some((b) => collides(b, [x - 5, y - 5, x + 5, y + 5]))) {
      result.push({ id: city.id, name, x, y, dx: 0, dy: 0, dot: true })
      boxes.push([x - 4, y - 4, x + 4, y + 4])
    }
  }
  return result
}

export type Area = Shape & { place: Destination }
export function countyLabels(
  projection: ZoomTransform,
  areas: Area[],
  origin: Point,
  w: number,
  h: number,
  font: number,
) {
  const [cx, cy] = projection.apply(origin)
  const boxes: Box[] = [[cx - 13, cy - 28, cx + 13, cy + 5]]
  const labels: Label[] = []
  for (const {
    center,
    id,
    place: { name },
  } of areas) {
    const [x, y] = projection.apply(center)
    const r = (name.length * font) / 2 + 2
    if (x < -r || x > w + r || y < 0 || y > h) continue
    const box: Box = [x - r, y - font * 0.65, x + r, y + font * 0.65]
    if (boxes.some((b) => collides(box, b))) continue
    boxes.push(box)
    labels.push({ id, name, x, y, dx: 0, dy: 0 })
  }
  return labels
}
