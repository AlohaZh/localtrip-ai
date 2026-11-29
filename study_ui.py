import json
import time
import uuid
import streamlit as st
from core import baseline, run
from phase2_logic import structured_search
from public_config import is_public_demo, consume_public_quota
from research import TASKS,schedule,begin_study,note_view,finish_study,export_study
from ui_components import show_result

def render(db):
    st.title('LocalTrip · 对照实验工作台')
    st.warning('资料为历史事实整理，原视频/评论原文未取得。此轮只能比较对同一整理稿的操作成本；不能称为完整原始视频人工检索实验。规则演示不作为真实AI效果。')
    if 'participant_id' not in st.session_state:
        st.session_state['participant_id']=str(uuid.uuid4())
    st.caption('匿名参与者编号：'+st.session_state['participant_id'])
    phase=st.selectbox('测试阶段',['self_pilot','usability_pilot','formal_exploratory'],
                       format_func=lambda x:{'self_pilot':'自己先试用（不算正式实验）','usability_pilot':'其他用户可用性试用','formal_exploratory':'正式探索性对照'}[x])
    group=st.selectbox('交叉平衡顺序组',[0,1],format_func=lambda x:'A→C' if x==0 else 'C→A')
    order=st.selectbox('本次轮次',[0,1,2],format_func=lambda x:'第'+str(x+1)+'轮' if x<2 else 'B结构化基线（固定任务准备）')
    model_mode=st.selectbox('C方案运行模式',['demo','api'],format_func=lambda x:'规则演示（不计入AI效果）' if x=='demo' else '真实LLM API')
    planned=schedule(group)[order] if order<2 else {'condition':'B','task_id':'T03'}
    st.write('计划：'+planned['condition']+' / '+TASKS[planned['task_id']]['title'])
    if st.button('开始实验任务',disabled='study' in st.session_state):
        st.session_state['study']=begin_study(db,st.session_state['participant_id'],planned['task_id'],planned['condition'],order+1,model_mode,phase)
        st.session_state.pop('study_result',None)
        st.session_state.pop('study_receipt',None)
    if 'study' in st.session_state:
        task=st.session_state['study']
        st.subheader('当前锁定方案 '+task['condition']+' · '+TASKS[task['task_id']]['title'])
        st.write(TASKS[task['task_id']]['prompt'])
        elapsed=time.perf_counter()-task['clock']
        st.caption(f'上限15分钟；本次刷新时已用{elapsed:.1f}秒。提交时重新计算并标记超时，不自动丢弃超时记录。')
        view=st.radio('任务页面',['资料检索','提交决策'])
        note_view(task,view)
        if view=='资料检索':
            if task['condition']=='A':
                st.caption('人工阅读：同一资料范围，不提供生成建议或预整理字段。')
                for row in baseline(db):
                    with st.expander(row['city']+' · '+row['entity']+' · '+str(row.get('source_type'))):
                        st.write(row['raw'])
                        st.caption(str(row.get('locator'))+' · '+str(row.get('text_nature'))+' · 未独立核验')
                        if row.get('source_url'): st.link_button('来源记录链接',row['source_url'],key='manual-'+row['id'])
            elif task['condition']=='B':
                from decision_support import FIELD_LABELS
                city=st.selectbox('城市筛选',['','广州','喀什'],key='study-city')
                keyword=st.text_input('关键词',key='study-keyword')
                records=structured_search(db,city,keyword)
                st.dataframe([{'城市':r['city'],'地点':r['name'],'信息类型':FIELD_LABELS.get(r['field'],'补充信息'),
                               '历史资料记录':r['value'] or '未提供','出处':r.get('locator') or '位置未知',
                               '资料性质':'事实整理，尚未实时核验'} for r in records],hide_index=True)
                with st.expander('同范围资料整理稿（无模型建议）'):
                    for source in baseline(db):
                        st.write(source['entity']+' · '+source['raw'])
                        st.caption(str(source.get('locator'))+' · reconstructed_summary / 未独立核验')
            else:
                q=st.text_area('咨询问题',TASKS[task['task_id']]['prompt'],key='study-question')
                depth='deep'
                if task['model_mode']=='api':
                    depth=st.selectbox('回答方式',['deep','quick'],key='study-depth',
                        format_func=lambda x:'深度复核（最多4次模型请求）' if x=='deep' else '快速建议（1次模型请求，未做深度复核）')
                if st.button('执行本次方案查询'):
                    if task['model_mode']=='api' and is_public_demo() and not consume_public_quota(st.session_state, 1):
                        st.warning('本次公开体验 AI 额度已用完，请刷新页面或联系研究者协助。')
                    else:
                        st.session_state['study_result']=run(db,q,task['model_mode'],semantic=depth=='deep')
                        r=st.session_state['study_result']
                        if r['execution']=='real_api' and not r['error']:
                            task['api_observed']=True
                if 'study_result' in st.session_state: show_result(st.session_state['study_result'],key_prefix='study-')
        else:
            source_rows=baseline(db)
            choices={r['id']:r['entity']+' / '+str(r.get('source_type'))+' / '+str(r.get('locator')) for r in source_rows}
            selected=st.multiselect('选择支持你决策的来源ID',list(choices),format_func=lambda k:choices[k])
            decision=st.radio('决策',['去','不去','需要更多信息'],key='study-decision')
            confidence=st.slider('信心',1,5,3,key='study-confidence')
            information=st.text_area('你得到的关键信息（用于独立评分，请勿填写身份信息）',max_chars=4000)
            feedback=st.text_area('匿名反馈（可选，请勿填姓名或联系方式）',max_chars=2000)
            consent=st.checkbox('自愿保存匿名实验记录与反馈',key='study-consent')
            col1,col2=st.columns(2)
            done=col1.button('提交实验决策')
            quit_task=col2.button('退出并记录未完成')
            if done or quit_task:
                receipt=finish_study(db,task,decision,confidence,selected,feedback,consent,'quit' if quit_task else 'submitted',information)
                st.session_state['study_receipt']=receipt
                del st.session_state['study']
                st.success('已停止计时。'+('已保存匿名记录。' if consent else '未写入数据库。'))
    if 'study_receipt' in st.session_state:
        receipt=st.session_state['study_receipt']
        st.json(receipt)
        st.download_button('下载本轮任务记录（含未入库的会话记录）',json.dumps(receipt,ensure_ascii=False,indent=2),'self-pilot-task.json','application/json')
        if 'study_result' in st.session_state:
            saved=st.session_state['study_result']
            with st.expander('查看本轮AI结果与链路状态',expanded=False):
                stages=saved.get('semantic_pipeline',{})
                status=stages.get('status','not_recorded')
                st.write('链路状态：'+status)
                st.write('阶段：'+' → '.join(s.get('stage','未知') for s in stages.get('stages',[])))
                st.caption('complete只代表流程及程序校验完成，不等于答案已经独立评分。fallback或not_run不能算完整新链路成功。')
                st.caption('此处复用会话中已有结果，不会再次请求模型。下载可能包含问题和引用资料；未同意入库的记录仍不写入数据库。')
                st.download_button('下载本轮AI结果（用于链路验证）',json.dumps(saved,ensure_ascii=False,indent=2),'self-pilot-ai-result.json','application/json')
    if not is_public_demo():
        with st.expander('研究者导出（仅本地单人环境）'):
            st.download_button('导出匿名实验CSV',export_study(db),'study-records.csv','text/csv')
            st.download_button('导出匿名实验JSON',export_study(db,'json'),'study-records.json','application/json')
            st.caption('评分字段默认null，需盲评后填写；不可把未评分任务当成功。页面切换仅统计工作台内资料/提交面板，不统计外部浏览器。')
