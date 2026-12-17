"""Download photos for the snacks already shown on the site, with per-dish attribution."""
from hashlib import sha256
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed
from collections import Counter
from urllib.parse import urlsplit
import re
from flavors import foods, get, cp, ROOT, work, tourism, all_counties

out = work / 'dishes'
out.mkdir(exist_ok=True)
source_data = cp.read(ROOT / 'public/atlas/guide-extra.json')
city_lookup = {p.stem:cp.read(p) for p in foods.glob('*.json')}

def selected():
    """Keep the original two choices for each county, including its local preference."""
    jobs = {}
    for code, place in all_counties.items():
        key = place['parent_id']
        if key == '5002':
            key = '5001'
        local = tourism[code]['food']
        extra = source_data['additions'].get(code, {}).get('snack')
        if local or extra:
            for dish in local:
                if dish.get('image') or (extra and dish['name']==extra['name']):
                    continue
                item = next((v for v in city_lookup.get(key, []) if v['name']==dish['name']), None)
                if item:
                    jobs[item['source']] = item
            continue
        data = source_data['foods'].get(key, [])
        prefix = re.sub(r'(县|市|区)$', '',place['name'])
        related = [v for v in data if len(prefix)>1 and v['name'].startswith(prefix)]
        picks = [v for v in data if v.get('image')] + related + data
        for item in list({v['source']:v for v in picks}.values())[:2]:
            if item.get('image'):
                continue
            rec = next(v for v in city_lookup[key] if v['source']==item['source'] and v['name']==item['name'])
            jobs[rec['source']] = rec
    return {
        'dish-' + Path(urlsplit(source).path).stem: {
            'name': item['name'], 'source': source, 'source_image': item['url'], 'publisher': '特色谷'
        }
        for source, item in jobs.items()
    }

def store_photo(token, data):
    meta = out / (token+'.json')
    if meta.exists():
        record = cp.read(meta)
        if (record['source_image'] == data['source_image'] and
                ((out / record['file']).exists() or (ROOT/'本地图库'/record['file']).exists())):
            return 'cached'
    raw = get(data['source_image'], .32, 4_500_000)
    digest = sha256(raw).hexdigest()
    if data.get('sha256') and data['sha256'] != digest:
        raise ValueError('reviewed image changed')
    with cp.Image.open(cp.BytesIO(raw)) as im:
        if im.width < 125 or im.height < 105 or im.width * im.height > 24_000_000 or not .42 < im.width / im.height < 3:
            raise ValueError('dimensions')
        extension = {'JPEG':'.jpg', 'WEBP':'.webp', 'PNG':'.png'}[im.format]
        im.load()
        if not data.get('sha256') and not cp.photo_pixels(im):
            raise ValueError('content')
    name = 'snack-' + token + extension
    cp.write_atomic(out/name,bytes(raw))
    cp.put_json(meta,dict(data, file=name, license='网站配图，复用授权未核实', sha256=digest))
    return 'ok'

def download(token, item):
    try:
        return store_photo(token,item)
    except Exception as e:
        print('Missing',item['name'],item['source'],type(e).__name__,str(e)[:95], flush=True)
        return 'failed'

if __name__=='__main__':
    jobs = selected()
    jobs.update(cp.read(ROOT/'scripts/food-sources.json'))
    print(len(jobs), 'snacks to check', flush=True)
    counts = Counter()
    with ThreadPoolExecutor(max_workers=4) as pool:
        for i,task in enumerate(as_completed(pool.submit(download, token, item) for token,item in jobs.items()),1):
            counts[task.result()] += 1
            if i%40==0:
                print(i,counts,flush=True)
    print(counts,flush=True)
