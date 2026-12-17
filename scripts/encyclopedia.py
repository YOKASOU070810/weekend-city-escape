"""Read public article illustrations, keeping captions and source URLs, no article text."""
from photos import *
import threading,random,requests
from urllib.parse import quote
from html import unescape
local=threading.local()
pages=work/'baike'
pages.mkdir(exist_ok=True)
bans={}
gates={}
lock=threading.Lock()
def get(url,pause=.48,limit=6_000_000):
    site=url.split('/')[2]
    with lock:
        eta=max(time.monotonic(),gates.get(site,0),bans.get(site,0))
        gates[site]=eta+pause
    time.sleep(max(0,eta-time.monotonic()))
    if not hasattr(local,'session'):
        local.session=requests.Session()
        local.session.headers.update({'User-Agent':cp.USER_AGENT})
    with local.session.get(url,timeout=(8,16),stream=True) as r:
        if r.status_code==429:
            retry=r.headers.get('Retry-After','30')
            bans[site]=time.monotonic()+(int(retry) if retry.isdecimal() else 60)
        r.raise_for_status()
        buf=bytearray()
        for part in r.iter_content(64*1024):
            buf.extend(part)
            if len(buf)>limit:raise ValueError('oversized')
        return buf

def descend(obj):
    if isinstance(obj,list):
        for e in obj:yield from descend(e)
    if isinstance(obj,dict):
        yield obj
        yield from descend(obj.get('children'))
def plain(notes):
    if isinstance(notes,str):
        try:notes=json.loads(notes)
        except ValueError:return notes
    return ''.join(k.get('text','') for k in descend(notes) if k.get('type')=='text').strip()

def parse(data,c,url):
    key='"VersionContent":'
    block=json.JSONDecoder().raw_decode(data,data.index(key)+len(key))[0]
    meta=re.search(r'<meta name="description" content="([^"]+)',data)
    intro=block.get('Subtitle','')+' '+(meta[1] if meta else '')
    prov,city,*_=c['full_name'].split()
    if c['name']!=block.get('Title') or (city[:2] not in intro and (names[c['name']]>1 or prov[:2] not in intro)):
        return {'source':url,'error':'region','subtitle':block.get('Subtitle','')}
    results={}
    def add(item,head=False):
        img={k.lower():v for k,v in item.items()}
        src=img.get('url','')
        if not re.match(r'^(?:https:)?//[\w.-]+\.byteimg\.com/',src):return
        if src.startswith('//'):src='https:'+src
        caption=plain(img.get('note')) or img.get('alt','')
        if src in results:
            if caption and not results[src]['caption']:results[src]['caption']=caption
            return
        results[src]={'url':src,'caption':caption,'w':img.get('width'),'h':img.get('height'),'head':head,
            'filename':img.get('name',''),'uploader':block.get('ImageMap',{}).get(img.get('id'),{}).get('UploaderName')}
    for item in block.get('HeadImageList') or []:add(item,True)
    for el in descend(json.loads(block.get('Content') or '[]')):
        if el.get('type') in ('block_image','image'):add(el.get('attrs') or {})
    return {'source':url,'subtitle':block.get('Subtitle',''),'photos':list(results.values())}
names=Counter(c['name'] for c in all_counties.values())
def collect(i):
    path=pages/(i+'.json')
    c=all_counties[i]
    url='https://www.baike.com/wiki/'+quote(c['name'])
    if path.exists():return 'exists'
    try:
        result=parse(get(url).decode('utf8'),c,url)
        cp.put_json(path,result)
        return result.get('error') or ('ok' if result['photos'] else 'empty')
    except Exception as e:return str(e).split(':')[0][:50]
if __name__=='__main__':
    ids=list(missing)
    random.Random(27).shuffle(ids)
    ids += list(all_counties.keys()-missing.keys())
    stats=Counter()
    with ThreadPoolExecutor(max_workers=5) as pool:
        for n,status in enumerate(pool.map(collect,ids)):
            stats[status]+=1
            if n%40==0:print(n,stats.most_common(8),flush=True)
    print(stats)
