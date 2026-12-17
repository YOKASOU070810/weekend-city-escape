"""Download personal, local display cache. Restricted files are excluded from redistributable dist."""
from places import *
from urllib.parse import urlsplit
photos=work/'travel'
photos.mkdir(exist_ok=True)
details=work/'poi'
details.mkdir(exist_ok=True)
def wanted(i):
    return needed(i) and not (dest/(i+'-cover.json')).exists() and not (photos/(i+'.json')).exists()
def get_info(uid):
    path=details/(uid+'.json')
    if path.exists():return cp.read(path)
    data=json.loads(get(root+'/api/attractions/'+uid,.55))
    out=[{k:v.get(k) for k in ('url','title','author','license','license_url','width','height')} for v in data.get('images',[])]
    cp.put_json(path,out)
    return out
def simple(name,parts):
    short=norm(name)
    for prefix in parts:
        short=short.removeprefix(prefix)
        if len(prefix)>2:short=short.removeprefix(prefix[:-1])
    return re.sub('国家|森林公园|湿地公园|博物馆|纪念馆|风景名胜|自然保护区|公园|旅游度假村|度假区|文化园|旅游|景观','',short)
def choose(i,options):
    if not wanted(i):return 'existing'
    c=all_counties[i]
    parts=c['full_name'].split()
    other=[name for name in place_names if len(name)>=3 and name not in parts]
    candidates=[]
    for p in options:
        name=p['name']
        if any(name.startswith(n) for n in other):continue
        if any(k in name for k in ['中石化','烈士墓','公墓','基督教','停车场','宠物','烈士纪念碑']):continue
        if len(name)<=2 and not p['match'] and not p['level']:continue
        if len(simple(name,parts))<2 and not p['match'] and not any(k in name for k in parts):continue
        if p['precision']!='exact' and not p['match'] and not any(k in name for k in parts[1:]):p['score']-=25
        candidates.append(p)
    for p in sorted(candidates,key=lambda x:-x['score'])[:5]:
        if not wanted(i):return 'existing'
        try:
            entries=get_info(p['uid'])
        except Exception as e:continue
        pics=[]
        token=simple(p['name'],parts)
        for img in entries:
            url=img.get('url') or ''
            if not re.match(r'https://img[0-9]+\.baidu\.com/it/',url):continue
            title=img.get('title') or ''
            if forbid.search(title) or re.search(r'导览图|插画|矢量|路线图|效果图|游览图|设计图|招聘|户型|截图|明星|卡通|简笔画|PPT|导游图|作文|课件|设计素材|徽标|假山|水印|牌子|logo|手绘|商标|卡片|旅游图|攻略图|低价转让|股票|漫画|手抄报|地铁图|概念图|示范图|绘画|规划图|门票价格表',title,re.I):continue
            a,b=img.get('width'),img.get('height')
            if not a or not b or a<315 or b<205 or a/b>3.3 or a/b<.52:continue
            local=any(s in title or s.rstrip('区市县') in title and len(s.rstrip('区市县'))>=2 for s in parts[1:])
            if any(title.startswith(n) for n in other) and not local:continue
            if not local and p['precision']!='exact' and not p['match'] and not any(k in p['name'] for k in parts[1:]):continue
            good=bool(token and len(token)>=2 and token in norm(title)) or p['name'] in title
            if not good and not local and not p['match']:continue
            if not local and not good and title:continue
            score=18*good+12*local+10*(a>=650)+12*(1.15<=a/b<=2.25)
            pics.append((score,img))
        for score,img in sorted(pics,key=lambda x:-x[0])[:3]:
            try:
                raw=get(img['url'],.4,2_400_000)
                with cp.Image.open(cp.BytesIO(raw)) as image:
                    w,h=image.size
                    if w<310 or h<195 or w*h>10000000 or not cp.photo_pixels(image):continue
                    image.load()
                    suffix={'JPEG':'.jpg','PNG':'.png','WEBP':'.webp'}.get(image.format)
                    if not suffix:continue
                digest=sha256(raw).hexdigest()
                with lock:
                    if digest in used:continue
                    used.add(digest)
                fname='place-'+i+suffix
                data={'file':fname,'caption':p['name'],'attraction':p['match'],'license':img['license'] or '网络来源（未核实授权）',
                    'publisher':img['author'] or '中国景点数据库','source':root+'/a/'+p['uid'],'source_image':img['url'],'sha256':digest,
                    'width':w,'height':h,'title':img.get('title',''),'gcj02':p['coord'],'precision':p['precision']}
                cp.write_atomic(photos/fname,bytes(raw))
                cp.put_json(photos/(i+'.json'),data)
                return 'ok'
            except Exception:continue
    return 'empty'
place_names={s for c in all_counties.values() for s in c['full_name'].split()}
used={cp.read(p)['sha256'] for p in photos.glob('*.json')}
if __name__=='__main__':
    processed=set()
    stats=Counter()
    while True:
        files=sorted(catalog.glob('*.json'))
        items=[(i,v) for f in files for i,v in cp.read(f).items() if i not in processed and wanted(i) and v]
        items.sort(key=lambda pair: (any('atlasofchina.com/places/' in u for a in tourism[pair[0]]['attractions'] for u in a['sources']),-pair[1][0]['score']))
        if items:
            with ThreadPoolExecutor(max_workers=5) as pool:
                for i,status in zip(items,pool.map(lambda item:choose(*item),items)):
                    processed.add(i[0])
                    stats[status]+=1
                    if stats.total()%40==0:print(stats,flush=True)
        elif len(files)==30 or (work/'done').exists():break
        else:time.sleep(10)
    print(stats)
