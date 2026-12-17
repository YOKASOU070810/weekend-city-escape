周末城市逃离计划｜成员 1 素材包

先把这份包交给成员 2 接地图和详情页。地图、次日天气脚本和两个样板县区已经准备好。正式演示可以先用天津的蓟州区和南昌的安义县。如果还要展示更多详情页，建议每个起点先选 2–3 个县区（含已有样板），每个县区先配 2 个景点、1 种小吃。

包内文件

地图和行政区划数据/provinces.geojson      省级底图（大陆及港澳，按策划范围排除海南、台湾）
地图和行政区划数据/locations.json         353 个城市条目和 2,820 个县区条目的名称、代码、中心坐标
距离和用时所需资料/demo-counties.json     天津 216 个、南昌 186 个 300 公里内的县区，附直线距离和估算用时
地图和行政区划数据/demo-boundaries.geojson 两个演示起点附近 402 个县区的边界
县区旅游资料/tourism.json           蓟州区、安义县的简介、景点、小吃和资料来源
次日天气/weather.json           2,820 个县区的次日预报快照，日期见文件
景点和小吃图片/image-credits.json     照片文件名、作者、来源和授权
景点和小吃图片/                    有授权的景点实拍图
prepare_materials.py        整理地图与获取次日天气，使用 Python 标准库

接入说明

地图与清单按 id 关联，旅游和天气里的 county_id 对应地图的 id。地图中心坐标顺序为 [经度, 纬度]，底图及边界沿用 AreaCity 的 GCJ-02。叠加其它底图时先确认坐标系。全国县界和坐标已准备好，见下方的全国县级边界说明。筛选用起点和县区中心点之间的直线距离，用时按 80 公里/小时估算。天气使用县区中心点附近的预报网格，适用于演示。

如何继续找素材

1. 已有蓟州区和安义县的样板图。需要增加配图时，优先选自己拍摄、明确开放授权或已获作者同意的照片。
2. 要扩充景点时，先搜“县区名 A级旅游景区”和“县区名 文旅 非遗 美食”，优先点县区政府或文旅局页面，核对景点、小吃是否属于该县区，自己写 2–3 句简介。
3. 景点照片可以去 Wikimedia Commons 用中英文地名找。保存时在索引记下地点、文件名、作者、授权和原图页面。添加到 tourism.json 时，用 景点和小吃图片/文件名 填入 image 字段。
4. 录屏当天在「素材」目录运行 py .\collect_nationwide_weather.py，更新 次日天气/weather.json。

地图重建

地图产物可直接使用。要重建时，在 AreaCity 发布页下载并解压 ok_data_level3-4.csv.7z 和 ok_geo.csv.7z，把其中的 ok_data_level3.csv 和 ok_geo.csv 放到「素材」目录再执行：
py .\prepare_materials.py map .\ok_data_level3.csv .\ok_geo.csv

地图来源
https://github.com/xiangyuecn/AreaCity-JsSpider-StatsGov/releases/tag/2025.251231.260403

天气来源
https://open-meteo.com/en/docs



景点名录

县区旅游资料/attractions.json 已收录天津和南昌两个起点周边 402 个目标县区的景点资料。
页面可以用 counties[县区 id].attractions 读取。每条记录有名称、中文简述和来源链接，
有评级时可读 level，有实拍图时可读 image。名录中有景区、文保单位、博物馆及其他游览地点。
县区代码与 demo-counties.json 一致。程序按来源地址或地图坐标归档，标记为 mapped_point 的记录适合抽查。
这份资料用于前端本地读取，浏览时无需调用采集脚本。来源署名和授权写在 JSON 的 sources 字段。

如需刷新，在「素材」目录运行以下命令。第一次运行先安装 openpyxl。
  py -m pip install openpyxl
  py .\collect_attractions.py
脚本下载公开目录，并读取 attractions-supplement.json 内的人工核对补充条目。

特色小吃

县区旅游资料/snacks.json 收录特色小吃、糕点、熟食及地方主食。页面用 counties[县区 id].food 读取。
每条记录含 name、category、summary、sources，有图片时可读 image。food 为空时，可隐藏对应栏目。
空数组表示本次未查证到合适条目。资料来自公开名录和地方文旅介绍，并经人工核对归属。
在「素材」目录运行 py .\collect_snacks.py 会重新下载可访问的公开名录核对已选条目并生成数据。
运行 py .\collect_snacks.py --offline 可从已有的审核资料重建。脚本使用 Python 标准库。

景点和小吃照片

「景点和小吃图片」内的图片可用于页面离线展示。景点和小吃数据中的 image 是相对「素材」目录的文件路径，
image_caption 是图注。网页按 image-credits.json 显示作者与授权链接。photo-sources.json 保存下载地址和校验信息。
如果重新生成了景点或小吃数据，在「素材」目录运行 py .\collect_photos.py --offline 可重新关联现有图片。
该命令验证文件后写入图片路径。省略 --offline 可从维基共享资源补回清单中的已审核图片。

景点的 gallery 字段记录附图，数组内每条含 image 和 image_caption。

全国县级边界

地图和行政区划数据/county-boundaries/index.json 是分省索引，包含各省级行政区的文件名和县区数量。
该目录有 30 个 GeoJSON 文件，共 2,820 个县级边界，与 locations.json 的县区 id 一一对应。
范围沿用策划书，海南和台湾未纳入。港澳仍保留在省级底图。县界与项目底图沿用 GCJ-02。
数据保留原始精度，总大小约 115 MB，页面按需加载。选中起点后先用县区中心计算 300 公里范围，
再按候选县区 id 的前两位加 0000 查 index.json 中的省级文件。涉及多个省时加载对应文件，
以 GeoJSON feature.id 匹配候选县区。县名、代码和中心坐标在各 feature.properties 中。
已修复 207 个源图形的自相交等问题。全国地图使用 county-boundaries 下的文件作为县级图层。

需要重建时，下载 AreaCity 的 ok_geo.csv.7z，解压到「素材」目录，并使用原版本的 locations.json。
在「素材」目录运行：
  py -m pip install shapely==2.1.2
  py .\prepare_materials.py county-boundaries .\ok_geo.csv

全国景点与特色小吃

县区旅游资料/nationwide-tourism.json 按 2,820 个县区 id 提供 attractions 和 food，页面可直接读本地文件。
数据由开放景点与文保名录、河北省文旅厅景区名录、国家级非遗名录及原有演示资料合并而成。
覆盖缺口在 without_attractions 和 without_food。空数组表示当前来源未核实到条目。
景点的 county_match 为 mapped_point 时，县区由坐标落入县界判定。重点展示景点可用官方地址核对。
文保单位的开放状态以官方公告为准。天津和南昌重点县区的简介在原资料中，图片路径也已合并进全国资料。

脚本从「素材」目录运行，生成静态 JSON。
  py -m pip install shapely==2.1.2 openpyxl
  py .\collect_nationwide_tourism.py

可以重复传入 --supplement 文件合并各省市公开名录的核对条目。
补充文件是 JSON 数组，每条含 county_id、section、name、summary、sources。
section 用 attractions 或 food，sources 填原始页面链接数组。景点可额外填 level。

全国景点补充资料

nationwide-attractions-supplement.json 保存了 308 个原本空白县区的补录条目，采集脚本会默认合并。
补充来自 GeoNames、超赞景点网和逐县查证的地方公开资料。额外补充表仍可通过 --supplement 传入。
蓟州区的一品烧饼已配实拍，图片索引记录其报道出处。


全国次日天气

weather.json 中的 forecast_date 是预报日期，records 通过 county_id 关联全国县区。
每条包含天气状况、最低温、最高温。页面直接读取本地 JSON。
运行 py .\collect_nationwide_weather.py 可重新获取次日预报。脚本按县区分批请求并遵守免费接口的频率限制，通常需 6 分钟左右。
脚本完成并检查到全部县区后才覆盖天气文件，适合录屏当天提前刷新。

天津和南昌周边县区封面图

景点和小吃图片/county-photo-index.json 记录 402 个演示目标县区的配图结果和缺图名单。
全国旅游资料里已配图的县区有 cover_image 和 cover_caption，打开详情页可以先显示封面。
能对应到具体景点时，也会填入该景点的 image 和 image_caption。照片出处和授权见 image-credits.json。

批量采集脚本可重复运行，已配到的照片会自动跳过。第一次使用安装依赖：
  py -m pip install Pillow shapely==2.1.2 lxml
按来源运行。每次有 --publish 就写入项目数据：
  py .\collect_demo_area_photos.py --mode county --publish
  py .\collect_demo_area_photos.py --mode atlas --publish
  py .\collect_demo_area_photos.py --mode attractions --publish
  py .\collect_demo_area_photos.py --mode geotagged --publish
维基媒体触发限流时，脚本记下 Retry-After 并暂缓同源请求。之后重新运行即可从上次完成的位置继续。

天津和南昌周边县区简介

县区旅游资料/county-introductions.json 覆盖天津周边 216 个、南昌周边 186 个县区。
简介与来源也写入 nationwide-tourism.json 的县区 description、description_sources 字段。
蓟州区和安义县保留原有简介，其余以公开县情和已有景点资料整理。
全国旅游资料重建时会自动合并县区简介。原有 tourism.json 继续作为两个演示样板的资料表。

如需重抓，在「素材」目录运行 py .\collect_county_introductions.py --publish。
脚本以县区代码汇总，使用 shapely 进行位置核对。
