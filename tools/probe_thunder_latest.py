"""Backup DB produksi, lalu jalankan poll_thunder_latest SUNGGUHAN (baseline)."""
import asyncio
import os
import sqlite3
import sys

BASE = "/home/ryukomik/RyukomikBot"
SRC = os.path.join(BASE, "data", "ryukomik.db")

ts = sys.argv[1] if len(sys.argv) > 1 else "manual"
dst = os.path.join(BASE, "backups", f"ryukomik-db-pre-thunder-latest-{ts}.db")
os.makedirs(os.path.dirname(dst), exist_ok=True)

src = sqlite3.connect(SRC)
target = sqlite3.connect(dst)
with target:
    src.backup(target)
target.close()
src.close()
print(f"backup OK: {dst} ({os.path.getsize(dst)} byte)")

sys.path.insert(0, BASE)
os.chdir(BASE)

import database  # noqa: E402
import project_scout as scout  # noqa: E402


async def main():
    await scout.setup_scout_tables()
    print("setup_scout_tables OK")
    before = database.DB_PATH
    events = await scout.poll_thunder_latest()
    print(f"DB_PATH: {before}")
    print(f"events (harus [] karena baseline): {events!r}")

    db = await database.get_db()
    try:
        rows = await (await db.execute(
            "SELECT COUNT(*) AS n FROM thunder_latest_seen"
        )).fetchone()
        notified = await (await db.execute(
            "SELECT COUNT(*) AS n FROM thunder_latest_seen WHERE notified_at IS NOT NULL"
        )).fetchone()
        sample = await (await db.execute(
            "SELECT slug, title, published_at, notified_at FROM thunder_latest_seen "
            "ORDER BY first_seen_at LIMIT 5"
        )).fetchall()
    finally:
        await db.close()
    print(f"baris baseline: {rows['n']} (harus 30)")
    print(f"sudah dinotif: {notified['n']} (harus 0)")
    for row in sample:
        print(f"  {row['slug'][:44]:44} | {row['title'][:32]:32} | pub={row['published_at'] or '-'}")


asyncio.run(main())
