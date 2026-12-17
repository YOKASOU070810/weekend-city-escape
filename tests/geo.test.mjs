import assert from 'node:assert/strict'
import test from 'node:test'
import { readFileSync, existsSync } from 'node:fs'
import { nearby, project, distanceKm } from '../src/geo.ts'
const read = (p) => JSON.parse(readFileSync(p, 'utf8'))
const { origins, counties } = read('素材/地图和行政区划数据/locations.json')
const docs = read('素材/县区旅游资料/nationwide-tourism.json').counties
const demos = read('素材/距离和用时所需资料/demo-counties.json').groups

test('Every origin can open at least one destination with geometry and travel data', () => {
  assert.equal(origins.length, 353)
  assert.equal(counties.length, 2820)
  const ids = new Set()
  const catalog = read('public/atlas/index.json')
  for (const item of Object.values(catalog)) {
    const shapes = read('public/atlas/' + item.file).shapes
    for (const s of shapes) {
      assert.ok(!ids.has(s.id))
      ids.add(s.id)
      assert.ok(s.path.startsWith('M') && s.path.endsWith('Z') && !s.path.includes('NaN'))
      assert.ok(s.center.every(Number.isFinite) && s.size > 0)
      assert.ok(s.box[0] < s.box[2] && s.box[1] < s.box[3])
    }
  }
  assert.equal(ids.size, counties.length)
  for (const p of counties) {
    assert.ok(ids.has(p.id) && docs[p.id].attractions.length)
    assert.ok(project(p.center).every(Number.isFinite))
  }
  for (const origin of origins) {
    const found = nearby(origin, counties)
    assert.ok(found.length, origin.name)
    assert.ok(found.every((c) => c.distance <= 300 && c.minutes <= 225 && c.band >= 0 && c.band < 6))
  }
})
test('All 402 sample distances, times and identifiers match', () => {
  for (const [name, count] of [
    ['天津', 216],
    ['南昌', 186],
  ]) {
    const group = demos[name]
    const results = nearby(group.origin, counties)
    assert.equal(results.length, count)
    const known = new Map(group.counties.map((c) => [c.id, c]))
    for (const d of results) {
      const expected = known.get(d.id)
      assert.ok(Math.abs(d.distance - expected.distance_km) < 0.00501)
      assert.equal(d.minutes, expected.estimated_minutes)
    }
  }
})
test('Unrounded boundary and zero distance', () => {
  const center = [0, 0]
  const candidates = [0, 50.01, 299.999, 300.001].map((d) => ({
    id: String(d),
    center: [0, ((d / 6371.0088) * 180) / Math.PI],
  }))
  const results = nearby({ center }, candidates)
  assert.deepEqual(
    results.map((x) => x.band),
    [0, 1, 5],
  )
  assert.equal(distanceKm(center, center), 0)
})
test('Full weather snapshot, local photos and image credits', () => {
  const data = read('素材/次日天气/weather.json')
  const forecast = new Set(data.records.map((f) => f.county_id))
  assert.equal(forecast.size, counties.length)
  assert.ok(
    data.records.every((f) => f.date === data.forecast_date && f.low_c != null && f.high_c >= f.low_c),
  )
  const extra = read('public/atlas/guide-extra.json')
  const credits = new Set([
    ...read('素材/景点和小吃图片/image-credits.json').map((v) => v.file),
    ...Object.keys(extra.credits),
  ])
  let count = 0
  function check(file) {
    if (!file) return
    const path = file.startsWith('@photos/')
      ? 'public/' + file.slice(1)
      : file.startsWith('@local/')
        ? '本地图库/' + file.slice(7)
        : '素材/' + file
    assert.ok(existsSync(path), path)
    assert.ok(credits.has(file.split('/').at(-1)), file)
  }
  for (const row of counties) {
    const d = docs[row.id],
      e = extra.additions[row.id]
    const cover = d.cover_image || e?.image
    if (cover) count++
    assert.ok(forecast.has(row.id))
    check(cover)
    check(e?.snack?.image)
    check(e?.more?.image)
    for (const v of [...d.food, ...d.attractions]) {
      check(v.image)
      for (const a of v.gallery ?? []) check(a.image)
    }
  }
  for (const group of Object.values(extra.foods)) for (const item of group) check(item.image)
  for (const photo of Object.values(extra.dishPhotos.city)) check(photo)
  for (const [id, food] of Object.entries(extra.dishPhotos.county)) {
    for (const [name, photo] of Object.entries(food)) {
      assert.ok(docs[id].food.some(item => item.name === name), id + ' ' + name)
      check(photo)
    }
  }
  assert.ok(count >= 0.9 * counties.length)
  assert.equal(count, read('图片覆盖报告.json').with_county_photo)
})

test('Every county can also be found as a departure point, including remote places', () => {
  const names = read('public/atlas/names.json')
  const points = new Map(origins.map((o) => [o.id, o]))
  for (const county of counties) {
    assert.ok(names[county.id]?.[0])
    assert.ok(!points.has(county.id))
    if (county.name === county.full_name.split(' ').at(-2)) {
      const equivalent = points.get(county.parent_id)
      assert.equal(county.name, equivalent.name)
      assert.ok(distanceKm(equivalent.center, county.center) <= 300)
    } else {
      assert.ok(nearby(county, counties).some((p) => p.id === county.id && p.distance === 0))
    }
  }
})
