"""Nationwide collection, pooled source queries and resumable attribution records."""
import sys
import json
import time
import re
from pathlib import Path
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'.cache/libs'),str(ROOT/'素材')]
import collect_demo_area_photos as cp
import gzip
_request=cp.request
def decode_response(*args, **opts):
    data=_request(*args, **opts)
    return gzip.decompress(data) if data[:2]==b'\x1f\x8b' else data
cp.request=decode_response
from shapely.geometry import shape
work=ROOT/'.cache/photos'
cache=work/'api'
stage=work/'images'
stage.mkdir(exist_ok=True,parents=True)
cp.PAUSE_FILE=work/'retry-pauses.json'
cp.PAUSED_UNTIL.update(cp.read(cp.PAUSE_FILE,{}))
all_counties={p['id']:p for p in cp.read(cp.ROOT/'地图和行政区划数据/locations.json')['counties']}
tourism=cp.read(cp.ROOT/cp.DATA_DIR/'nationwide-tourism.json')['counties']
missing={i:p for i,p in all_counties.items() if not tourism[i].get('cover_image')}
existing=cp.read(cp.ROOT/cp.IMAGE_DIR/'image-credits.json')
def saved():
    return [cp.read(p) for p in (work/'records').glob('*.json')]
def needed(i):
    return i in missing and not (work/'records'/(i+'.json')).exists()
def discover_atlas(item):
    cid,county=item
    for entry in tourism[cid]['attractions']:
        if not needed(cid):return
        for url in entry.get('sources',[]):
            if url.startswith('https://www.atlasofchina.com/places/'):
                if cp.atlas_photo(cid,(entry['name'],url),stage):return
def atlas():
    todo=[p for p in missing.items() if needed(p[0]) and any('atlasofchina.com/places/' in u for a in tourism[p[0]]['attractions'] for u in a['sources'])]
    with ThreadPoolExecutor(max_workers=4) as pool:
        for n,_ in enumerate(pool.map(discover_atlas,todo)):
            if n%40==0:print(n,len(todo),'total records',len(saved()),flush=True)
def wiki(mode):
    from dataclasses import asdict
    polygons={str(f['id']):shape(f['geometry']) for file in (cp.ROOT/'地图和行政区划数据/county-boundaries').glob('*.geojson') for f in cp.read(file)['features']}
    duplicates=Counter(x['name'] for x in all_counties.values())
    used={cp.title_key(x['original']) for x in existing+[r['credit']for r in saved()] if x.get('original')}
    # Process areas with no available Atlas pages first.
    todo=sorted([i for i in missing if needed(i)],key=lambda i:any('atlasofchina.com/places/' in u for a in tourism[i]['attractions'] for u in a['sources']))
    for n,part in enumerate(cp.batches(todo,35)):
        group={i:missing[i] for i in part if needed(i)}
        if not group:continue
        if mode=='county':
            names=[]
            for c in group.values():
                nm=c['name']
                if duplicates[nm]>1:nm+=' ('+c['full_name'].split()[-2]+')'
                names.append(nm)
            pages=cp.wikipedia(names,cache)
            opts=cp.county_candidates(group,pages,polygons,duplicates)
        elif mode=='places':
            names=[a['name'] for i in group for a in tourism[i]['attractions'][:4]]
            opts=cp.attraction_candidates(group,tourism,cp.wikipedia(names,cache),polygons)
        else:
            opts=cp.geotagged_candidates(group,polygons,cache)
        cp.put_json(work/(mode+'-'+str(n)+'.json'),{k:[asdict(c) for c in v] for k,v in opts.items()})
        meta=cp.commons_metadata([c.title for lst in opts.values() for c in lst[:3]],cache)
        print(mode,n,len(group),'options',len(opts),'metadata',len(meta),flush=True)
        with ThreadPoolExecutor(max_workers=2) as pool:
            list(pool.map(lambda i:cp.download_one(i,opts[i][:3],meta,stage,used) if needed(i) else None,list(opts)))
        print('saved', len(saved()),flush=True)
        wait=max(cp.PAUSED_UNTIL.values(),default=0)-time.time()
        if wait>0:time.sleep(wait+1)
if __name__=='__main__':
    if sys.argv[1]=='atlas':atlas()
    else:wiki(sys.argv[1])
