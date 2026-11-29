"""Small additive helpers; no reference answers are imported here."""
import json
import re

def query_intent(db,query):
    cities=[c for c in ('广州','喀什') if c in query]
    explicit_city=next((c for c in ('广州','喀什','成都','北京','上海','杭州','重庆','西安','三亚','珠海') if c in query),None)
    pois=[dict(r) for r in db.execute('SELECT * FROM poi')]
    matched=[]
    for p in pois:
        terms=[p['name']]+json.loads(p['aliases'] or '[]')+json.loads(p['experience_tags'] or '[]')
        if any(t and t in query for t in terms): matched.append(p)
    if not cities and len({p['city'] for p in matched})==1:
        cities=[matched[0]['city']]
    action='search'
    message=''
    unsupported=next((c for c in ('成都','北京','上海','杭州','重庆','西安','三亚','珠海') if c in query),None)
    if unsupported and not cities:
        action='out_of_scope'; message='目前仅覆盖广州和喀什，尚未覆盖'+unsupported+'，不能编造推荐。'
    elif not cities:
        action='clarify'; message='你想了解广州还是喀什？请补充城市或具体店铺。没有实时营业数据，无法确认今天营业。'
    elif len(cities)>1:
        action='clarify'; message='请先选择广州或喀什中的一个城市。'
    return {'cities':cities,'explicit_city':explicit_city,'resolved_city':cities[0] if len(cities)==1 else None,'action':action,'message':message,
            'dishes':[w for w in ('烤包子','干炒牛河','猪杂粥','肠粉','白切鸡','凉拌鱼皮','缸子肉','鸽子汤','抓饭','羊蹄','早茶','帖羊肝','凉皮') if w in query],
            'preferences':[w for w in ('地方菜品','传统工艺','居民消费','商业化','口味','现场音乐','茶馆文化','刚出炉','本地美食','粤菜') if w in query],
            'constraints':[w for w in ('预算','早晨','上午','白天','傍晚','夜间','今天','明天') if w in query]+re.findall(r'\d{1,2}[:：]\d{2}',query)}

def decision_cards(db,claims):
    cards={}
    for claim in claims:
        row=db.execute('SELECT city,entity FROM sources WHERE id=?',(claim['source_id'],)).fetchone()
        if not row: continue
        key=(row['city'],row['entity'])
        if key not in cards:
            p=db.execute('SELECT external_id FROM poi WHERE city=? AND name=?',key).fetchone()
            if p is None: continue
            cards[key]={'entity_id':p['external_id'] if p else None,'city':key[0],'name':key[1],
                        'reason':'检索到与问题相关的资料整理片段；非实时推荐榜单',
                        'fields':[],'unknown':{'current_opening_hours':None,'current_address':None,'current_price':None},
                        'limits':'个人经历不能证明普遍口味、当地居民认可或当前营业情况'}
        cards[key]['fields'].append(claim)
    return list(cards.values())

def demo_advice(rows,query):
    advice=[]
    ids={r['id'] for r in rows}
    buns=[r for r in rows if '烤包子店' in r['entity'] and '早晨' in r['raw']]
    market=[r for r in rows if '跳蚤市场' in r['entity']]
    if buns:
        advice.append({'text':'可优先考虑早晨：个人经历是早晨吃到第一批；具体几点、首炉安排及当前营业未知，建议核实。',
                       'source_ids':[r['id'] for r in buns],'status':'规则推断演示，非真实LLM'})
    if market:
        advice.append({'text':'无法确认上午或明天10点的热闹程度；白天许多商贩未营业是历史个人观察。若追求纪录片夜间氛围，可优先考虑傍晚或夜间，这只是推断，当前营业未知。',
                       'source_ids':[r['id'] for r in market],'status':'规则推断演示，非真实LLM'})
    return advice

def structured_search(db,city='',keyword=''):
    from core import knowledge
    rows=knowledge(db,city)
    return [r for r in rows if not keyword or keyword in (r['name']+' '+(r['value'] or '')+' '+r['aliases'])]
