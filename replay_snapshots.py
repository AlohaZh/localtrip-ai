"""Curated offline replay snapshots from real DeepSeek v4 quick vs deep regression logs.

Zero API calls at runtime; strictly labeled as offline replay of historical real API runs.
"""
import json
from pathlib import Path

SNAPSHOT_PATH = Path(__file__).parent / 'replay_v4_samples.json'

QUICK_PRESETS = [
    {
        'label': '🌙 喀什 22:00 还能吃啥？',
        'query': '我晚上 22:00 到喀什，还能体验部分店家开门的氛围吗？',
    },
    {
        'label': '💰 五十六朵花大小份算价格冲突吗？',
        'query': '喀什五十六朵花羊肉汤餐厅，缸子肉小份30元、大份35元，这算价格冲突吗？',
    },
    {
        'label': '⏱️ 广州同乐居 17:20 到会排队吗？',
        'query': '广州同乐居菜馆我 17:20 到店能直接吃上招牌菜吗？',
    },
]


def load_replay_snapshots(path: Path = SNAPSHOT_PATH) -> dict:
    """Load curated real-API quick vs deep replay records without making network calls."""
    if not path.exists():
        return {'created_at': None, 'model_label': 'deepseek-flash (temperature=0)', 'cases': []}
    return json.loads(path.read_text(encoding='utf-8'))


def get_replay_case(case_id: str, path: Path = SNAPSHOT_PATH) -> dict | None:
    data = load_replay_snapshots(path)
    for case in data.get('cases', []):
        if case.get('id') == case_id:
            return case
    return None
