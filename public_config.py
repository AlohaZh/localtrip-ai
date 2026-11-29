"""Public demo deployment safety helpers: secrets bridge, auto-seed, and session API quota."""
import os
from pathlib import Path

SECRET_KEYS = (
    'LLM_API_KEY',
    'LLM_MODEL',
    'LLM_BASE_URL',
    'LLM_SUPPORTS_VISION',
    'VISION_API_KEY',
    'VISION_MODEL',
    'VISION_BASE_URL',
    'LOCALTRIP_MODE',
    'LOCALTRIP_PUBLIC_DEMO',
    'LOCALTRIP_PUBLIC_API_LIMIT',
)


def is_truthy(val) -> bool:
    if isinstance(val, bool):
        return val
    if val is None:
        return False
    return str(val).strip().lower() in ('1', 'true', 'yes', 'on')


def sync_secrets_to_env(secrets=None) -> list:
    """Safely populate missing os.environ keys from Streamlit secrets without logging values."""
    loaded = []
    if secrets is None:
        try:
            import streamlit as st
            secrets = st.secrets
        except Exception:
            return loaded
    for key in SECRET_KEYS:
        if os.getenv(key):
            continue
        try:
            if key in secrets:
                val = secrets[key]
                if val is not None and str(val).strip():
                    os.environ[key] = str(val).strip()
                    loaded.append(key)
        except Exception:
            continue
    return loaded


def is_public_demo() -> bool:
    return is_truthy(os.getenv('LOCALTRIP_PUBLIC_DEMO'))


def api_configured() -> bool:
    return bool((os.getenv('LLM_API_KEY') or '').strip() and (os.getenv('LLM_MODEL') or '').strip())


def public_api_limit() -> int:
    raw = (os.getenv('LOCALTRIP_PUBLIC_API_LIMIT') or '').strip()
    if raw.isdigit() and int(raw) > 0:
        return min(int(raw), 50)
    return 8


def remaining_public_quota(session_state) -> int:
    limit = public_api_limit()
    used = int(session_state.get('_public_api_used', 0))
    return max(0, limit - used)


def consume_public_quota(session_state, cost: int = 1) -> bool:
    if not is_public_demo():
        return True
    if remaining_public_quota(session_state) < cost:
        return False
    session_state['_public_api_used'] = int(session_state.get('_public_api_used', 0)) + cost
    return True


def ensure_seeded(db) -> bool:
    """Seed an empty SQLite database on fresh cloud deploys from 02_Travel_Source_Data.md."""
    try:
        count = db.execute('SELECT COUNT(*) FROM poi').fetchone()[0]
    except Exception:
        return False
    if count > 0:
        return False
    doc = Path(__file__).parent / '02_Travel_Source_Data.md'
    if not doc.exists():
        return False
    from migrate_travel import migrate
    migrate(db)
    return True
