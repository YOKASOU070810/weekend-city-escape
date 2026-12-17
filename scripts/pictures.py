"""Gather credited county pictures for local study. Keep downloads unmodified."""
from encyclopedia import *
from hashlib import sha256
from concurrent.futures import as_completed
dest=work/'illustrations'
dest.mkdir(exist_ok=True)
forbid=re.compile(r'地图|图示|全图|位置|版图|区划|卫星|示意|分布|示范图|交通图|图表|新闻|现任|代表大会|合照|合影|全家福|人物|肖像|照片墙|遗像|头像|校徽|纹章|会徽|区徽|党徽|党旗|地图|合并图册|示意|线路|书法|手绘|规划图|方位|路网|资料图|航拍图示|简图|气候图|区位|位置图|地形图|地貌图|行政图|规划|示意图|图标|平面|牌匾|名片|海报|标志|勋章|logo|map\b|\.gif\b|(?:市长|书记|代表|委员|副县长|政协|主席|同志|局长|演员|领导|记者)',re.I)
landmark=re.compile(r'公园|景区|风景|名胜|古城|景色|景点|旅游区|湿地|大峡谷|国家森林|保护区|博物馆|名胜区|长城|老街|古街|古镇|古村|风光|全景|夜景|鸟瞰|全貌|航拍|风貌|故居|大桥|步行街|大草原|寺庙|城区|县城|市区|水库|石窟|文化园|沙漠|风情街|瀑布|观景台|(?:寺|寨|寺院|湾|峰|湖|岛|园|古塔|山|古桥|庙|故宫|公馆|古道|大院|书院|古道|古村落|沙滩|广场|古建筑|大殿|海岸|教堂|大佛|森林|山庄|景观|宝塔|草原|码头|雪山|小镇|峡谷|古遗址|纪念馆|度假区)(?:景观|风光|景区|全景|风景)?$')
food=re.compile(r'(小吃|肉夹馍|烧饼|热干面|煎饼|牛肉面|汤圆|凉粉|蒸饺|锅盔|馄饨|水饺|火锅|豆腐脑|肠粉|粥|包子|面条|豆花|烤鸭|烤鱼|烧鸡|脆皮鸭|烤全羊|烤羊腿|米粉|米线|凉皮|牛肉粉|羊肉粉|酸菜鱼|糍粑|炒饭|烧麦|腊肉|牛肉汤|羊肉汤|羊肉泡馍|臭豆腐|烙饼|油饼|酥饼|肉饼|饸饹|肉丸|麻花|油条|汤包|肉粽|粽子|米糕|年糕|发糕|豆腐干|酥糖|水煮鱼|炸糕|月饼|肉干|煲仔饭|卤肉|蒸糕|馕|油糕|麻辣烫|米豆腐|粉蒸肉|狮子头|叉烧|凉面|驴肉火烧|鱼头汤|盐焗鸡|熏鸡)$')
def norm(v):
    return re.sub(r'旅游风景区|风景名胜区|旅游景区|风景区|旅游区|景区|景点|[（）() \-、]','',v)
def choices(i,record,kind):
    opts=[]
    c=all_counties[i]
    row=tourism[i]
    for p in record['photos']:
        title=p['caption'].strip()
        if forbid.search(title+' '+p['filename']) or len(title)>40: continue
        try:w,h=int(p['w']),int(p['h'])
        except (ValueError,TypeError): continue
        if w<320 or h<200 or not .48<w/h<3.2:continue
        att=next((a['name'] for a in row['attractions'] if len(norm(a['name']))>=2 and norm(a['name']) in norm(title)),None)
        snack=next((a['name'] for a in row['food'] if a['name'] in title),None)
        if kind=='food':
            if not snack and (not food.search(title) or len(title)>14 or re.search('制作|生产|图为|宣传|美食节|[、，。与和]',title)):continue
            score=100 if snack else 10
        else:
            if snack or food.search(title):continue
            if not (p['head'] or att or landmark.search(title) or (title and title==c['name'])):continue
            score=(65 if att else 0)+(16 if p['head'] else 0)+(25 if landmark.search(title) else 0)
        score+=(7 if w>780 else 0)+(14 if 1.18<w/h<2.5 else 0)
        opts.append((score,p,att,snack))
    return sorted(opts,key=lambda x:-x[0])
def download(i,kind='cover'):
    out=dest/(i+'-'+kind+'.json')
    if out.exists():return 'cached'
    record=cp.read(pages/(i+'.json'))
    if not record.get('photos'):return 'no options'
    options=choices(i,record,kind)
    for score,p,att,snack in options[:4]:
        try:
            raw=get(p['url'],.27,4_800_000)
            with cp.Image.open(cp.BytesIO(raw)) as img:
                w,h=img.size
                if w*h>20000000 or w<320 or h<200 or not .46<w/h<3.3:continue
                if not cp.photo_pixels(img):continue
                img.load()
                ext={'JPEG':'.jpg','WEBP':'.webp','PNG':'.png'}.get(img.format)
                if not ext:continue
            fname='local-'+i+'-'+kind+ext
            caption=p['caption'] or all_counties[i]['name']
            data={'file':fname,'caption':caption,'source':record['source'],'source_image':p['url'],'attraction':att,'food':snack,
                'publisher':'快懂百科','uploader':p.get('uploader'),'sha256':sha256(raw).hexdigest(),
                'width':w,'height':h,'license':'词条配图，复用授权未核实'}
            cp.write_atomic(dest/fname,bytes(raw))
            cp.put_json(out,data)
            return 'ok'
        except Exception as e:
            if isinstance(e,requests.HTTPError) and e.response.status_code==429:return 'limited'
            continue
    return 'failed' if options else 'no candidates'

def process(watch):
    stats=Counter()
    done=set()
    while True:
        ids=[p.stem for p in pages.glob('*.json') if p.stem not in done]
        ids.sort(key=lambda i: (not needed(i),i))
        jobs=[]
        for i in ids:
            rec=cp.read(pages/(i+'.json'))
            if not rec.get('photos'):continue
            if needed(i) and not (dest/(i+'-cover.json')).exists(): jobs.append((i,'cover'))
            if not (dest/(i+'-food.json')).exists() and choices(i,rec,'food'):jobs.append((i,'food'))
        with ThreadPoolExecutor(max_workers=5) as pool:
            pending=[pool.submit(download,*task) for task in jobs]
            for p in as_completed(pending):
                stats[p.result()]+=1
                if stats.total()%40==0:print(stats,flush=True)
        done.update(ids)
        if not watch:break
        time.sleep(5)
        if (work/'done').exists():break
    print(stats)
if __name__=='__main__':process('--watch' in sys.argv)
