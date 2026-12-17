"""Assemble local-only photo cache, supplemental records and explicit coverage counts."""
from pathlib import Path
import hashlib,json,shutil,re
from PIL import Image,ImageStat
from concurrent.futures import ThreadPoolExecutor
ROOT=Path(__file__).resolve().parents[1]
m=ROOT/'素材'
work=ROOT/'.cache/photos'
cache=ROOT/'本地图库'
assets=ROOT/'public/photos'
cache.mkdir(exist_ok=True)
assets.mkdir(exist_ok=True)
def read(path):return json.loads(path.read_text('utf8'))
def save(path,data):
    path.write_text(json.dumps(data,ensure_ascii=False,separators=(',',':')),encoding='utf8')
guides=read(m/'县区旅游资料/nationwide-tourism.json')['counties']
locations=read(m/'地图和行政区划数据/locations.json')
towns={v['id']:v['name'] for v in locations['origins']}
additions={}
sources={}
city_food={}
seen={}
issues=[]
geo={}
def check(file):
    with Image.open(file) as im:
        im.load()
        assert im.width>120 and im.height>100
        return hashlib.sha256(file.read_bytes()).hexdigest()
def install(path,record,open_license=False):
    name=path.name
    target=(assets if open_license else cache)/name
    # Reuse the installed original after redundant staging files have been cleared.
    if not path.exists():path=target
    digest=hashlib.sha256(path.read_bytes()).hexdigest()
    if record.get('sha256'):assert record['sha256']==digest
    if digest in seen:return None
    if target!=path and (not target.exists() or hashlib.sha256(target.read_bytes()).hexdigest()!=digest):
        shutil.copyfile(path,target)
    sources[name]={k:record[k] for k in ('file','source','author','publisher','license','license_url','changes','source_image','photo_evidence','uploader') if record.get(k)}
    seen[digest]=name
    return ('@photos/' if open_license else '@local/')+name
def geographic(i,r,photo):
    region=guides[i]['full_name'].split()
    name=r.get('attraction') or r['caption']
    if r['precision']=='geocoded':
        geo[i]={'position':r['gcj02'],'precision':'地名匹配','source':r['source']}
    else:geo[i]={'position':r['gcj02'],'precision':'坐标落区','source':r['source']}
    return {'image':photo,'caption':r['caption'],'attraction':name,'source':r['source']}
def county_picture(i):
    # CC-licensed sources first, then captioned images of the county.
    path=work/'records'/(i+'.json')
    if path.exists():
        info=read(path)
        credit=info['credit']
        photo=install(work/'images'/credit['file'],credit,True)
        if photo:
            rec=info['photo']
            return {'image':photo,'caption':rec['image_caption'],'attraction':rec.get('attraction'),'source':rec['evidence']}
    path=work/'illustrations'/(i+'-cover.json')
    if path.exists():
        rec=read(path)
        photo=install(path.parent/rec['file'],rec)
        if photo:return {'image':photo,'caption':rec['caption'],'attraction':rec.get('attraction'),'source':rec['source']}
    path=work/'travel'/(i+'.json')
    if (work/'curated'/(i+'.json')).exists():path=work/'curated'/(i+'.json')
    if path.exists():
        r=read(path)
        photo=install(path.parent/r['file'],r)
        if photo:return geographic(i,r,photo)
    return None

def dish_photos():
    # City photos follow the dish's source, not its position in the list. County
    # records are kept separate so a homonym in another region cannot match.
    city, county = {}, {}
    for path in sorted((work/'dishes').glob('*.json')):
        data = read(path)
        image = install(path.parent/data['file'], data)
        if not image:
            continue
        if 'county' in data:
            county.setdefault(data['county'], {})[data['name']] = image
        else:
            city[data['source']] = image
    for p in locations['counties']:
        code = p['id']
        key = '5001' if p['parent_id'] == '5002' else p['parent_id']
        file = work/'flavors'/(key+'.json')
        if not guides[code]['food'] or not file.exists():
            continue
        for dish in guides[code]['food']:
            name = dish['name']
            if dish.get('image') or name in county.get(code, {}):
                continue
            for row in read(file):
                if row['name'] != name:
                    continue
                image = city.get(row['source']) or next((v.get('image') for v in city_food[key]
                    if v['source'] == row['source']), None)
                if image:
                    county.setdefault(code, {})[name] = image
                    break
    return {'city': city, 'county': county}

def main():
    original={i:row['cover_image'] for i,row in guides.items() if row.get('cover_image')}
    selected={i:m/f for i,f in original.items()}
    for i,path in selected.items():
        digest=hashlib.sha256(path.read_bytes()).hexdigest()
        if digest in seen:issues.append((i,seen[digest]))
        seen[digest]=path.name
    for i,g in guides.items():
        new={}
        if not g.get('cover_image'):
            photo=county_picture(i)
            if photo:
                new.update(photo)
                name=photo['image'].split('/')[-1]
                selected[i]=(cache if photo['image'].startswith('@local') else assets)/name
        f=work/'illustrations'/(i+'-food.json')
        if f.exists() and i not in ('150525','451228'):
            data=read(f)
            snack=install(f.parent/data['file'],data)
            if snack:
                new['snack']={'name':data['food'] or data['caption'],'image':snack,'source':data['source']}
        more=work/'travel'/(i+'.json')
        if more.exists() and new and new.get('image','').startswith('@photos/'):
            alt=read(more)
            img=install(more.parent/alt['file'],alt)
            if img:new['more']=geographic(i,alt,img)
        if new:additions[i]=new
    for f in (work/'flavors').glob('*.json'):
        city=f.stem
        if city not in towns:continue
        items=read(f)
        if f.with_suffix('.meta').exists():
            meta=read(f.with_suffix('.meta'))
            meta.update(publisher='特色谷',license='网站配图，复用授权未核实',source_image=meta['url'])
            img=install(f.parent/meta['file'],meta)
            for v in items:
                if v['name']==meta['name'] and img:v['image']=img
        city_food[city]=[{k:v[k] for k in ['name','source','image'] if k in v}for v in items[:6]]
    if len(selected) < .9*len(guides):
        raise RuntimeError('采集缓存不足，保留已有索引。请先检查 .cache/photos 下的采集结果。')
    dishes = dish_photos()
    check_files=set(selected.values())|{(cache if name.startswith(('snack-','place-','local-'))else assets)/name for name in sources}
    check_files.update(file for file in (m/'景点和小吃图片').glob('*') if file.suffix.lower() in ('.jpg','.png','.webp'))
    with ThreadPoolExecutor(5) as pool:
        hashes=list(pool.map(check,check_files))
    left={i:g['full_name'] for i,g in guides.items() if i not in selected}
    result={'total':len(guides),'with_county_photo':len(selected),'unique_county_photos':len({hashlib.sha256(f.read_bytes()).hexdigest()for f in selected.values()}),
        'percent':round(len(selected)*100/len(guides),2),'original':len(original),'extra':len(selected)-len(original),
        'images_checked':len(check_files),'distinct_images':len(set(hashes)),'city_snacks':len(city_food),
        'city_snack_photos':sum(any(v.get('image') for v in group) for group in city_food.values()),'duplicate_original':issues}
    print(result)
    save(ROOT/'public/atlas/guide-extra.json',{'additions':additions,'credits':sources,'foods':city_food,'dishPhotos':dishes})
    save(cache/'ready.json',{'local':True})
    save(cache/'景点坐标来源.json',{'attribution':'中国景点数据库，© OpenStreetMap contributors ODbL-1.0, Wikidata CC0','coordinate_system':'GCJ-02','data':geo})
    (ROOT/'图片覆盖报告.json').write_text(json.dumps(dict(result,missing=left),ensure_ascii=False,indent=2)+'\n',encoding='utf8')
    save(cache/'图片来源.json',sources)
if __name__=='__main__':main()
