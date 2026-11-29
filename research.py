"""Exploratory study support. No fabricated participant observations or scores."""
import csv
import hashlib
import io
import json
import time
import uuid
from core import now

APP_VERSION='semantic-v4-20261126'
TASKS={
    'T01':{'title':'找到盗月社烤包子候选及到访时段',
           'prompt':'我想在喀什吃盗月社视频里的刚出炉烤包子，请找出候选店、两期视频及评论地址线索，说明到访时段和未知信息。',
           'required_items':['候选店','两期视频来源','历史地址','个人到访时段','当前营业未知']},
    'T02':{'title':'判断亚瓦格市场上午是否符合预期',
           'prompt':'喀什亚瓦格市场明天10点能体验纪录片里的市集氛围吗？请列证据、推断和待核实事项。',
           'required_items':['纪录片夜景','个人白天观察','时段推断','当前状态未知']},
    'T03':{'title':'提取缸子肉历史价格与限制',
           'prompt':'找到五十六朵花缸子肉不同份量价格、配料及证据，判断是否足以直接消费。',
           'required_items':['小份价格','大份价格','配料','历史标记','当前价格未知']},
}

def study_schema(db):
    db.execute('''CREATE TABLE IF NOT EXISTS study_records(
      id TEXT PRIMARY KEY, participant_id TEXT, task_id TEXT, condition TEXT,
      order_index INTEGER, start_at TEXT, end_at TEXT, duration_seconds REAL,
      timeout INTEGER, outcome TEXT, decision TEXT, submitted_evidence TEXT,
      required_items TEXT, correct_items INTEGER, verifiable_items INTEGER,
      success INTEGER, confidence INTEGER, switch_count INTEGER, feedback TEXT,
      consent INTEGER, app_version TEXT, model_mode TEXT, corpus_version TEXT)''')
    if 'submitted_information' not in {r['name'] for r in db.execute('PRAGMA table_info(study_records)')}:
        db.execute('ALTER TABLE study_records ADD COLUMN submitted_information TEXT')
    if 'study_phase' not in {r['name'] for r in db.execute('PRAGMA table_info(study_records)')}:
        db.execute('ALTER TABLE study_records ADD COLUMN study_phase TEXT')
    db.commit()

def corpus_version(db):
    rows=[tuple(r) for r in db.execute("SELECT id,raw,status FROM sources WHERE status='trusted' ORDER BY id")]
    return hashlib.sha256(json.dumps(rows,ensure_ascii=False).encode()).hexdigest()[:16]

def schedule(group):
    # Proposed order balancing; task difficulty matching remains a pilot task.
    if group not in (0,1): raise ValueError('分组须为0或1')
    return [{'condition':'A','task_id':'T01'},{'condition':'C','task_id':'T02'}] if group==0 else [
        {'condition':'C','task_id':'T01'},{'condition':'A','task_id':'T02'}]

def begin_study(db,participant_id,task_id,condition,order_index,model_mode,study_phase='usability_pilot'):
    if task_id not in TASKS or condition not in ('A','B','C') or model_mode not in ('demo','api'):
        raise ValueError('实验设置无效')
    if study_phase not in ('self_pilot','usability_pilot','formal_exploratory'): raise ValueError('测试阶段无效')
    uuid.UUID(participant_id)
    return {'id':str(uuid.uuid4()),'participant_id':participant_id,'task_id':task_id,
            'condition':condition,'order_index':order_index,'start_at':now(),
            'clock':time.perf_counter(),'switch_count':0,'last_tab':None,
            'model_mode':model_mode if condition=='C' else 'not_applicable',
            'corpus_version':corpus_version(db),'api_observed':False,'study_phase':study_phase}

def note_view(task,view):
    if task.get('last_tab')!=view:
        if task.get('last_tab') is not None: task['switch_count']+=1
        task['last_tab']=view

def finish_study(db,task,decision,confidence,source_ids,feedback,consent,outcome='submitted',information=''):
    if outcome not in ('submitted','quit') or decision not in ('去','不去','需要更多信息') or not 1<=confidence<=5:
        raise ValueError('提交内容无效')
    if len(feedback)>2000 or len(information)>4000: raise ValueError('反馈最多2000字，信息最多4000字')
    valid={r['id'] for r in db.execute("SELECT id FROM sources WHERE status='trusted' AND kind!='simulation'")}
    if any(s not in valid for s in source_ids): raise ValueError('选择的证据来源无效')
    duration=round(time.perf_counter()-task['clock'],3)
    result={'id':task['id'],'participant_id':task['participant_id'],'task_id':task['task_id'],
            'condition':task['condition'],'order_index':task['order_index'],'start_at':task['start_at'],
            'end_at':now(),'duration_seconds':duration,'timeout':int(duration>=900),'outcome':outcome,
            'decision':decision,'submitted_evidence':json.dumps(source_ids),
            'required_items':json.dumps(TASKS[task['task_id']]['required_items'],ensure_ascii=False),
            'correct_items':None,'verifiable_items':None,'success':None,'confidence':confidence,
            'switch_count':task['switch_count'],'feedback':feedback if consent else '',
            'consent':int(consent),'app_version':APP_VERSION,'model_mode':task['model_mode'],
            'corpus_version':task['corpus_version'],'submitted_information':information if consent else '',
            'study_phase':task.get('study_phase','usability_pilot')}
    # Do not label a declared C/API condition as a completed model trial if no successful call occurred.
    if result['model_mode']=='api' and not task['api_observed']:
        result['model_mode']='api_not_observed'
    if consent:
        study_schema(db)
        with db:
            db.execute('INSERT INTO study_records VALUES('+','.join('?' for _ in result)+')',tuple(result.values()))
    return result

def export_study(db,format='csv'):
    study_schema(db)
    rows=[dict(r) for r in db.execute('SELECT * FROM study_records WHERE consent=1 ORDER BY start_at')]
    if format=='json': return json.dumps(rows,ensure_ascii=False,indent=2)
    columns=[r['name'] for r in db.execute('PRAGMA table_info(study_records)')]
    output=io.StringIO(newline='')
    writer=csv.DictWriter(output,fieldnames=columns)
    writer.writeheader()
    for row in rows:
        # Neutralize spreadsheet formula interpretation of user feedback/decision cells.
        writer.writerow({k:("'"+v if isinstance(v,str) and v.startswith(('=','+','-','@','\t','\r')) else v)
                         for k,v in row.items()})
    return '\ufeff'+output.getvalue()
