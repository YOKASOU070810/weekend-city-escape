// Offline simplification preserves shared arcs within each layer.
// The raw GCJ-02 files remain untouched. Node >= 22.18 supports importing geo.ts.
import fs from 'node:fs'
import { topology } from 'topojson-server'
import { presimplify, simplify } from 'topojson-simplify'
import { feature, mesh } from 'topojson-client'
import polylabel from 'polylabel'
import { pinyin } from 'pinyin-pro'
import { project } from '../src/geo.ts'

const source = '素材/地图和行政区划数据/'
const out = 'public/atlas/'
fs.mkdirSync(out, { recursive: true })
const read = (path) => JSON.parse(fs.readFileSync(source + path, 'utf8'))
const save = (file, data) => fs.writeFileSync(out + file, JSON.stringify(data))
const { origins, counties } = read('locations.json')
save(
  'names.json',
  Object.fromEntries(
    [...origins, ...counties].map((p) => {
      const words = pinyin(p.name, { toneType: 'none', type: 'array', v: true })
      return [p.id, [words.join(''), words.map((w) => w[0]).join('')]]
    }),
  ),
)
if (process.argv.includes('--names')) process.exit(0)
const index = read('county-boundaries/index.json').provinces
const files = {}
for (const [key, entry] of Object.entries(index)) {
  const name = key + '.json'
  files[key] = { name: entry.name, file: name }
  build('county-boundaries/' + entry.file, name)
}
save('index.json', files)
build('provinces.geojson', 'country.json', true)

function build(file, target, national = false) {
  const data = read(file)
  const topo = simplify(presimplify(topology({ data })), national ? 0.00009 : 0.000008)
  const areas = feature(topo, topo.objects.data)
  const bounds = [Infinity, Infinity, -Infinity, -Infinity]
  const points = (ring) =>
    ring.map(project).map(([x, y]) => {
      bounds[0] = Math.min(bounds[0], x)
      bounds[1] = Math.min(bounds[1], y)
      bounds[2] = Math.max(bounds[2], x)
      bounds[3] = Math.max(bounds[3], y)
      return [+x.toFixed(2), +y.toFixed(2)]
    })
  const trace = (list) => 'M' + list.map((p) => p.join(',')).join(' ')
  const shapes = areas.features.map((f) => {
    const geometry = f.geometry
    const polys = geometry.type === 'MultiPolygon' ? geometry.coordinates : [geometry.coordinates]
    let size = -1,
      center
    const box = [Infinity, Infinity, -Infinity, -Infinity]
    const path = polys
      .map((polygon) => {
        const rings = polygon.map(points)
        for (const [x, y] of rings[0]) {
          box[0] = Math.min(x, box[0])
          box[1] = Math.min(y, box[1])
          box[2] = Math.max(x, box[2])
          box[3] = Math.max(y, box[3])
        }
        const pole = polylabel(rings, national ? 1 : 0.15)
        if (pole.distance > size) {
          center = pole.slice(0, 2)
          size = pole.distance
        }
        return rings.map((ring) => trace(ring) + 'Z').join('')
      })
      .join('')
    if (!center || size <= 0 || !Number.isFinite(size)) throw Error('Invalid area ' + f.id)
    return { id: String(f.id), path, center, size, box }
  })
  const outline = national
    ? mesh(topo, topo.objects.data, (a, b) => a === b)
        .coordinates.map((ring) => trace(points(ring)))
        .join('')
    : undefined
  console.log(target, shapes.length)
  save(target, { bounds, shapes, outline })
}
