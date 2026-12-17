"""Replace a few less suitable article thumbnails after visual inspection."""
from local_gallery import *
curated=work/'curated'
curated.mkdir(exist_ok=True)
# Candidate indices in the public geographically matched POI lists, then picture index.
specific={'140226':(0,2),'330424':(0,1),'540103':(0,1),'410222':(0,2),'310113':(0,3),
          '350206':(0,0),'371312':(2,0),'610830':(1,0),'230303':(0,0),'430422':(2,0),'440804':(0,1)}
def pick(entry):
    i,(position,pic)=entry
    if (curated/(i+'.json')).exists():return
    row=cp.read(catalog/(i[:2]+'0000.json'))[i][position]
    try:
        opts=get_info(row['uid'])
        obj=opts[pic]
        url=obj['url']
        if not re.match(r'https://img[0-9]+\.baidu\.com/it/',url):return
        data=get(url)
        with cp.Image.open(cp.BytesIO(data)) as img:
            if img.width<300 or not cp.photo_pixels(img):return
            ext={'JPEG':'.jpg','PNG':'.png','WEBP':'.webp'}[img.format]
        fname='place-'+i+'-b'+ext
        print(i,row['name'],obj['title'][:55])
        cp.write_atomic(curated/fname,bytes(data))
        cp.put_json(curated/(i+'.json'),{'file':fname,'caption':row['name'],'attraction':row['match'],
          'publisher':obj.get('author') or '中国景点数据库','license':obj['license'],'source_image':url,
          'source':root+'/a/'+row['uid'],'gcj02':row['coord'],'precision':row['precision']})
    except Exception as e:print(i,str(e)[:65])
with ThreadPoolExecutor(max_workers=3) as pool:list(pool.map(pick,specific.items()))
