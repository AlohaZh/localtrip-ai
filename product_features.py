"""Local favorites and explicit short-lived follow-up context, no model calls."""
import json
import uuid
from core import now

def favorites_schema(db):
    db.execute('''CREATE TABLE IF NOT EXISTS favorites(
        id TEXT PRIMARY KEY,poi_id TEXT UNIQUE NOT NULL REFERENCES poi(id),
        saved_at TEXT NOT NULL,note TEXT NOT NULL DEFAULT '')''')
    db.commit()

def save_favorite(db,poi_id,note=''):
    favorites_schema(db)
    if not db.execute('SELECT id FROM poi WHERE id=?',(poi_id,)).fetchone(): raise ValueError('地点不存在')
    if len(note)>1000: raise ValueError('备注最多1000字')
    with db:
        db.execute('INSERT INTO favorites VALUES(?,?,?,?) ON CONFLICT(poi_id) DO UPDATE SET note=excluded.note',
                   (str(uuid.uuid4()),poi_id,now(),note))

def list_favorites(db):
    favorites_schema(db)
    return [dict(r) for r in db.execute('''SELECT f.*,p.name,p.city,p.external_id FROM favorites f
        JOIN poi p ON p.id=f.poi_id ORDER BY f.saved_at DESC''')]

def remove_favorite(db,poi_id):
    favorites_schema(db)
    with db: db.execute('DELETE FROM favorites WHERE poi_id=?',(poi_id,))

def followup_question(question,previous,explicit=False):
    """Resolve explicit follow-up or anaphora into known single entity; show resolved text to user."""
    import re
    has_anaphora=bool(re.search(r'这家|该店|那家|那里|那儿|它|这儿',question))
    if not previous:
        return (question,'还没有上一条查询结果，请先在问题中写明城市或店名。') if explicit else (question,None)
    if not explicit and not has_anaphora:
        return question,None
    cards=previous.get('cards') or []
    if not cards:
        return (question,'上一条结果没有候选地点，请在问题中写明城市或店名。') if explicit else (question,None)
    if len(cards)!=1:
        return question,'有多个候选，请在问题中写明店名。'
    card=cards[0]
    name=card['name']; city=card['city']
    if name in question:
        return question,None
    mentioned_cities=[c for c in ('广州','喀什','成都','北京','上海','杭州','重庆','西安','三亚','珠海') if c in question]
    if mentioned_cities and city not in mentioned_cities:
        return question,None
    return f'{city} · {name}。追问：{question}',None
