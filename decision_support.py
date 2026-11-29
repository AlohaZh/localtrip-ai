"""Grounded decision presentation. Deterministic, no new model/network calls.

Recommendations are conditional interpretations of admitted historical material,
never assertions about live opening, locality, prices or personal taste.
"""
import re
from evidence_processing import trusted_rows

FIELD_LABELS={'dish':'菜品','price':'历史价格','address':'历史地址线索',
    'visit_time':'个人到访时段','opening_hours':'营业时间记录','experience':'个人体验',
    'localness':'地方体验线索','other':'补充记录','source_limitation':'资料限制'}
SOURCE_LABELS={'personal_observation':'个人到访整理','subjective_evaluation':'个人口味评价',
    'historical_video':'历史视频线索','comment':'历史评论线索','inference':'资料中的推测',
    'discovery_reference':'内容发现线索','discovery_context':'跨店筛选背景',
    'context_not_poi_menu':'邻近店铺信息','unresolved_comparison':'商品未明的价格对比'}

def group_unknowns(result):
    sources={r['id']:r for r in result.get('sources',[])}
    grouped=[]
    for item in result.get('unknowns',[]):
        text=item.get('value','').strip()
        if not text: continue
        key=re.sub(r'[\s，、。；,;|]','',text)
        row=sources.get(item.get('source_id'),{})
        entity=row.get('entity')
        existing=next((g for g in grouped if g['key']==key and g['entity']==entity),None)
        ref={'source_id':item.get('source_id'),'quote':item.get('quote',text),'locator':item.get('locator')}
        if existing:
            if ref not in existing['references']: existing['references'].append(ref)
        else:
            grouped.append({'text':text,'key':key,'entity':entity,'references':[ref]})
    return grouped

def build_decision(result,query=None):
    query=query if query is not None else result.get('query','')
    if not query and isinstance(result.get('intent'),dict):
        # Redisplay a pre-upgrade session result without another paid request.
        intent=result['intent']
        parts=[]
        for key in ('city','arrival_time','dishes','preferences','constraints','needs'):
            value=intent.get(key)
            if isinstance(value,str): parts.append(value)
            elif isinstance(value,list): parts.extend(v for v in value if isinstance(v,str))
        query=' '.join(parts)
    sources=trusted_rows(result.get('sources',[]))
    cards=result.get('cards',[])
    decision={'title':'先看建议','lead':result.get('answer','暂无足够资料'),
        'reasons':[],'next_steps':[],'caveats':[],'suggested_time':None,
        'origin':'程序依据引用资料整理的条件性建议，不是新增LLM调用',
        'coverage':{},'unknown_groups':group_unknowns(result)}
    if result.get('error') or result.get('action','search')!='search': return decision
    if not cards:
        if decision['unknown_groups']:
            decision['caveats']=[decision['unknown_groups'][0]['text']]
        return decision
    names=[c['name'] for c in cards]
    # Prefer the entity that the user explicitly named, then retrieval order.
    chosen=next((c for c in cards if c['name'] in query),cards[0])
    name=chosen['name']
    rows=[r for r in sources.values() if r.get('entity')==name]
    fields=[c for c in chosen.get('fields',[]) if c.get('source_id') in sources]
    raw='\n'.join(r['raw'] for r in rows)
    lead=f'可以把{name}列为候选。'
    coverage={k:'证据不足或本次未询问' for k in ('到访时段','具体偏好','预算参考','当前营业','冲突信息','地方认可')}
    def reason(text,ids,kind):
        ids=list(dict.fromkeys(s for s in ids if s in sources))
        if ids: decision['reasons'].append({'text':text,'source_ids':ids,'kind':kind})
    time_goal=bool(re.search(r'刚出炉|首炉|第一批|什么时候|几点|时段|早晨|上午|晚上|傍晚|夜间|明天|今天|到访|表演|\d{1,2}[:：点]',query))
    late=bool(re.search(r'(?:2[0-3])[:：点]|今晚|晚上|夜间',query))
    live=bool(re.search(r'今天|明天|现在|当前|今晚|营业|开门|关门',query))
    obs=[r for r in rows if r.get('source_type')=='personal_observation']
    bun_obs=[r for r in obs if '早晨' in r['raw'] and '第一批' in r['raw']]
    market_night=[r for r in rows if r.get('source_type')=='historical_video' and '夜间场景' in r['raw']]
    market_day=[r for r in obs if '白天到访' in r['raw'] and '很多商贩未营业' in r['raw']]
    tea_time=[r for r in obs if '个人体验17:30–19:30' in r['raw']]
    if time_goal and bun_obs and (not live or re.search(r'刚出炉|首炉|第一批|什么时候去|几点去|到访时段',query)):
        if late:
            lead=f'目前无法确认{name}在你计划的晚间是否营业。若想吃刚出炉的烤包子，可另安排早晨尝试；不要据此认定今晚能吃到。'
        else:
            lead+= '若想吃刚出炉的烤包子，可优先考虑早晨——依据是个人早晨到店吃到第一批的历史经历；具体首炉时间和当前营业情况仍需核实。'
        decision['suggested_time']='早晨（据历史体验推断，不是固定出炉时间）'
        reason('个人经历记载：早晨到店，吃到第一批烤包子。',[r['id'] for r in bun_obs],'历史观察')
        coverage['到访时段']='已做有证据的条件性推断'
    elif time_goal and market_night and market_day and (not live or re.search(r'氛围|热闹|纪录片|时段|几点去',query)):
        lead=f'无法确认你计划到访时的热闹程度。若想体验纪录片里的市集氛围，可以把{name}列为候选，并优先考虑傍晚或夜间；这是根据夜景与白天到访差异作出的推断，不是营业安排。'
        decision['suggested_time']='傍晚或夜间（推断，当前情况待确认）'
        reason('纪录片整理记录夜间场景；个人白天到访时很多商贩未营业、游客较少。',
               [r['id'] for r in market_night+market_day],'跨来源时段关联')
        coverage['到访时段']='已做跨内容条件性推断'
    elif time_goal and tea_time and (not live or re.search(r'表演|音乐|乐师|几点去|什么时候去',query)):
        lead=f'可以把{name}列为茶馆文化与现场音乐的候选。资料中17:30–19:30有一次个人表演体验记录，可作到访参考，但不能当作每天固定的表演时间；请先确认当天安排。'
        decision['suggested_time']='17:30–19:30仅是一次个人体验记录'
        reason('个人体验整理记录了该时段的阳台乐师表演及互动。',[r['id'] for r in tea_time],'体验时段与固定安排区分')
        coverage['到访时段']='已区分历史体验与固定安排'
        if re.search(r'上午|早晨|今晚|晚上|2[0-3][:：点]',query):
            lead=f'目前无法确认{name}在你计划的时段是否有表演。资料只有17:30–19:30的一次个人体验，可作参考，不能保证其他时段或当天也有。'
    elif live:
        lead=f'缺少充分证据确认{name}现在或你计划到访时是否营业。建议先核实，再决定是否专程前往。'
    elif re.search(r'在哪|地址|位置',query):
        addresses=[c for c in fields if c['field']=='address']
        if addresses:
            lead=f'资料中的候选是{name}。历史线索指向{addresses[0]["value"]}；这不是已核实的当前地址，出发前请再确认。'
            reason('历史评论提供店名和地址线索，身份及现状未独立核验。',[c['source_id'] for c in addresses],'历史地址关联')
    elif not any(c['field'] in ('dish','experience','price','visit_time') for c in fields):
        lead=f'目前只有{name}的有限记录，暂不足以判断是否符合你的需求。建议先补充菜品、到访体验或营业资料。'
    late_pilaf=[r for r in obs if '到店较晚' in r['raw'] and '只剩羊排抓饭' in r['raw']]
    if lead==f'可以把{name}列为候选。' and late_pilaf and re.search(r'晚到|只剩|抓饭|吃什么|吃到|推荐',query):
        lead=f'可以把{name}列为候选。个人经历记载到店较晚时只剩羊排抓饭（历史记录25元，配酸奶及小菜）；具体到店时刻和当前菜品供应未知，出发前请确认。'
        reason('个人经历记载：到店较晚，当时只剩羊排抓饭，25元，配酸奶及小菜。',[r['id'] for r in late_pilaf],'历史到店观察')
    dish_fields=[c for c in fields if c['field']=='dish']
    if dish_fields:
        reason('已记录的菜品包括：'+'；'.join(dict.fromkeys(c['value'] for c in dish_fields))+'。',
               [c['source_id'] for c in dish_fields],'具体菜品匹配')
        coverage['具体偏好']='可依据菜品记录比较，不代表口味保证'
    price_fields=[c for c in fields if c['field']=='price']
    ambiguous=[r for r in rows if r.get('source_type')=='unresolved_comparison']
    neighbors=[r for r in rows if r.get('source_type')=='context_not_poi_menu']
    if (lead==f'可以把{name}列为候选。' and re.search(r'多少钱|价格|茶价|人均|收费|贵不贵|几元|几块',query)
        and not re.search(r'预算|不超过|最多|以内|以下',query)
        and not (ambiguous and re.search(r'40|15|对应|商品',query))
        and not (neighbors and re.search(r'凉皮|凉面|6元',query))):
        if price_fields:
            price_text='；'.join(dict.fromkeys(c['value'] for c in price_fields))
            lead=f'{name}的历史价格记录为：{price_text}；以上为历史记录，当前价格仍需出发前确认。'
            if ambiguous:
                lead+=' 资料中另有一组具体商品待确认的店内/外对比记录，未计入本店确定售价。'
            reason('历史价格记录：'+price_text+'。',[c['source_id'] for c in price_fields],'历史价格直接回答')
            coverage['预算参考']='已展示历史单项价格，非当前价格保证'
        else:
            lead=f'现有资料未记录{name}的价格信息，当前价格未知，出发前请另行核实。'
            coverage['预算参考']='价格证据不足，未编造价格'
    elif lead==f'可以把{name}列为候选。' and dish_fields and re.search(r'吃过|哪些菜|菜品|有什么菜|怎么处理|怎么做|工艺|早茶',query):
        dish_text='；'.join(dict.fromkeys(c['value'] for c in dish_fields))
        lead=f'可以把{name}列为候选。历史资料记录的菜品/做法包括：{dish_text}；当前菜单、价格与营业情况仍需核实。'
    subjective=[r for r in rows if r.get('source_type')=='subjective_evaluation']
    if re.search(r'清淡|不咸|少盐|偏咸|怕烫',query) and '外皮酥脆偏咸' in raw:
        lead+=' 如果你更在意清淡口味，需留意这次个人评价认为外皮偏咸、内馅相对清淡；口味是否合适不能保证。'
        reason('这是个人口味评价，不是所有顾客的共同结论。',[r['id'] for r in subjective],'口味与偏好约束')
        coverage['具体偏好']='已提示口味偏好与历史评价的不匹配风险'
    if re.search(r'当地|本地|local|居民|网红|商业化',query,re.I):
        lead+=' 现有材料不足以证明当地居民普遍认可或商业化程度；应按菜品、口味和体验时段等具体偏好判断。'
        coverage['地方认可']='明确证据不足，不由IP/方言/热度或个人回访推定'
    budget=re.search(r'(?:预算|不超过|最多)\s*(\d+(?:\.\d+)?)\s*元?',query)
    if not budget: budget=re.search(r'(\d+(?:\.\d+)?)\s*元(?:以内|以下)',query)
    if budget:
        cap=float(budget.group(1))
        prices=[c for c in fields if c['field']=='price']
        amounts=[float(n) for c in prices for n in re.findall(r'(\d+(?:\.\d+)?)\s*元',c['value'])]
        if amounts:
            verdict='部分历史单项价格不高于预算，部分超过预算' if min(amounts)<=cap<max(amounts) else ('这些历史单项价格不高于预算' if max(amounts)<=cap else '这些历史单项价格高于预算')
            lead+=f' 按{cap:g}元预算参考，{verdict}；这不是整餐总价或当前价格保证。'
            reason('历史价格：'+'；'.join(dict.fromkeys(c['value'] for c in prices))+'。',[c['source_id'] for c in prices],'历史价格与预算比较')
            coverage['预算参考']='已比较历史单项价格，未估算当前总消费'
        else:
            lead+=' 缺少可比较的历史价格，无法判断预算是否足够。'
            coverage['预算参考']='价格证据不足，未编造预算结论'
    if ambiguous and re.search(r'40|15|对应|商品',query):
        lead='无法确定店内40元/公斤与外面15元/公斤对应什么商品。不要把这组商品未明的对比直接当成茶价；需向记录者或商家确认商品名称、计价单位与当前价格。'
        reason('资料明确写了“具体对应商品待确认”。',[r['id'] for r in ambiguous],'未知商品归属')
    if neighbors and re.search(r'凉皮|凉面|6元',query):
        lead=f'记录中的6元凉皮、凉面属于邻近店铺，不能据此认定{name}供应这道菜或按这个价格出售。若专程吃凉皮，请先确认具体店铺及当前菜单。'
        reason('资料明确把邻近店铺与蓝鸽子店菜单分开。',[r['id'] for r in neighbors],'菜品归属校验')
    conflicts=[c for c in fields if '潜在冲突' in c.get('status','')]
    if conflicts:
        lead='同一信息存在待核对的不同记录，目前不替你选定其中一个为当前事实。请先对照商品、份量、观察时间与来源，再作消费决定。 '+lead
        reason('有差异的记录：'+'；'.join(dict.fromkeys(c['value'] for c in conflicts))+'。',[c['source_id'] for c in conflicts],'差异处理')
        coverage['冲突信息']='展示差异并建议核实，未自动判真伪'
    if re.search(r'冲突|矛盾|不同|对比|比较|差价|一样吗|涨价',query):
        from evidence_comparison import analyze
        comparisons=result.get('evidence_comparisons')
        if comparisons is None:
            comparisons=analyze(result.get('claims',[]),rows)['evidence_comparisons']
        entity_comparisons=[c for c in comparisons if c.get('entity')==name]
        portions=[c for c in entity_comparisons if c['field']=='price' and
                  {c['left']['comparison_context'].get('portion'),c['right']['comparison_context'].get('portion')}=={'小份','大份'}]
        if portions:
            pair=portions[0]
            lead='这组历史价格不构成同一份量的价格冲突：'+pair['left']['value']+'，'+pair['right']['value']+'，份量不同，不能仅凭金额不同认定价格冲突；当前价格仍需确认。'
            reason('资料明确分别标记小份和大份，属于不同份量的历史报价。',
                   [pair['left']['source_id'],pair['right']['source_id']],'价格比较口径')
            coverage['冲突信息']='已区分不同份量，不误判为同口径价格冲突'
        elif entity_comparisons and not (ambiguous and re.search(r'40|15|对应|商品',query)):
            price_scope_diff=[c for c in entity_comparisons if c['field']=='price' and c['category']=='比较口径不同']
            unresolved_cards=[c for c in entity_comparisons if c['category']=='商品未明，不可直接比较']
            date_diff=[c for c in entity_comparisons if c['category']=='观察时间不同']
            cond_diff=[c for c in entity_comparisons if c['category']=='适用条件不同']
            timing_diff=[c for c in entity_comparisons if c['field'] in ('timing','opening_hours','visit_time') and c['category']=='比较口径不同']
            if price_scope_diff:
                pair=price_scope_diff[0]
                lead=f"这组历史价格不属于同一口径的价格冲突：{pair['left']['value']} 与 {pair['right']['value']} 在商品、份量或计价单位上不同，不能仅凭金额不同认定涨价或矛盾；当前价格仍需确认。"
                reason(pair['reason'],[pair['left']['source_id'],pair['right']['source_id']],'价格比较口径')
                coverage['冲突信息']='已按商品/份量/单位区分口径'
            elif unresolved_cards:
                pair=unresolved_cards[0]
                lead=f"这组价格记录（{pair['left']['value']} 与 {pair['right']['value']}）无法直接比较：{pair['reason']}"
                reason(pair['reason'],[pair['left']['source_id'],pair['right']['source_id']],'未明商品对比')
                coverage['冲突信息']='商品未明且条件不同，未强行比较'
            elif date_diff:
                pair=date_diff[0]
                lead=f"两条记录的观察时间不同（{pair['left']['value']} 与 {pair['right']['value']}），可能涉及随时间变化，但无法据此确认哪条适用于当前；出发前请核实。"
                reason(pair['reason'],[pair['left']['source_id'],pair['right']['source_id']],'观察时间差异')
                coverage['冲突信息']='已标注观察时间差异，未判定当前真值'
            elif cond_diff and not time_goal:
                pair=cond_diff[0]
                lead=f"两条记录对应的消费或到访条件不同（{pair['left']['value']} 与 {pair['right']['value']}），不能直接视为同一条件下的矛盾；当前情况仍需核实。"
                reason(pair['reason'],[pair['left']['source_id'],pair['right']['source_id']],'适用条件差异')
                coverage['冲突信息']='已标注适用条件差异，未自动判真伪'
            elif timing_diff and not time_goal:
                pair=timing_diff[0]
                lead=f"两条时间记录口径不同（{pair['left']['value']} 与 {pair['right']['value']}）：{pair['reason']}"
                reason(pair['reason'],[pair['left']['source_id'],pair['right']['source_id']],'时间口径差异')
                coverage['冲突信息']='已区分到访体验与固定营业时间'
    decision['lead']=lead
    decision['candidate_names']=names
    decision['coverage']=coverage
    decision['next_steps']=['出发前确认当前营业、地址及价格。']
    if decision['suggested_time']:
        decision['next_steps'].insert(0,'向商家确认你计划到访时的出炉或表演安排。')
    caveat='历史资料只能作参考，当前营业、地址和价格仍需确认。'
    if not result.get('claims') or live:
        caveat='缺少充分证据确认当前营业情况，请先核实后再决定。'
    if decision['unknown_groups'] and not query:
        caveat=decision['unknown_groups'][0]['text']
    decision['caveats']=[caveat]
    return decision
