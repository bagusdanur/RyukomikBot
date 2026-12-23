"""Lengkapi baseline thunder_latest_seen: tambah judul halaman berikutnya.

Non-destruktif: hanya INSERT slug yang belum ada, tidak ada yang dihapus.
"""
import asyncio
import os
import sys

BASE = "/home/ryukomik/RyukomikBot"
sys.path.insert(0, BASE)
os.chdir(BASE)

import database  # noqa: E402
import project_scout as scout  # noqa: E402


async def main():
    await scout.setup_scout_tables()
    rows = await scout._thunder_baseline_rows()
    print(f"judul di listing (semua halaman): {len(rows)}")

    db = await database.get_db()
    try:
        known = {
            str(row["slug"])
            for row in await (await db.execute(
                "SELECT slug FROM thunder_latest_seen"
            )).fetchall()
        }
        print(f"sudah di baseline: {len(known)}")

        added = [row for row in rows if row["slug"] not in known]
        if added:
            await db.executemany(
                """INSERT INTO thunder_latest_seen (source, slug, title, published_at, status)
                   VALUES ('thunder', ?, ?, ?, ?)""",
                [(row["slug"], row["title"], row["published_at"], row["status"]) for row in added],
            )
        await db.commit()

        total = await (await db.execute("SELECT COUNT(*) AS n FROM thunder_latest_seen")).fetchone()
        notified = await (await db.execute(
            "SELECT COUNT(*) AS n FROM thunder_latest_seen WHERE notified_at IS NOT NULL"
        )).fetchone()
        print(f"ditambahkan: {len(added)} -> {[r['slug'] for r in added]}")
        print(f"total baseline: {total['n']} | sudah dinotif: {notified['n']} (harus 0)")
    finally:
        await db.close()


asyncio.run(main())
