import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# Pre-import top-level helpers package to prevent shadowing from dashboard.backend.helpers
import helpers
import helpers.utils


def pytest_sessionfinish(session, exitstatus):
    """Tutup koneksi aiosqlite yang masih di pool agar proses pytest tidak menggantung."""
    import asyncio

    from dashboard.backend.deps import close_pool

    try:
        asyncio.run(close_pool())
    except Exception:
        pass
