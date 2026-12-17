"""Supplemental prefecture-level snacks, kept distinct from county-specific records."""
from encyclopedia import *
from urllib.parse import urljoin
from lxml import html
from hashlib import sha256
site='https://www.tesegu.com'
foods=work/'flavors'
foods.mkdir(exist_ok=True)
def entries():
    source=ROOT/'.cache/food_list.html'
    if not source.exists():source.write_bytes(get(site+'/techan/city/'))
    doc=html.fromstring(source.read_text(encoding='utf8'))
    codes=cp.read(cp.ROOT/'地图和行政区划数据/locations.json')['origins']
    lookup={}
    for el in doc.xpath('//div[@class="citys"]/a[1]'):
        town=el.text_content().strip()
        if len(town)>=2:
            matches=[q for q in codes if q['name'].startswith(town) and q['parent_id'] not in ('81','82')]
            if len(matches)==1:lookup[matches[0]['id']]=(town,urljoin(site,el.get('href')))
    for name,code in [('北京','1101'),('上海','3101'),('天津','1201'),('重庆','5001')]:
        p=doc.xpath('//a[@title="'+name+'特产"]/@href')
        if p:lookup[code]=(name,urljoin(site,p[0]))
    return lookup
def process(entry):
    i,(name,u)=entry
    file=foods/(i+'.json')
    if file.exists():return 'cached'
    for attempt in range(3):
        try:
            x=get(u,.56).decode('utf-8')
            d=html.fromstring(x)
            if not x or name not in d.xpath('//title/text()')[0]:return 'wrong title'
            tabs=d.xpath('//div[@class="tim"]')
            keys=tabs[0].getparent().getparent().xpath('./div[1]//li/text()')
            if '小吃' not in keys:return 'no category'
            photos=[]
            for el in tabs[keys.index('小吃')].xpath('.//ul[@class="list9"]/li/a'):
                title=el.xpath('./div[@class="tit"]/text()')
                imgs=el.xpath('.//img/@src')
                if not title or not imgs or not re.fullmatch(r'[\u4e00-\u9fff]{2,12}',title[0]) or not imgs[0].startswith('/public/'):continue
                photos.append({'name':title[0],'source':urljoin(site,el.get('href')),'url':urljoin(site,imgs[0])})
            if not photos:return 'no snacks'
            cp.put_json(file,photos)
            return 'ok'
        except Exception as e:
            time.sleep(4)
            status=str(e)[:40]
    return status
def photo(file):
    for p in cp.read(file)[:3]:
        try:
            blob=get(p['url'],.55,500000)
            with cp.Image.open(cp.BytesIO(blob)) as image:
                if image.width<150 or not cp.photo_pixels(image):continue
                ext={'JPEG':'.jpg','PNG':'.png','WEBP':'.webp'}[image.format]
                image.load()
            filename='snack-'+file.stem+ext
            cp.write_atomic(foods/filename,bytes(blob))
            cp.put_json(file.with_suffix('.meta'),dict(p,file=filename,sha256=sha256(blob).hexdigest()))
            return 'ok'
        except Exception:continue
    return 'no picture'
if __name__=='__main__':
    places=entries()
    print('cities',len(places))
    with ThreadPoolExecutor(4) as pool:
        stats=Counter()
        for i,status in enumerate(pool.map(process,places.items())):
            stats[status]+=1
            if i%30==0:print(stats.most_common(6))
        print(stats.most_common(6))
        print(Counter(pool.map(photo,[f for f in foods.glob('*.json') if not f.with_suffix('.meta').exists()])))
