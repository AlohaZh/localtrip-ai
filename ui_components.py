import re
import streamlit as st
from decision_support import build_decision,FIELD_LABELS,SOURCE_LABELS

COMPARISON_QUERY = re.compile(r'冲突|矛盾|不同|对比|比较|差价|涨价|价格|多少钱|几点|时段|营业|时间')

def show_result(result,key_prefix='',nested=False):
    decision=result.get('decision') or build_decision(result)
    if not nested:
        st.subheader('先看建议')
    if result.get('error'):
        st.error(result['answer'])
        if result.get('fallback'):
            st.info('模型调用失败，已切换为规则资料建议；下方不是新生成的AI回答。')
            show_result(result['fallback'],key_prefix=key_prefix+'fallback-',nested=True)
            return
        with st.expander('运行信息与完整记录（供测试）',expanded=False):
            st.write('模型用量：',result.get('usage') or '未提供或不适用')
            st.json(result)
        return
    elif not result.get('cards'):
        st.info(decision['lead'])
    else:
        with st.container(border=True):
            st.write(decision['lead'])
            if decision.get('suggested_time'):
                st.caption('到访参考：'+decision['suggested_time'])
    for text in dict.fromkeys(decision.get('caveats',[])):
        st.info(text)
    caption='规则演示，未调用模型' if result.get('mode')=='demo' else ('离线回放，不会发起模型请求' if result.get('execution')=='offline_replay' else '基于历史资料的参考建议')
    st.caption(caption+f" · 本次用时 {result.get('elapsed_ms',0)/1000:.1f} 秒")
    pipeline=result.get('semantic_pipeline',{})
    if pipeline.get('status') in ('fallback','synthesis_withheld','insufficient_evidence'):
        st.caption('模型语义复核或综合建议未完成，当前显示程序根据资料整理的保守建议。')
    elif pipeline.get('status')=='complete':
        st.caption('综合建议经过模型语义复核，仍不是独立人工或实时事实核验。')
    elif result.get('review_depth')=='quick' and result.get('execution')=='real_api':
        st.caption('快速建议：模型提取后由程序整理，未执行多阶段语义复核。')
    if decision.get('next_steps'):
        st.write('下一步：'+' '.join(dict.fromkeys(decision['next_steps'])))

    sources={s['id']:s for s in result.get('sources',[])}
    if decision.get('reasons') or result.get('cards') or sources:
        with st.expander('为什么这样建议 · 查看依据',expanded=False):
            for reason in decision.get('reasons',[]):
                st.write(reason['text'])
                labels=list(dict.fromkeys(SOURCE_LABELS.get(sources[s].get('source_type'),'所提供资料') for s in reason['source_ids'] if s in sources))
                if labels: st.caption('依据：'+'、'.join(labels))
            seen=set()
            for card in result.get('cards',[]):
                st.write('**'+card['name']+'**')
                for field in card.get('fields',[]):
                    identity=(card['name'],field.get('field'),field.get('value'),field.get('source_id'))
                    if identity in seen: continue
                    seen.add(identity)
                    st.write(FIELD_LABELS.get(field['field'],'补充信息')+'：'+field['value'])
                st.caption('以上为历史资料整理，不是当前营业或价格保证。')
            seen_links=set()
            for index,row in enumerate(sources.values()):
                url=row.get('source_url')
                if url:
                    published=' · 发布于'+row['published_at'] if row.get('published_at') else ''
                    link_key=(url,row.get('source_type'),published)
                    if link_key in seen_links: continue
                    seen_links.add(link_key)
                    st.link_button(SOURCE_LABELS.get(row.get('source_type'),'来源')+published,url,key=f'{key_prefix}evidence-link-{index}')
            st.caption('资料来自旅行经历的事实整理，不是已取得的原视频或评论逐字稿；来源记录未独立核验。')
    if 'evidence_comparisons' in result and 'source_relationships' in result:
        comparison={'evidence_comparisons':result['evidence_comparisons'],'source_relationships':result['source_relationships']}
    else:
        from evidence_comparison import analyze
        comparison = analyze(result.get('claims', []), list(sources.values()))
    has_comparable_claims=any(c.get('field') in ('price','opening_hours','visit_time','address') for c in result.get('claims',[]))
    show_comparison_box=bool(comparison['evidence_comparisons']) or (
        bool(sources) and (has_comparable_claims or bool(COMPARISON_QUERY.search(result.get('query','')))))
    if show_comparison_box:
        count=len(comparison['evidence_comparisons'])
        label=f'价格与时间有何不同 · 对照双方依据（{count}组）' if count else '价格与时间有何不同 · 对照双方依据'
        with st.expander(label, expanded=False):
            if not comparison['evidence_comparisons']:
                st.info('本次资料尚未形成两条可对照的价格或时间记录；不代表已经确认没有冲突。')
            for card in comparison['evidence_comparisons']:
                with st.container(border=True):
                    st.write('**'+str(card.get('entity') or '候选地点')+' · '+card['category']+'**')
                    st.write(card['reason'])
                    meta_fields=(('item','商品'),('portion','份量/规格'),('unit','单位'),('observation_date','观察日期'),('conditions','适用条件')) if card.get('field')=='price' else (
                        (('time_topic','时间主题'),('observation_date','观察日期'),('conditions','适用条件')) if card.get('field') in ('opening_hours','visit_time','timing') else (
                        (('observation_date','观察日期'),('conditions','适用条件'))))
                    for column, side in zip(st.columns(2), ('left','right')):
                        with column:
                            claim=card[side]
                            st.write(claim['value'])
                            st.write('资料片段：'+claim['quote'])
                            ctx=claim.get('comparison_context') or {}
                            for key,meta_label in meta_fields:
                                st.caption(meta_label+'：'+str(ctx.get(key) or '未知'))
                            source_row=sources.get(claim.get('source_id'),{})
                            st.caption('出处：'+str(source_row.get('locator') or '位置未知'))
                    st.caption(card['verdict'])
    if comparison['source_relationships']:
        with st.expander('这些资料是否属于独立来源', expanded=False):
            st.info('当前资料是历史事实整理，未确认独立佐证；来源数量不等于独立证据数量。')
            seen_relations=set()
            for relation in comparison['source_relationships']:
                left=sources.get(relation['left_source_id'])
                right=sources.get(relation['right_source_id'])
                if not left or not right: continue
                key=(left.get('locator'),right.get('locator'),relation['relationship'],relation['retelling_clue'])
                if key in seen_relations: continue
                seen_relations.add(key)
                st.write(relation['relationship']+'：'+str(left.get('locator') or left.get('entity'))+' ↔ '+str(right.get('locator') or right.get('entity')))
                if relation['retelling_clue']: st.caption(relation['retelling_clue'])
    unknowns=decision.get('unknown_groups',[])
    if unknowns:
        with st.expander(f'更多需要确认的信息（{len(unknowns)}项）',expanded=False):
            for group in unknowns:
                st.write(group['text'])
            st.caption('相同文字已合并；每项完整来源仍保留在详细记录中。')
    if result.get('context_notes'):
        with st.expander('容易混淆的相关信息',expanded=False):
            for text in dict.fromkeys(n['quote'] for n in result['context_notes']): st.write(text)
            st.caption('邻店信息、商品未明的对比不计入本店事实。')
    inferences=result.get('inferences',[])+result.get('rule_advice',[])
    if inferences:
        with st.expander('进一步解读 · 推断仍需确认',expanded=False):
            for infer in inferences:
                if infer.get('excluded_from_summary'):
                    st.caption('这条解释触发了证据边界提示，未用于首屏建议。')
                    for warning in infer.get('rule_warnings',[]): st.warning(warning)
                    st.write(infer['text'])
                else:
                    st.warning(infer['text'])
                st.caption('这是一种资料解读，不是已核验事实。')
    with st.expander('运行信息与完整记录（供测试）',expanded=False):
        st.caption('建议由程序依据引用资料和提问约束整理；模型原始推断的语义支持仍待审。')
        st.write('已处理字段：'+str(len(result.get('claims',[])))+'；来源片段：'+str(len(result.get('sources',[]))))
        st.write('模型用量：',result.get('usage') or '未提供或不适用')
        st.json(result)
