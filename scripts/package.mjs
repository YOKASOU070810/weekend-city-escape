import { cpSync, mkdirSync } from 'node:fs'
import { dirname } from 'node:path'
// Ship only data read by the website, retaining the supplied relative paths.
for (const name of [
  '地图和行政区划数据/locations.json',
  '次日天气/weather.json',
  '县区旅游资料/nationwide-tourism.json',
  '县区旅游资料/tourism.json',
  '景点和小吃图片',
]) {
  const src = '素材/' + name
  mkdirSync(dirname('dist/' + src), { recursive: true })
  cpSync(src, 'dist/' + src, { recursive: true, filter: (f) => !/\.(py|txt)$/.test(f) })
}
cpSync('启动网站.cmd', 'dist/启动网站.cmd')
cpSync('serve.py', 'dist/serve.py')
cpSync('node_modules/@fontsource/ma-shan-zheng/LICENSE', 'dist/font-license.txt')
