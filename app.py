import json
import os
import streamlit as st
import core as _core
import inspect
import importlib
# A running Streamlit process can retain core from before the depth option
# was added while re-running the updated page. Refresh before binding functions.
if 'semantic' not in inspect.signature(_core.run).parameters:
    importlib.invalidate_caches()
    importlib.reload(_core)
from core import connect, baseline, ingest, run, knowledge, start_task, submit_task
from image_ocr import MAX_IMAGES, extract_text_from_images, vision_config
import note_analyzer as _note_analyzer
if not hasattr(_note_analyzer, 'compare_two_notes') or not hasattr(_note_analyzer, 'format_checklist_markdown'):
    importlib.invalidate_caches()
    importlib.reload(_note_analyzer)
from note_analyzer import (
    SAMPLE_NOTES,
    SAMPLE_COMPARE_PAIRS,
    analyze_note_rules,
    analyze_note_llm,
    compare_two_notes,
    format_checklist_markdown,
)
from phase2_logic import structured_search
from public_config import (
    sync_secrets_to_env, is_public_demo, api_configured,
    public_api_limit, remaining_public_quota, consume_public_quota, ensure_seeded,
)
from replay_snapshots import QUICK_PRESETS, load_replay_snapshots
from ui_components import show_result

st.set_page_config(page_title='LocalTrip AI', page_icon='🧭', layout='wide')
sync_secrets_to_env()
PUBLIC_DEMO = is_public_demo()
db = connect()
ensure_seeded(db)


def _render_interactive_checklist(checklist: list, scope_key: str, title: str = 'LocalTrip AI 出发前待核实清单'):
    st.markdown('**✅ 出发前待核实清单（可勾选，支持一键复制到手机备忘录）**')
    if not checklist:
        st.caption('暂无额外待核实项。')
        return
    checked_flags = []
    for idx, chk in enumerate(checklist):
        done = st.checkbox(chk, key=f'{scope_key}-chk-{idx}')
        checked_flags.append(bool(done))
    done_count = sum(1 for x in checked_flags if x)
    st.caption(f'核实进度：{done_count} / {len(checklist)} 项已勾选')
    md_text = format_checklist_markdown(checklist, checked_flags, title=title)
    with st.expander('📋 一键复制 / 导出核实清单（Markdown）', expanded=False):
        st.caption('点击代码块右上角即可一键复制，直接粘贴到微信收藏、苹果备忘录或 Notion。')
        st.code(md_text, language='markdown')
        st.download_button(
            '下载核实清单 (.md)',
            md_text,
            file_name='localtrip-checklist.md',
            mime='text/markdown',
            key=f'{scope_key}-download-md',
        )


if PUBLIC_DEMO:
    st.sidebar.info('🌐 公开体验模式：仅开放安全只读查询与内存级笔记解析，不修改共享知识库。')
    if api_configured():
        st.sidebar.caption(f'本会话剩余 AI 调用次数：{remaining_public_quota(st.session_state)} / {public_api_limit()}')
    else:
        st.sidebar.caption('当前为免费体验版（规则检索 + 中文截图 OCR + 真实 AI 实测回放，无需配置 API Key）。')

# Keep对照实验工作台 as sidebar checkbox[0] for test/workflow consistency.
if st.sidebar.checkbox('进入隔离的对照实验工作台'):
    from study_ui import render
    render(db)
    db.close()
    st.stop()

show_research_tabs = True
if PUBLIC_DEMO:
    show_research_tabs = st.sidebar.checkbox(
        '显示研究者/评测扩展标签',
        value=False,
        help='开启后可查看传统结构化检索、隔离区与知识库、用户任务测试和人工阅读基线。',
    )
else:
    if st.sidebar.checkbox('进入独立评分工作台'):
        from semantic_work.review_ui import render
        render()
        db.close()
        st.stop()

st.title('🧭 LocalTrip AI')
st.caption('种草之后，帮你判断去哪、何时去、以及出发前需要确认什么。支持广州/喀什体验库查询与任意城市旅行笔记/截图实时防白跑解析。')

if PUBLIC_DEMO and not show_research_tabs:
    tab, note_tab, favorites = st.tabs(['自然语言咨询', '笔记/截图防白跑解析', '我的收藏'])
    search = intake = tasks = manual = None
else:
    tab, note_tab, search, intake, tasks, manual, favorites = st.tabs(
        ['自然语言咨询', '笔记/截图防白跑解析', '传统数据库搜索', '隔离区与知识库', '用户任务测试', '人工阅读资料', '我的收藏']
    )

with tab:
    # Apply any pending quick-preset query before instantiating the text_area widget.
    if '_pending_quick_query' in st.session_state:
        pending_q = st.session_state.pop('_pending_quick_query')
        st.session_state['main-query-input'] = pending_q
        quick_res = run(db, pending_q, 'demo', record=False, semantic=False)
        quick_res['original_question'] = pending_q
        quick_res['resolved_followup'] = None
        st.session_state['last_result'] = quick_res

    if 'main-query-input' not in st.session_state:
        st.session_state['main-query-input'] = '我晚上 22:00 到喀什，还能体验部分店家开门的氛围吗？'

    mode = st.radio(
        '运行模式',
        ['demo', 'api'],
        index=1 if os.getenv('LOCALTRIP_MODE') == 'api' else 0,
        horizontal=True,
        format_func=lambda x: '规则演示（不调用模型）' if x == 'demo' else 'AI 辅助（使用已配置的模型）',
    )
    depth = 'quick'
    if mode == 'api':
        depth = st.selectbox(
            '回答方式',
            ['quick', 'deep'],
            format_func=lambda x: '快速建议（1次模型请求，未做深度复核）' if x == 'quick' else '深度复核（最多4次模型请求）',
        )
        st.caption('会将问题和匹配资料发送给已配置服务；快速模式减少请求次数，不代表与深度模式有相同的验证强度。')
    query = st.text_area('描述城市、到达时间、想体验的氛围', key='main-query-input')
    record = st.checkbox(
        '自愿保存本次耗时与数量统计',
        help='不保存问题、回答、密钥或用户标识；下载完整结果可能包含你的问题及相关资料。',
    ) if not PUBLIC_DEMO else False
    use_context = st.checkbox('这是追问，沿用上一条的单个候选地点', value=False)
    clarify_notice = None
    # Keep 分析与检索 as button[0] in main page for UI regression compatibility.
    if st.button('分析与检索', type='primary'):
        if not query.strip() or len(query) > 4000:
            st.error('请输入 1–4000 字的问题')
        else:
            from product_features import followup_question
            effective, clarify = followup_question(query, st.session_state.get('last_result'), explicit=True) if use_context else (query, None)
            if clarify:
                clarify_notice = clarify
                st.info(clarify)
            elif mode == 'api' and PUBLIC_DEMO and not api_configured():
                st.info('公网免费体验版已开启「规则检索 + 中文截图 OCR + 真实 AI 实测回放」，未配置云端付费 API；可切换「规则演示」实时检索，或直接展开下方「真实 DeepSeek API 快速 vs 深度实测回放」零费用查看大模型对比效果。')
            elif mode == 'api' and PUBLIC_DEMO and not consume_public_quota(st.session_state, 1):
                st.warning('本次公开体验 AI 额度已用完，请切换为「规则演示（不调用模型）」继续体验。')
            else:
                with st.spinner('正在整理建议与依据'):
                    result = run(db, effective, mode, record=record, semantic=depth == 'deep')
                result['original_question'] = query
                result['resolved_followup'] = effective if effective != query else None
                st.session_state['last_result'] = result

    st.caption('⚡ 一键试问高频防白跑场景（点击立即查看双侧对照与避坑结论）：')
    preset_cols = st.columns(len(QUICK_PRESETS))
    for idx, (col, preset) in enumerate(zip(preset_cols, QUICK_PRESETS)):
        with col:
            if st.button(preset['label'], key=f'quick-preset-{idx}', use_container_width=True):
                st.session_state['_pending_quick_query'] = preset['query']
                st.rerun()

    if 'last_result' in st.session_state:
        result = st.session_state['last_result']
        if clarify_notice:
            st.caption('以下仍为上一条查询结果：')
        if result.get('resolved_followup'):
            st.caption('本次按以下地点追问：' + result['resolved_followup'])
        show_result(result)
        from product_features import save_favorite, list_favorites
        if PUBLIC_DEMO:
            pub_favs = st.session_state.setdefault('_public_favorites', [])
            saved_ids = {f['poi_id'] for f in pub_favs}
        else:
            saved_ids = {f['poi_id'] for f in list_favorites(db)}
        fav_notice = st.session_state.pop('favorite_notice', None)
        if fav_notice:
            st.success(f'已收藏 {fav_notice}，可在“我的收藏”查看。')
        for card in result.get('cards', []):
            poi = db.execute('SELECT id FROM poi WHERE city=? AND name=?', (card['city'], card['name'])).fetchone()
            if not poi:
                continue
            if poi['id'] in saved_ids:
                st.button('已收藏 · ' + card['name'], key='favorite-' + poi['id'], disabled=True)
            elif st.button('收藏 · ' + card['name'], key='favorite-' + poi['id']):
                if PUBLIC_DEMO:
                    st.session_state.setdefault('_public_favorites', []).append(
                        {'poi_id': poi['id'], 'city': card['city'], 'name': card['name']}
                    )
                else:
                    save_favorite(db, poi['id'])
                st.session_state['favorite_notice'] = card['name']
                st.rerun()
        with st.expander('保存本次结果', expanded=False):
            st.caption('完整记录可能包含你的提问、引用资料和技术字段，请按需保存。')
            st.download_button('下载本次完整结果', json.dumps(result, ensure_ascii=False, indent=2), 'localtrip-result.json')

    replay_bundle = load_replay_snapshots()
    replay_cases = replay_bundle.get('cases', [])
    if replay_cases:
        with st.expander('🤖 真实 DeepSeek API「快速 vs 深度」实测回放（0 API 零费用体验）', expanded=False):
            st.caption(
                f"{replay_bundle.get('note', '')} · 模型：{replay_bundle.get('model_label', 'deepseek-flash')} · 实测日期：{replay_bundle.get('source_run_date', '')}"
            )
            case_labels = [f"{c['id']} · {c['title']}" for c in replay_cases]
            chosen_idx = st.selectbox(
                '选择一道真实回归题查看「快速建议 vs 深度复核」并排对比',
                range(len(replay_cases)),
                format_func=lambda i: case_labels[i],
                key='replay-case-select',
            )
            rc = replay_cases[chosen_idx]
            st.markdown(f"**原提问：**{rc['query']}")
            q_col, d_col = st.columns(2)
            with q_col:
                st.markdown(f"#### ⚡ 快速建议（1 次请求 · {rc['quick_sec']}s · {rc['quick_tokens'] or '-'} Token）")
                show_result(rc['quick'], key_prefix=f"replay-q-{rc['id']}-", nested=True)
            with d_col:
                st.markdown(f"#### 🔎 深度复核（最多 4 次请求 · {rc['deep_sec']}s · {rc['deep_tokens'] or '-'} Token）")
                show_result(rc['deep'], key_prefix=f"replay-d-{rc['id']}-", nested=True)

with note_tab:
    st.subheader('粘贴笔记、上传攻略截图或交叉比对两篇笔记，一键生成「防白跑」决策卡')
    st.caption('不限城市，支持单篇拆解、多张攻略截图自动识字，以及两篇矛盾笔记交叉对照；仅在本次会话内存中分析，绝不写入系统知识库。')
    input_source = st.radio(
        '选择输入方式',
        ['paste', 'image', 'compare'],
        horizontal=True,
        key='note-input-source',
        format_func=lambda x: {
            'paste': '📝 粘贴单篇笔记 / 评论',
            'image': '📷 上传攻略截图（自动识字）',
            'compare': '🔀 两篇笔记交叉对比',
        }[x],
    )

    if input_source in ('paste', 'image'):
        note_mode = st.radio(
            '解析方式',
            ['rule', 'api'],
            horizontal=True,
            key='note-mode',
            format_func=lambda x: '本地规则快速拆解（0 API，即时出结果）' if x == 'rule' else 'AI 深度解析（原文连续子串 + 数字白名单强校验）',
        )
        if input_source == 'paste':
            sample_names = ['自定义粘贴'] + list(SAMPLE_NOTES.keys())
            chosen_sample = st.selectbox('快速加载真实示例（或选“自定义粘贴”）', sample_names, key='note-sample-select')
            prev_sample = st.session_state.get('_loaded_note_sample', '自定义粘贴')
            if chosen_sample != prev_sample:
                if chosen_sample == '自定义粘贴':
                    st.session_state['note-input-text'] = ''
                    st.session_state['note-arrival-text'] = ''
                else:
                    st.session_state['note-input-text'] = SAMPLE_NOTES[chosen_sample]['note']
                    st.session_state['note-arrival-text'] = SAMPLE_NOTES[chosen_sample]['arrival']
                st.session_state.pop('note_result', None)
                st.session_state.pop('note_ocr_meta', None)
                st.session_state['_loaded_note_sample'] = chosen_sample
        user_arrival = st.text_input(
            '你的计划到达时间 / 出行场景（可选，例如：17:30 到店 / 12 月冬季去川西 / 白天逛市集）',
            key='note-arrival-text',
        )
        if input_source == 'paste':
            note_text = st.text_area(
                '请复制笔记正文/评论文字粘贴到此处（暂不支持直接解析链接）',
                height=160,
                key='note-input-text',
                placeholder='可直接复制小红书正文或评论粘贴到此处，如：17:00 开门、冬季易封路、淡季票价等……',
            )
            if st.button('开始防白跑解析', type='primary', key='note-analyze-btn'):
                if not (note_text or '').strip() or len(note_text) > 6000:
                    st.error('请粘贴 1–6000 字的旅行笔记或攻略内容。')
                elif note_mode == 'api' and PUBLIC_DEMO and not api_configured():
                    st.info('公网免费体验版未配置云端付费 API，本次已自动使用「本地规则快速拆解（0 API）」生成结果（本地部署配置 Key 后可启用大模型深度解析）。')
                    st.session_state['note_result'] = analyze_note_rules(note_text, user_arrival)
                elif note_mode == 'api' and PUBLIC_DEMO and not consume_public_quota(st.session_state, 1):
                    st.warning('本次公开体验 AI 额度已用完，请切换为「本地规则快速拆解（0 API）」继续体验。')
                else:
                    with st.spinner('正在拆解到达时段、避坑约束与核实清单'):
                        if note_mode == 'api':
                            st.session_state['note_result'] = analyze_note_llm(note_text, user_arrival)
                        else:
                            st.session_state['note_result'] = analyze_note_rules(note_text, user_arrival)
        else:
            uploaded_imgs = st.file_uploader(
                f'上传小红书 / 攻略截图（支持 PNG / JPG / WEBP，最多 {MAX_IMAGES} 张，单张 ≤ 5MB）',
                type=['png', 'jpg', 'jpeg', 'webp'],
                accept_multiple_files=True,
                key='note-img-uploader',
            )
            if uploaded_imgs:
                if len(uploaded_imgs) > MAX_IMAGES:
                    st.warning(f'单次最多识别 {MAX_IMAGES} 张截图，已仅展示前 {MAX_IMAGES} 张。')
                    uploaded_imgs = uploaded_imgs[:MAX_IMAGES]
                thumb_cols = st.columns(len(uploaded_imgs))
                for col, f in zip(thumb_cols, uploaded_imgs):
                    with col:
                        st.image(f, caption=f.name, width=220)
                if st.button('🔍 识别截图文字并直接防白跑解析', type='primary', key='note-ocr-btn'):
                    use_vision = bool(vision_config())
                    if use_vision and PUBLIC_DEMO and not consume_public_quota(st.session_state, 1):
                        use_vision = False
                        st.info('公开体验视觉 AI 额度已用完，本次自动使用免费本地中文 OCR 识字。')
                    with st.spinner('正在识别截图中的文字并拆解防白跑要素'):
                        try:
                            ocr_out = extract_text_from_images(
                                [(f.name, f.getvalue()) for f in uploaded_imgs],
                                prefer_vision=use_vision,
                            )
                        except ValueError as exc:
                            ocr_out = {'ok': False, 'error': str(exc), 'text': '', 'engines': [], 'warnings': []}
                    if not ocr_out['ok']:
                        st.error(ocr_out.get('error') or '未能从截图中识别出文字，请换清晰截图或切换为「粘贴单篇笔记 / 评论」。')
                    else:
                        extracted = ocr_out['text'][:6000]
                        st.session_state['note-ocr-text'] = extracted
                        st.session_state['note_ocr_meta'] = {
                            'image_count': ocr_out['image_count'],
                            'engines': ocr_out['engines'],
                            'warnings': ocr_out.get('warnings', []),
                        }
                        if note_mode == 'api' and PUBLIC_DEMO and not api_configured():
                            st.session_state['note_result'] = analyze_note_rules(extracted, user_arrival)
                            st.session_state['note_result']['fallback_reason'] = '公网免费体验版未配置云端付费 API，本次已自动使用本地规则拆解识别出的截图文字。'
                        elif note_mode == 'api' and PUBLIC_DEMO and not consume_public_quota(st.session_state, 1):
                            st.session_state['note_result'] = analyze_note_rules(extracted, user_arrival)
                            st.session_state['note_result']['fallback_reason'] = '本次公开体验 AI 额度已用完，已自动使用本地规则拆解识别出的截图文字。'
                        elif note_mode == 'api':
                            st.session_state['note_result'] = analyze_note_llm(extracted, user_arrival)
                        else:
                            st.session_state['note_result'] = analyze_note_rules(extracted, user_arrival)
                        st.rerun()
            if st.session_state.get('note_ocr_meta'):
                meta = st.session_state['note_ocr_meta']
                eng = ' / '.join(meta.get('engines') or ['ocr'])
                st.caption(f"📷 已从 {meta.get('image_count', 1)} 张截图识别文字（引擎：{eng}，已自动过滤手机顶部状态栏，未保存图片）。")
                for w in meta.get('warnings', []):
                    st.warning(w)
                with st.expander('📝 查看 / 微调识别出的截图文字（如有 OCR 错字可修改后重算）', expanded=False):
                    edited_ocr = st.text_area(
                        '识别出的文字（可编辑）',
                        height=140,
                        key='note-ocr-text',
                    )
                    if st.button('按修改后的文字重新解析', key='note-reanalyze-ocr-btn'):
                        if not (edited_ocr or '').strip():
                            st.error('文字内容不能为空。')
                        elif note_mode == 'api' and PUBLIC_DEMO and not api_configured():
                            st.info('公网免费体验版未配置云端付费 API，已自动使用本地规则重新解析。')
                            st.session_state['note_result'] = analyze_note_rules(edited_ocr, user_arrival)
                            st.rerun()
                        elif note_mode == 'api' and PUBLIC_DEMO and not consume_public_quota(st.session_state, 1):
                            st.warning('本次公开体验 AI 额度已用完，请切换为「本地规则快速拆解（0 API）」。')
                        else:
                            st.session_state['note_result'] = (
                                analyze_note_llm(edited_ocr, user_arrival)
                                if note_mode == 'api'
                                else analyze_note_rules(edited_ocr, user_arrival)
                            )
                            st.rerun()
        if 'note_result' in st.session_state:
            nr = st.session_state['note_result']
            if nr.get('fallback_reason'):
                st.warning(nr['fallback_reason'])
            with st.container(border=True):
                st.markdown('**先看结论**')
                st.write(nr['lead'])
                for adv in nr.get('arrival_advisory', []):
                    st.info('⏰ 到访适配提醒：' + adv)
                mode_tag = '本地规则拆解（0 API）' if nr['execution'] == 'rule_only' else (
                    'AI 深度解析（已通过原文子串与数字白名单校验）' if nr['execution'] == 'real_api' else '已触发安全护栏/异常降级，当前为规则拆解'
                )
                st.caption(f"{mode_tag} · 用时 {nr.get('elapsed_ms', 0)/1000:.2f} 秒 · 不写入知识库")
            c1, c2 = st.columns(2)
            with c1:
                st.markdown('**🕒 到访时段与营业线索**')
                if nr['timing_items']:
                    for item in nr['timing_items']:
                        st.write('• ' + item['label'])
                        if item['quote'] != item['label']:
                            st.caption('原文：' + item['quote'])
                else:
                    st.caption('原文未提取到明确营业或到达时段线索。')
                st.markdown('**⚠️ 隐藏避坑与硬约束**')
                if nr['constraint_items']:
                    for item in nr['constraint_items']:
                        st.write('• ' + item['label'])
                        if item['quote'] != item['label']:
                            st.caption('原文：' + item['quote'])
                else:
                    st.caption('原文未提取到排队、天气、证件或现金类硬约束。')
            with c2:
                st.markdown('**💰 价格与口径提示**')
                for pn in nr.get('price_notes', []):
                    st.info(pn)
                if nr['price_items']:
                    for item in nr['price_items']:
                        st.write('• ' + item['label'])
                        if item['quote'] != item['label']:
                            st.caption('原文：' + item['quote'])
                else:
                    st.caption('原文未提取到明确价格或份量线索。')
                st.markdown('**🔀 备选与 Plan B 线索**')
                if nr['plan_b_items']:
                    for item in nr['plan_b_items']:
                        st.write('• ' + item['label'])
                        if item['quote'] != item['label']:
                            st.caption('原文：' + item['quote'])
                else:
                    st.caption('原文未提到备选方案，建议为高不确定性行程提前准备 Plan B。')
            _render_interactive_checklist(nr.get('checklist', []), scope_key='single-note')
            with st.expander('查看护栏校验记录（供测试）', expanded=False):
                st.write('护栏状态：', nr.get('guardrail_status'))
                st.write('被拦截的非原文引用条数：', len(nr.get('rejected_quotes', [])))
                st.json(nr)
    else:
        # Two-note cross-comparison mode
        pair_names = ['自定义对比'] + list(SAMPLE_COMPARE_PAIRS.keys())
        chosen_pair = st.selectbox('快速加载双篇冲突示例（或选“自定义对比”）', pair_names, key='compare-sample-select')
        prev_pair = st.session_state.get('_loaded_compare_pair', '自定义对比')
        if chosen_pair != prev_pair:
            if chosen_pair == '自定义对比':
                st.session_state['compare-arrival-text'] = ''
                st.session_state['compare-label-a'] = '笔记 A'
                st.session_state['compare-note-a'] = ''
                st.session_state['compare-label-b'] = '笔记 B'
                st.session_state['compare-note-b'] = ''
            else:
                p = SAMPLE_COMPARE_PAIRS[chosen_pair]
                st.session_state['compare-arrival-text'] = p['arrival']
                st.session_state['compare-label-a'] = p['label_a']
                st.session_state['compare-note-a'] = p['note_a']
                st.session_state['compare-label-b'] = p['label_b']
                st.session_state['compare-note-b'] = p['note_b']
            st.session_state.pop('compare_result', None)
            st.session_state['_loaded_compare_pair'] = chosen_pair

        if 'compare-label-a' not in st.session_state:
            st.session_state['compare-label-a'] = '笔记 A'
        if 'compare-label-b' not in st.session_state:
            st.session_state['compare-label-b'] = '笔记 B'

        cmp_arrival = st.text_input(
            '你的计划到达时间 / 出行场景（可选，用于同时校验两篇笔记的适配度）',
            key='compare-arrival-text',
        )
        col_a, col_b = st.columns(2)
        with col_a:
            label_a = st.text_input('左侧来源标签', key='compare-label-a')
            note_a = st.text_area(
                '粘贴第一篇笔记或评论',
                height=160,
                key='compare-note-a',
                placeholder='例如：刷到的种草热帖、某博主探店正文……',
            )
        with col_b:
            label_b = st.text_input('右侧来源标签', key='compare-label-b')
            note_b = st.text_area(
                '粘贴第二篇笔记或评论',
                height=160,
                key='compare-note-b',
                placeholder='例如：评论区避坑反馈、另一季节的实测帖……',
            )
        if st.button('开始两篇笔记交叉对比（0 API）', type='primary', key='compare-analyze-btn'):
            try:
                st.session_state['compare_result'] = compare_two_notes(
                    note_a,
                    note_b,
                    label_a=label_a.strip() or '笔记 A',
                    label_b=label_b.strip() or '笔记 B',
                    user_arrival=cmp_arrival,
                )
            except ValueError as exc:
                st.error(str(exc))
        if 'compare_result' in st.session_state:
            cr = st.session_state['compare_result']
            with st.container(border=True):
                st.markdown('**先看交叉比对结论**')
                st.write(cr['lead'])
                for adv in cr.get('arrival_advisory', []):
                    st.info('⏰ 到访适配提醒：' + adv)
                st.caption(f"双篇保守比对（0 API） · 用时 {cr.get('elapsed_ms', 0)/1000:.2f} 秒 · 不替用户硬判真伪 · 不写入知识库")
            if cr['tensions']:
                st.markdown('**⚖️ 差异与互补线索对照**')
                for t in cr['tensions']:
                    with st.container(border=True):
                        st.markdown(f"**{t['dimension']}**")
                        st.write(t['summary'])
                        lc, rc = st.columns(2)
                        with lc:
                            st.caption(cr['label_a'])
                            if t['left_quotes']:
                                for q in t['left_quotes']:
                                    st.write('• ' + q)
                            else:
                                st.caption('未提及该维度线索')
                        with rc:
                            st.caption(cr['label_b'])
                            if t['right_quotes']:
                                for q in t['right_quotes']:
                                    st.write('• ' + q)
                            else:
                                st.caption('未提及该维度线索')
            _render_interactive_checklist(
                cr.get('checklist', []),
                scope_key='compare-note',
                title=f"LocalTrip AI 交叉比对核实清单（{cr['label_a']} vs {cr['label_b']}）",
            )

if search is not None:
    with search:
        st.caption('基线仅按明确字段精确筛选，不使用模型；与 AI 路径共享已审核语料。')
        city = st.selectbox('城市', ['', '广州', '喀什'])
        entity = st.text_input('店铺或地点名称（精确匹配，留空不限）')
        keyword = st.text_input('结构化关键词（店名、别名或字段值）')
        from decision_support import FIELD_LABELS
        records = structured_search(db, city, keyword)
        if entity:
            records = [r for r in records if r['name'] == entity]
        st.dataframe([
            {
                '城市': r['city'],
                '地点': r['name'],
                '信息类型': FIELD_LABELS.get(r['field'], '补充信息'),
                '历史资料记录': r['value'] or '未提供',
                '资料性质': '事实整理，尚未实时核验',
            }
            for r in records
        ], hide_index=True)
        with st.expander('结构化完整记录（供测试）'):
            st.json(baseline(db, city, entity))
            st.json(knowledge(db, city, entity))

if intake is not None:
    with intake:
        if PUBLIC_DEMO:
            st.info('公开体验模式已关闭共享数据库导入，以防陌生访客写入互相污染。如需解析任意外部旅行笔记，请使用顶部「笔记/截图防白跑解析」功能（仅内存分析，不写入数据库）。')
        else:
            st.write('导入默认隔离，不参与建议；模拟数据也永不作为真实证据。审核入库只能由本地维护者运行 review.py。')
            with st.form('import'):
                city_in = st.selectbox('素材城市', ['广州', '喀什'])
                entity_in = st.text_input('素材地点名称')
                raw = st.text_area('粘贴原始内容，不改写')
                observed = st.text_input('原文对应观察日期（可空；ISO 格式，如 2025-01-01）')
                simulation = st.checkbox('这是模拟测试素材（包括模拟冲突）')
                if st.form_submit_button('放入隔离区'):
                    try:
                        sid = ingest(db, city_in, entity_in, raw, observed or None, 'simulation' if simulation else 'external')
                        st.success('隔离成功，程序分配来源 ID：' + sid)
                    except ValueError as exc:
                        st.error(str(exc))
            st.json([dict(r) for r in db.execute("SELECT * FROM sources WHERE status='quarantine'")])
            st.caption('本地单人原型，无登录权限系统；公开部署时请启用 LOCALTRIP_PUBLIC_DEMO=1。')

if tasks is not None:
    with tasks:
        st.write('先开始任务，再使用对应模式查询，最后提交消费决策。计时覆盖阅读、查询与决策，不等于 API 延迟。')
        task_code = st.selectbox('任务编号', ['T01', 'T02', 'T03'], format_func=lambda x: {
            'T01': 'T01 · 判断到达时是否值得前往',
            'T02': 'T02 · 判断 local 体验证据是否充分',
            'T03': 'T03 · 面对冲突判断是否需要补充信息',
        }[x])
        task_mode = st.selectbox('本次使用模式', ['demo', 'api', 'baseline'])
        st.caption('模式由参与者声明，系统未自动验证其实际操作；测试不是随机分组实验。')
        if st.button('开始新任务'):
            st.session_state['task'] = start_task(task_code, task_mode)
            st.session_state.pop('task_receipt', None)
        if 'task' in st.session_state:
            st.info('任务计时中：' + st.session_state['task']['task_code'] + ' / ' + st.session_state['task']['mode'])
            decision = st.radio('消费决策', ['去', '不去', '需要更多信息'])
            confidence = st.slider('决策信心', 1, 5, 3)
            consent = st.checkbox('同意保存匿名任务记录（编号、模式、耗时、决策和信心，无自由文本或身份）')
            if st.button('提交决策并停止计时'):
                receipt = submit_task(db, st.session_state['task'], decision, confidence, consent)
                st.session_state['task_receipt'] = receipt
                del st.session_state['task']
                st.success('已停止计时；' + ('记录已保存' if consent else '仅本次会话展示，未写入记录'))
        if 'task_receipt' in st.session_state:
            receipt = st.session_state['task_receipt']
            st.json(receipt)
            st.download_button('下载本次任务记录', json.dumps(receipt, ensure_ascii=False, indent=2), 'task-result.json')

if manual is not None:
    with manual:
        st.caption('人工阅读基线A：与B/C相同的资料整理稿，非已取得的视频逐字稿。正式对照请进入左侧工作台，以隔离不同方案。')
        for source in baseline(db):
            with st.expander(source['city'] + ' · ' + source['entity'] + ' · ' + str(source.get('source_type'))):
                st.write(source['raw'])
                st.caption(str(source.get('locator')) + ' · ' + str(source.get('text_nature')) + ' · 未独立核验')
                if source.get('source_url'):
                    st.link_button('可用来源链接', source['source_url'], key='source-' + source['id'])

with favorites:
    from product_features import list_favorites, remove_favorite
    if PUBLIC_DEMO:
        records = st.session_state.get('_public_favorites', [])
        st.caption('公开体验模式下收藏仅保存在当前浏览器会话中，不写入共享数据库。')
    else:
        records = list_favorites(db)
        st.caption('收藏保存在本机，只表示感兴趣，不代表已核验或计划一定前往。')
    if not records:
        st.info('还没有收藏。在咨询结果下点击收藏即可。')
    for item in records:
        st.write('**' + item['name'] + '** · ' + item['city'])
        if st.button('移除收藏', key='remove-favorite-' + item['poi_id']):
            if PUBLIC_DEMO:
                st.session_state['_public_favorites'] = [x for x in records if x['poi_id'] != item['poi_id']]
            else:
                remove_favorite(db, item['poi_id'])
            st.rerun()
    st.download_button('导出收藏', json.dumps(records, ensure_ascii=False, indent=2), 'localtrip-favorites.json')

db.close()
