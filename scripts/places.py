"""Retrieve public POI candidate coordinates. Match only within the supplied GCJ-02 polygons."""
from pictures import *
from shapely import STRtree, Point
from shapely.geometry import shape
catalog=work/'geo'
catalog.mkdir(exist_ok=True)
root='https://mapi.aabb.live'
def collect_province(file):
    code=file.stem
    shapes={str(f['id']):shape(f['geometry']) for f in cp.read(file)['features']}
    graph=STRtree(list(shapes.values()))
    keys=list(shapes)
    results={i:{} for i in keys}
    api=root+'/api/attractions?province='+code+'&coord=gcj02&page_size=200&has_image=true&page='
    path=catalog/file.with_suffix('.json').name
    if path.exists():return
    for page in range(1,65):
        items=None
        for t in range(4):
            try:
                items=json.loads(get(api+str(page),.65))
                break
            except Exception as e:
                print(code,page,str(e)[:75],flush=True)
                time.sleep(7*(t+1))
        if not items:break
        for p in items['items']:
            if p['coord_precision']=='admin_centroid' or p['coord_system']!='gcj02' or not p['lng'] or not p['lat']:continue
            point=Point(p['lng'],p['lat'])
            rows=graph.query(point,predicate='within')
            if len(rows)!=1:continue
            i=keys[rows[0]]
            data=all_counties[i]
            prov,city,county=data['full_name'].split()
            labels=(p['admin_path'] or '').split('/')
            if len(labels)>2 and labels[2] and labels[2]!=county:continue
            name=p['name'].strip()
            if not re.search('[\u4e00-\u9fff]',name) or len(name)<2 or forbid.search(name):continue
            if re.search(r'^(?:无名|未命名|公共|厕所|入口|出口|凉亭|观景台|公园|广场|休息|停车|亭子|售票|商店|服务|健身|墓地|墓园|车站|公交|游客中心|张三|人民公园$|滨河公园$|森林公园$|基督教堂$|清真寺$|天主教堂$|烈士陵园$|革命烈士陵园$)|(?:公厕|车站|停车场|售票处|服务区|酒店|办事处|纪念碑|小学|中学|陵园|墓园|汽车站|旅馆|卫生间|厕所|宾馆|收费站|派出所|出入口|路口)$',name):continue
            if not (p['cover'] or '').startswith('https://'):continue
            def comparable(v):
                v=norm(v)
                for prefix in [prov,city,county]:
                    v=v.removeprefix(prefix)
                return v
            a=comparable(name)
            match=next((item['name'] for item in tourism[i]['attractions'] if len(a)>=2 and a==comparable(item['name'])),None)
            score=(100 if match else 0)+p['quality_score']*.3+(p['level_rank'] or 0)*9
            score+=10 if landmark.search(name) else 0
            score+=7 if p['coord_precision']=='exact' else 0
            score+=10 if city[:2] in name or county[:2] in name else 0
            score-=10 if len(name)<4 else 0
            d=re.search(r'w=(\d+)&h=(\d+)',p['cover'])
            if d and int(d[1])>int(d[2]):score+=9
            results[i][p['uid']]={'name':name,'score':round(score,1),'uid':p['uid'],'url':p['cover'],'match':match,
                'coord':[p['lng'],p['lat']],'level':p['level'],'precision':p['coord_precision']}
        if page%3==0 or page==1:publish(results,catalog/(code+'.tmp'))
        if page*200>=items['total'] or all(len(a)>=4 for a in results.values()):break
    publish(results,path)
    print(code,'pages',page,'locations',sum(bool(v) for v in results.values()),len(keys),flush=True)
def publish(results,path):
    cp.put_json(path,{k:sorted(v.values(),key=lambda p:-p['score'])[:10] for k,v in results.items()})
if __name__=='__main__':
    files=list((cp.ROOT/'地图和行政区划数据/county-boundaries').glob('*.geojson'))
    files.sort(key=lambda f:sum(i.startswith(f.stem[:2]) and i in missing for i in all_counties),reverse=True)
    with ThreadPoolExecutor(max_workers=3) as pool:list(pool.map(collect_province,files))
