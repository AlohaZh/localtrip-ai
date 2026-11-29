"""Conservative, quote-derived comparison context. Never establishes live truth."""
import re
from itertools import combinations

PORTIONS = ('特大份', '大份', '中份', '小份', '整只', '半只', '单人份', '双人份', '单人', '双人', '套餐', '单点')
UNITS = ('公斤', '千克', '每斤', '一壶', '每壶', '一碗', '每碗', '一份', '每份', '一个', '每个', '一串', '每串', '每人', '人均', '斤', '位')
LOCATION_CONDITIONS = ('店内', '外面', '店外', '堂食', '打包', '外带', '外卖', '邻近店铺')
TIME_TOPICS = (
    (('首炉', '第一批', '刚出炉'), '首炉/出炉时间'),
    (('表演', '演出'), '表演时段'),
    (('关门', '打烊', '闭店'), '关门/打烊时间'),
    (('开门', '开始营业', '开业', '营业时间'), '开门/营业时间'),
    (('商贩未营业', '夜间场景', '夜景', '市集氛围'), '市集时段与氛围观察'),
    (('个人体验', '到访', '到店'), '个人到访/体验时段'),
)


def _extract_conditions(value, quote):
    found = []
    for token in LOCATION_CONDITIONS:
        if token in value:
            found.append(token)
    # Only scan quote for explicit flavor/bundle/availability clauses when close to value.
    scope = value if len(quote) > len(value) + 25 else (value + ' ' + quote)
    if '有辣与不辣选择' in scope:
        found.append('辣/不辣可选')
    else:
        for token in ('不辣', '微辣', '免辣'):
            if token in value:
                found.append(token)
    for token in ('配酸奶及小菜', '搭配窝窝馕', '搭配洋葱', '鸽子与汤分开'):
        if token in value:
            found.append(token)
    for token in ('到店较晚', '白天到访', '夜间场景', '早晨'):
        if token in value:
            found.append(token)
    deduped = list(dict.fromkeys(found))
    return '、'.join(deduped) if deduped else None


def _extract_time_topic(value, quote):
    for text in (value, quote):
        for keywords, label in TIME_TOPICS:
            if any(k in text for k in keywords):
                return label
    return None


def _clean_item(text, portion, unit):
    cleaned = text.strip(' ：:，,、/|（）()')
    for token in LOCATION_CONDITIONS + ('历史价格', '价格', '约', '大概', '左右'):
        cleaned = cleaned.replace(token, '')
    if portion:
        cleaned = cleaned.replace(portion, '')
    if unit:
        cleaned = re.sub(r'[/每]?' + re.escape(unit), '', cleaned)
    cleaned = re.split(r'[，,；;。]', cleaned)[0].strip(' ：:，,、/|（）()每的')
    return cleaned or None


def context(claim, source):
    value = claim.get('value', '')
    quote = claim.get('quote', '')
    amounts = re.findall(r'\d+(?:\.\d+)?\s*元', value)
    matched_portions = [x for x in PORTIONS if x in value]
    portion = matched_portions[0] if len(matched_portions) == 1 else None
    unit = next((x for x in UNITS if x in value), None)
    item = None
    if len(amounts) == 1:
        before, after = value.split(amounts[0], 1)
        item = _clean_item(before, portion, unit)
        if not item:
            # Handle amount-first forms such as "3元酸奶刨冰" while keeping "40元/公斤" item=None.
            suffix = re.split(r'(?:配|搭配)', after)[0]
            item = _clean_item(suffix, portion, unit)
        if not item and portion and quote and value in quote:
            # If split excerpt like "小份30元" came from "缸子肉小份30元、大份35元", recover explicit item from same clause.
            clause = next((p for p in re.split(r'[；;。\n]', quote) if value in p), '')
            m = re.search(r'([\u4e00-\u9fff]{2,8})(?:特大份|大份|中份|小份|整只|半只|单人份|双人份)\s*\d+(?:\.\d+)?\s*元', clause)
            if m:
                item = _clean_item(m.group(1), None, None)
    timing = _extract_time_topic(value, quote)
    conditions = _extract_conditions(value, quote)
    return {'item': item, 'portion': portion, 'unit': unit,
            'amount': amounts[0] if len(amounts) == 1 else None,
            'observation_date': source.get('observed_at'),
            'time_topic': timing, 'conditions': conditions,
            'basis': '仅从本条字段值及引用提取；空值代表未提供，不推定相同条件',
            'quote': quote}


def relationship(a, b):
    same_document = bool(a.get('document_sha256') and a.get('document_sha256') == b.get('document_sha256'))
    same_excerpt = bool(a.get('raw') and a.get('raw') == b.get('raw'))
    same_url = bool(a.get('source_url') and a.get('source_url') == b.get('source_url'))
    if same_excerpt or (same_document and a.get('locator') and a.get('locator') == b.get('locator')):
        label = '同一整理片段拆分'
    elif same_url:
        label = '同一链接的记录'
    elif same_document:
        label = '同一交接文档中的不同记录'
    else:
        label = '来源关系未知'
    chain = same_excerpt and bool(re.search(r'评论区.*(?:指路|找到)|转述|转载', a.get('raw', '')))
    return {'left_source_id': a['id'], 'right_source_id': b['id'],
            'relationship': label, 'independence': '未确认独立',
            'retelling_clue': '整理片段记载评论指路或转述链，未取得原始内容核验' if chain else None,
            'explanation': '记录编号、链接或作者不同均不能单独证明独立佐证。'}


def _make_card(entity, field, category, reason, left, right, sa, sb):
    return {'entity': entity, 'field': field, 'category': category,
            'reason': reason, 'left': dict(left), 'right': dict(right),
            'source_relationship': relationship(sa, sb),
            'verdict': '未判定事实矛盾或来源真假；不自动选择胜出来源'}


def analyze(claims, rows):
    sources = {s['id']: s for s in rows if s.get('status') == 'trusted' and s.get('kind') != 'simulation'}
    for claim in claims:
        if claim.get('source_id') in sources:
            claim['comparison_context'] = context(claim, sources[claim['source_id']])
    relations = [relationship(a, b) for a, b in combinations(sources.values(), 2)
                 if (a.get('city'), a.get('entity')) == (b.get('city'), b.get('entity'))]
    # A model may return both portion prices as one field or omit the field.
    # Derive only explicit portion/amount substrings from admitted source text;
    # keep these comparison-only excerpts separate from model facts and scores.
    candidates = list(claims)
    portion_pattern = r'(?:特大份|大份|中份|小份|整只|半只|单人份|双人份)\s*\d+(?:\.\d+)?\s*元'
    for source in sources.values():
        if source.get('source_type') in ('context_not_poi_menu', 'unresolved_comparison', 'inference'):
            continue
        for match in re.finditer(portion_pattern, source.get('raw', '')):
            value = match.group(0)
            if any(c.get('source_id') == source['id'] and c.get('value') == value for c in candidates):
                continue
            excerpt = {'source_id': source['id'], 'field': 'price', 'value': value,
                       'quote': source['raw'], 'origin': 'program_comparison_excerpt'}
            excerpt['comparison_context'] = context(excerpt, source)
            candidates.append(excerpt)

    cards = []
    seen_cards = set()

    def add_card(card):
        key = (card['entity'], card['field'], card['left']['source_id'], card['left']['value'],
               card['right']['source_id'], card['right']['value'])
        if key not in seen_cards:
            seen_cards.add(key)
            cards.append(card)

    for a, b in combinations(candidates, 2):
        if a.get('source_id') not in sources or b.get('source_id') not in sources:
            continue
        sa, sb = sources[a['source_id']], sources[b['source_id']]
        if (sa.get('city'), sa.get('entity')) != (sb.get('city'), sb.get('entity')):
            continue
        if a['value'] == b['value'] and a['field'] == b['field']:
            continue
        if a['source_id'] == b['source_id'] and a['field'] == b['field'] and (
                a['value'] in b['value'] or b['value'] in a['value']):
            continue
        pair_fields = {a['field'], b['field']}
        if pair_fields == {'opening_hours', 'visit_time'}:
            add_card(_make_card(
                sa.get('entity'), 'timing', '比较口径不同',
                '营业时间记录与个人到访/体验时段口径不同，个人到访时段不能直接等同于固定营业或表演时间。',
                a, b, sa, sb))
            continue
        if a['field'] != b['field'] or a['field'] not in ('price', 'opening_hours', 'visit_time', 'address'):
            continue
        ca, cb = a['comparison_context'], b['comparison_context']
        category, reason = '信息不足，暂不能直接比较', '缺少相同商品、时间或适用条件的证据。'
        if a['field'] == 'price' and any(ca[k] and cb[k] and ca[k] != cb[k] for k in ('item', 'portion', 'unit')):
            category, reason = '比较口径不同', '商品、份量或计价单位明确不同；不能仅凭金额判断涨价或矛盾。'
        elif ca['observation_date'] and cb['observation_date'] and ca['observation_date'] != cb['observation_date']:
            category, reason = '观察时间不同', '可能涉及时间变化，尚不能确定发生了变化或哪条适用于当前。'
        elif ca['time_topic'] and cb['time_topic'] and ca['time_topic'] != cb['time_topic']:
            category, reason = '比较口径不同', '到访、首炉、开门、表演和市集观察不能互相替代。'
        elif ca['conditions'] and cb['conditions'] and ca['conditions'] != cb['conditions']:
            category, reason = '适用条件不同', '两条记录带有不同的消费、位置或时段条件，不能直接视为同一条件下的矛盾。'
        add_card(_make_card(sa.get('entity'), a['field'], category, reason, a, b, sa, sb))

    # Surface explicit unresolved_comparison quotes (e.g., 店内40元/公斤 vs 外面15元/公斤)
    # strictly as comparison-only excerpts without promoting them into POI price claims.
    unresolved_pattern = r'(?:店内|外面|店外)\s*\d+(?:\.\d+)?\s*元(?:/(?:公斤|千克|斤|壶|份))?'
    for source in sources.values():
        if source.get('source_type') != 'unresolved_comparison':
            continue
        matches = [m.group(0) for m in re.finditer(unresolved_pattern, source.get('raw', ''))]
        if len(matches) >= 2:
            left = {'source_id': source['id'], 'field': 'price', 'value': matches[0],
                    'quote': source['raw'], 'origin': 'unresolved_comparison_excerpt'}
            right = {'source_id': source['id'], 'field': 'price', 'value': matches[1],
                     'quote': source['raw'], 'origin': 'unresolved_comparison_excerpt'}
            left['comparison_context'] = context(left, source)
            right['comparison_context'] = context(right, source)
            add_card(_make_card(
                source.get('entity'), 'price', '商品未明，不可直接比较',
                '资料明确标注对应商品待确认，且位置/渠道不同；不能据此认定同商品差价或本店茶价。',
                left, right, source, source))

    # Surface explicit day-vs-night / scene-vs-visit contrasts across admitted sources of the same entity.
    by_entity = {}
    for source in sources.values():
        by_entity.setdefault((source.get('city'), source.get('entity')), []).append(source)
    for (city, entity), group in by_entity.items():
        night_sources = [s for s in group if s.get('source_type') == 'historical_video' and '夜间场景' in s.get('raw', '')]
        day_sources = [s for s in group if s.get('source_type') == 'personal_observation' and '白天到访' in s.get('raw', '')]
        if night_sources and day_sources:
            ns, ds = night_sources[0], day_sources[0]
            left = {'source_id': ns['id'], 'field': 'timing', 'value': '纪录片展示夜间场景',
                    'quote': ns['raw'], 'origin': 'program_comparison_excerpt'}
            right = {'source_id': ds['id'], 'field': 'timing', 'value': '个人白天到访，很多商贩未营业',
                     'quote': ds['raw'], 'origin': 'program_comparison_excerpt'}
            left['comparison_context'] = context(left, ns)
            right['comparison_context'] = context(right, ds)
            add_card(_make_card(
                entity, 'timing', '适用条件不同',
                '两条记录对应的时段与场景不同（纪录片夜间场景 vs 个人白天到访），不能据此断言当前营业或特定上午的热闹程度。',
                left, right, ns, ds))

    return {'evidence_comparisons': cards, 'source_relationships': relations}
