"""Import the supplied handoff SUMMARY, never claim access to original media.

Idempotent and additive. All excerpts must exactly match the supplied document.
"""
import hashlib
import json
import uuid
from pathlib import Path
from core import connect,now

ROOT=Path(__file__).parent
DOCUMENT=ROOT/'02_Travel_Source_Data.md'
NAMESPACE=uuid.UUID('607d49a7-229d-4ad2-919b-8f1f861c128a')

ENTITIES=[
 ('G001','广州','炼粥',[],['干炒牛河','猪杂粥','肠粉']),
 ('G002','广州','同乐居菜馆',['同乐居'],['特色粤菜','粤菜','白切鸡','凉拌鱼皮']),
 ('G003','广州','银灯食府',[],['广式早茶','早茶','海苔抹茶流心包子']),
 ('G004','广州','粤陈记（陈家祠店）',['粤陈记'],[]),
 ('K001','喀什','纺织厂古城烤包子店',['纺织厂老古城馕包肉烤包子店','盗月社视频里的烤包子店'],['烤包子','盗月社','刚出炉']),
 ('K002','喀什','亚瓦格街道跳蚤市场',['亚瓦格市场','亚瓦格跳蚤市场'],['跳蚤市场','食贫道','市集']),
 ('K003','喀什','五十六朵花羊肉汤餐厅',['五十六朵花'],['缸子肉','帖羊肝']),
 ('K004','喀什','凯麦尔丁蓝鸽子店',['蓝鸽子店','蓝鸽子'],['鸽子汤','羊蹄']),
 ('K005','喀什','民间乐师古地茶馆',['古地茶馆'],['茶馆文化','现场音乐','破产兄弟','藏红花冰糖茶']),
 ('K006','喀什','达瓦依合扎抓饭店',['达瓦依合扎'],['羊排抓饭','抓饭']),
]

# (source key, entity, source type, exact document anchor, field/value pairs, optional metadata)
SPECS=[
 ('G001-obs','G001','personal_observation','|G001|', [('dish','干炒牛河、猪杂粥、肠粉')],{}),
 ('G002-obs','G002','personal_observation','|G002|',[('dish','白切鸡、凉拌鱼皮'),('experience','次年五一专程打车购买打包')],{}),
 ('G002-eval','G002','subjective_evaluation','|G002|',[('experience','符合个人口味'),('experience','原因是首次体验好')],{}),
 ('G003-obs','G003','personal_observation','|G003|',[('dish','广式早茶，绿色海苔抹茶流心包子')],{}),
 ('G004-record','G004','personal_observation','|G004|',[('other','用户提供的店铺记录')],{}),
 ('K001-v23','K001','historical_video','- 先看盗月社2023年9月27日视频',[('other','2023年9月27日视频（历史截图310.5万播放、2491评论）')],{'source_url':'https://www.bilibili.com/video/BV12h4y187hh/','published_at':'2023-09-27','platform':'B站','author':'盗月社'}),
 ('K001-v21','K001','historical_video','- 先看盗月社2023年9月27日视频',[('other','2021年8月17日视频（492.6万播放）')],{'source_url':'https://www.bilibili.com/video/BV1Nb4y1S7jc/','published_at':'2021-08-17','platform':'B站','author':'盗月社'}),
 ('K001-comment-address','K001','comment','- 历史评论线索：',[('address','喀什市青年南路与建设路交叉路口西南'),('other','纺织厂老古城馕包肉烤包子店')],{'platform':'B站'}),
 ('K001-comment-identity','K001','comment','- 历史评论线索：',[('other','自称店家亲属的评论6330赞，身份未核验')],{'platform':'B站'}),
 ('K001-obs','K001','personal_observation','- 为吃刚出炉的烤包子',[('visit_time','早晨打车到店，吃到第一批'),('experience','刚出炉烫，可掰开一角散热')],{}),
 ('K001-eval','K001','subjective_evaluation','- 为吃刚出炉的烤包子',[('experience','外皮酥脆偏咸，内馅相对清淡')],{}),
 ('K002-video','K002','historical_video','- 食贫道《南疆吃饭故事》',[('experience','截图17:09/29:57展示夜间场景')],{'source_url':'https://www.bilibili.com/video/BV1hz4y1572U/','published_at':'2023-09-12','title':'南疆吃饭故事','author':'食贫道','platform':'B站'}),
 ('K002-obs','K002','personal_observation','- 用户为体验纪录片市集',[('experience','白天到访，很多商贩未营业，游客较少'),('price','3元酸奶刨冰')],{}),
 ('K002-infer','K002','inference','- 傍晚或夜间建议是推断',[('visit_time','傍晚或夜间建议是推断，不是营业时间事实')],{}),
 ('K003-menu','K003','personal_observation','- 缸子肉小份30元',[('dish','羊肉、黄萝卜、鹰嘴豆，搭配窝窝馕'),('price','缸子肉小份30元、大份35元')],{}),
 ('K003-craft','K003','personal_observation','- 帖羊肝新鲜切片',[('dish','帖羊肝新鲜切片，盐水处理后煎制')],{}),
 ('K003-eval','K003','subjective_evaluation','- 帖羊肝新鲜切片',[('experience','建议趁热吃')],{}),
 ('K004-menu','K004','personal_observation','- 鸽子汤30元',[('price','鸽子汤30元'),('price','羊蹄12元'),('dish','有辣与不辣选择，搭配洋葱'),('experience','次日再次到店')],{}),
 ('K004-neighbor','K004','context_not_poi_menu','- 邻近店铺凉皮',[('other','邻近店铺凉皮、凉面历史价格6元，不属于蓝鸽子店菜单')],{}),
 ('K005-discovery','K005','discovery_reference','- 来源：破产兄弟',[('experience','为体验茶馆文化与现场音乐前往')],{'author':'破产兄弟石头&大yao'}),
 ('K005-obs','K005','personal_observation','- 个人体验17:30',[('visit_time','个人体验17:30–19:30'),('experience','阳台现场乐师表演及互动'),('price','藏红花冰糖茶68元一壶')],{}),
 ('K005-unclear','K005','unresolved_comparison','- 店内40元/公斤',[('other','店内40元/公斤、外面15元/公斤的对比记录，具体对应商品待确认'),('other','体验时段不等于固定表演时间')],{}),
 ('K006-obs','K006','personal_observation','- 到店较晚',[('visit_time','到店较晚，具体几点未知'),('dish','当时只剩羊排抓饭'),('price','25元，配酸奶及小菜')],{}),
 ('K006-eval','K006','subjective_evaluation','- 到店较晚',[('experience','同行朋友比用户更喜欢米饭')],{}),
]

def migrate(db):
    text=DOCUMENT.read_text(encoding='utf-8')
    digest=hashlib.sha256(DOCUMENT.read_bytes()).hexdigest()
    lines=text.splitlines()
    plan=[]
    for key,entity,typ,anchor,fields,meta in SPECS:
        matches=[(i+1,line) for i,line in enumerate(lines) if line.startswith(anchor)]
        if len(matches)!=1: raise ValueError('资料锚点缺失或不唯一：'+anchor)
        lineno,raw=matches[0]
        if not all(value in raw for field,value in fields):
            raise ValueError('字段不在交接整理文字中：'+key)
        existing=db.execute('SELECT document_sha256 FROM sources WHERE import_key=?',('travel-v1:'+key,)).fetchone()
        if existing and existing['document_sha256']!=digest:
            raise ValueError('交接文件已改变，需人工审核新迁移版本，禁止静默覆盖')
        plan.append((key,entity,typ,lineno,raw,fields,meta))
    with db:
        for external,city,name,aliases,tags in ENTITIES:
            pid=str(uuid.uuid5(NAMESPACE,'poi:'+external))
            db.execute('''INSERT OR IGNORE INTO poi(id,city,name,external_id,aliases,experience_tags,entity_status)
                VALUES(?,?,?,?,?,?,?)''',(pid,city,name,external,json.dumps(aliases,ensure_ascii=False),
                                       json.dumps(tags,ensure_ascii=False),'historical_candidate_unverified'))
            p=db.execute('SELECT id FROM poi WHERE city=? AND name=?',(city,name)).fetchone()
            db.execute('UPDATE poi SET external_id=?,aliases=?,experience_tags=?,entity_status=? WHERE id=?',
                       (external,json.dumps(aliases,ensure_ascii=False),json.dumps(tags,ensure_ascii=False),
                        'historical_candidate_unverified',p['id']))
        for key,external,typ,line,raw,fields,meta in plan:
            p=db.execute('SELECT * FROM poi WHERE external_id=?',(external,)).fetchone()
            sid=str(uuid.uuid5(NAMESPACE,'source:'+key))
            # "trusted" is the existing corpus admission flag, NOT verification.
            db.execute('''INSERT OR IGNORE INTO sources(id,city,entity,raw,kind,observed_at,ingested_at,status,
                source_type,platform,title,author,source_url,published_at,locator,text_nature,
                verification_status,freshness_status,import_key,document_sha256)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
                (sid,p['city'],p['name'],raw,'handoff',None,now(),'trusted',typ,meta.get('platform'),
                 meta.get('title'),meta.get('author'),meta.get('source_url'),meta.get('published_at'),
                 '02_Travel_Source_Data.md:'+str(line),'reconstructed_summary','not_independently_verified',
                 'historical','travel-v1:'+key,digest))
            for index,(field,value) in enumerate(fields):
                eid=str(uuid.uuid5(NAMESPACE,'evidence:'+key+':'+str(index)))
                claim={'subjective_evaluation':'personal_subjective','inference':'handoff_inference',
                       'comment':'historical_comment','historical_video':'historical_video'}.get(typ,'personal_observation')
                db.execute('''INSERT OR IGNORE INTO evidence(id,source_id,poi_id,field,value,quote,created_at,
                    claim_type,verification_status,freshness_status) VALUES(?,?,?,?,?,?,?,?,?,?)''',
                    (eid,sid,p['id'],field,value,value,now(),claim,'not_independently_verified','historical'))
        # Global discovery context is NOT attributed to any particular restaurant.
        context=next((i+1,line) for i,line in enumerate(lines) if line.startswith('用户通过B站大兵探店'))
        db.execute('''INSERT OR IGNORE INTO sources(id,city,entity,raw,kind,observed_at,ingested_at,status,
            source_type,platform,locator,text_nature,verification_status,freshness_status,import_key,document_sha256)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
            (str(uuid.uuid5(NAMESPACE,'source:G-context')),'广州','广州跨店筛选背景（非单店证据）',context[1],
             'handoff',None,now(),'trusted','discovery_context','B站','02_Travel_Source_Data.md:'+str(context[0]),
             'reconstructed_summary','not_independently_verified','historical','travel-v1:G-context',digest))
    return {'entities':[dict(p) for p in db.execute('SELECT * FROM poi WHERE external_id IS NOT NULL ORDER BY external_id')],
            'sources':db.execute("SELECT COUNT(*) FROM sources WHERE kind='handoff'").fetchone()[0],
            'evidence':db.execute("SELECT COUNT(*) FROM evidence e JOIN sources s ON s.id=e.source_id WHERE s.kind='handoff'").fetchone()[0],
            'document_sha256':digest,'text_nature':'reconstructed_summary','independently_verified':False}

if __name__=='__main__':
    db=connect()
    result=migrate(db)
    target=ROOT/'phase2/results/migration.json'
    target.parent.mkdir(parents=True,exist_ok=True)
    target.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'poi':len(result['entities']),'sources':result['sources'],'evidence':result['evidence']},ensure_ascii=False))
    db.close()
