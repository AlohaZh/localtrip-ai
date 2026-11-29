"""Deterministic citation checks, source limitations and conservative comparisons.

No claim of semantic truth verification. No network or database writes.
"""
import re

UNKNOWN = re.compile(r'未知|待确认|待核验|待补录|未提供|无法确认|尚不明确')

def metadata(row):
    return {'observed_at':row['observed_at'],'ingested_at':row['ingested_at'],
            'status':'历史 / 观察日期未知' if row.get('freshness_status')=='historical' and not row['observed_at']
                     else ('历史' if row['observed_at'] else '时间未知'),
            'verification':'未核验信息：仅核对片段一致性，未实时核验',
            'epistemic_status':'事实整理片段，非逐字原始旅行引文' if row.get('text_nature')=='reconstructed_summary'
                               else '所提供文本摘录，非客观事实认证',
            'source_type':row.get('source_type'),'source_url':row.get('source_url'),
            'locator':row.get('locator'),'text_nature':row.get('text_nature'),
            'claim_type':{'subjective_evaluation':'personal_subjective','inference':'handoff_inference'}.get(row.get('source_type'),'source_assertion')}

def trusted_rows(rows):
    return {r['id']:r for r in rows if r.get('status')=='trusted' and r.get('kind')!='simulation'
            and isinstance(r.get('raw'),str) and r['raw'].strip()}

def price_scope(claim):
    """Compare one price only; different named items/portions/units may coexist."""
    value=claim['value']
    amounts=re.findall(r'\d+(?:\.\d+)?\s*元',value)
    if len(amounts)!=1: return None
    prefix=value[:value.find(amounts[0])].strip(' ：:，,')
    # Pure numeric fixtures have no item scope: report only a conditional difference.
    unit=next((x for x in ('公斤','千克','斤','一壶','每壶','每人','人均','小份','大份') if x in value),'未明单位')
    return (prefix,unit)

def time_scope(claim):
    quote=claim['quote']
    if re.search(r'关门|打烊|闭店',quote): return 'closing'
    if re.search(r'开门|开始营业|开业',quote): return 'opening'
    return 'unspecified_hours'

def compare_claims(claims,sources):
    for i,c in enumerate(claims):
        for x in claims[i+1:]:
            if (c['field']!=x['field'] or c['field'] not in ('price','opening_hours','address')
                or c['source_id']==x['source_id'] or c['value']==x['value']): continue
            a,b=sources[c['source_id']],sources[x['source_id']]
            if (a['city'],a['entity'])!=(b['city'],b['entity']): continue
            if c['field']=='price':
                left,right=price_scope(c),price_scope(x)
                if left is None or right is None or left!=right: continue
            if c['field']=='opening_hours' and time_scope(c)!=time_scope(x): continue
            if c['field']=='address' and (c['value'] in x['value'] or x['value'] in c['value']): continue
            if a.get('observed_at') and b.get('observed_at') and a['observed_at']!=b['observed_at']:
                for item in (c,x):
                    item.setdefault('comparison_notes',[]).append('不同观察时间的记录，不能仅凭值不同认定冲突')
                continue
            for item in (c,x):
                if '潜在冲突' not in item['status']:
                    item['status']+=' / 潜在冲突（未判定真假）'
                item['conflict_basis']='同实体跨来源的可比较标量有差异；商品、口径及有效时段仍需人工核对'

def process_claims(proposal,rows,allowed_fields):
    sources=trusted_rows(rows)
    result={'claims':[],'unknowns':[],'context_notes':[],'rejected':[]}
    claims=proposal.get('claims',[]) if isinstance(proposal,dict) else []
    if not isinstance(claims,list): raise ValueError('claims 必须为列表')
    seen=set()
    for index,c in enumerate(claims[:100]):
        def reject(reason,disposition='invalid'):
            result['rejected'].append({'reason':reason,'claim_index':index,'disposition':disposition})
        if not isinstance(c,dict): reject('字段格式错误'); continue
        sid=c.get('source_id')
        row=sources.get(sid) if isinstance(sid,str) else None
        quote,value=c.get('quote'),c.get('value')
        if (not row or c.get('field') not in allowed_fields or not isinstance(quote,str)
            or not quote.strip() or quote not in row['raw'] or not isinstance(value,str)
            or not value.strip() or value not in quote):
            reject('引用、字段或值未通过原文校验'); continue
        key=(sid,c['field'],value,quote)
        if key in seen: continue
        seen.add(key)
        item={k:c[k] for k in ('field','value','source_id','quote')}|metadata(row)
        restricted=row.get('source_type') in ('context_not_poi_menu','unresolved_comparison','inference')
        # An unknown state is not an asserted opening time, price or item identity.
        # Retain its exact qualification separately instead of erasing it.
        if UNKNOWN.search(value):
            clauses=[p.strip() for p in re.split(r'[；。]',value) if p.strip()]
            factual=[p for p in clauses if not UNKNOWN.search(p)]
            unknown_parts=[p for p in clauses if UNKNOWN.search(p)]
            if not restricted and len(clauses)>1 and factual and unknown_parts:
                for part in unknown_parts:
                    result['unknowns'].append(item|{'value':part,'status':item['status']+' / 未知说明',
                        'target_field':c['field'],'origin':'model_quoted_limitation'})
                for part in factual:
                    part_key=(sid,c['field'],part,quote)
                    if part_key not in seen:
                        seen.add(part_key)
                        result['claims'].append(item|{'value':part})
                continue
            result['unknowns'].append(item|{'status':item['status']+' / 未知说明',
                'target_field':'item_identity' if row.get('source_type')=='unresolved_comparison' else c['field'],
                'origin':'model_quoted_limitation'})
            continue
        if restricted and c['field'] in ('price','address','opening_hours','dish'):
            result['context_notes'].append(item|{'status':item['status']+' / 仅供上下文，不填入本店事实字段'})
            reject('旁店、商品未明或推断内容不得转为该店事实字段；已保留为上下文','context_only')
            continue
        result['claims'].append(item)
    # Preserve explicit source limitations even when the model never extracts
    # them or classifies them into a restricted factual field. These are copied
    # source clauses, NOT model generations or independent unknown-handling scores.
    for sid,row in sources.items():
        for clause in re.split(r'[。；\n]',row['raw']):
            clause=clause.strip(' -|')
            if not clause or not UNKNOWN.search(clause): continue
            if any(u['source_id']==sid and u['value'] in clause for u in result['unknowns']): continue
            result['unknowns'].append({'field':'source_limitation','target_field':'item_identity' if row.get('source_type')=='unresolved_comparison' else 'unspecified',
                'value':clause,'quote':clause,'source_id':sid,**metadata(row),
                'origin':'program_source_excerpt'})
    compare_claims(result['claims'],sources)
    return result

def process_inferences(proposal,rows):
    sources=trusted_rows(rows)
    values=proposal.get('inferences',[]) if isinstance(proposal,dict) else []
    if not isinstance(values,list): raise ValueError('inferences 必须为列表')
    accepted,rejected=[],[]
    for index,item in enumerate(values[:20]):
        ids=item.get('source_ids') if isinstance(item,dict) else None
        if (not isinstance(ids,list) or not ids or any(not isinstance(s,str) or s not in sources for s in ids)
            or not isinstance(item.get('text'),str) or not 0<len(item['text'])<=1000):
            rejected.append({'inference_index':index,'reason':'推断格式错误或引用不在本次可信检索来源中'}); continue
        ids=list(dict.fromkeys(ids))
        warnings=[]
        for clause in re.split(r'[。；;]',item['text']):
            # Narrow guards for observed overclaims, not a full semantic verifier.
            def locally_negated(match):
                return bool(re.search(r'不能|无法|不足以|并非|不代表|不一定|未必|没有证据|不保证',clause[max(0,match.start()-12):match.end()]))
            goods=re.search(r'(?:对应)?商品(?:确实|肯定|一定)?不同',clause)
            live_claim=re.search(r'(?:今天|明天|现在|当前|今晚).{0,12}(?:一定|肯定|保证).{0,12}(?:营业|开门|表演|热闹)',clause)
            local_claim=re.search(r'(?:证明|表明|说明).{0,8}当地(?:居民|人).{0,5}(?:都|普遍)(?:认可|喜欢)',clause)
            if (goods and not locally_negated(goods) and any(sources[s].get('source_type')=='unresolved_comparison' for s in ids)):
                warnings.append('来源只说具体商品待确认，不能断言对应商品不同')
            if live_claim and not locally_negated(live_claim):
                warnings.append('没有实时核验，不能保证当前或未来的营业、演出及氛围')
            if local_claim and not locally_negated(local_claim):
                warnings.append('个人记录或热度线索不能证明当地居民普遍认可')
        accepted.append({'text':item['text'],'source_ids':ids,
            'status':'模型推断 / 未核验，不作为事实或自动入库',
            'citation_check':'只校验引用属于本次可信检索；不代表来源在语义上支持推断',
            'semantic_review':'rule_flagged' if warnings else 'pending',
            'rule_warnings':list(dict.fromkeys(warnings)),
            'excluded_from_summary':bool(warnings),
            'kind':item.get('kind') if item.get('kind') in ('visit_time','preference','budget','conflict','verification','association') else 'association',
            'references':[{'source_id':sid,'quote':sources[sid]['raw'],
                           'locator':sources[sid].get('locator'),'source_url':sources[sid].get('source_url'),
                           'text_nature':sources[sid].get('text_nature')} for sid in ids]})
    return accepted,rejected
