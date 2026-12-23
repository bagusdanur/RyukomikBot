# Baseline Mutu — RyukomikBot

Dicatat: sesi ini (setelah venv + dependency dev dipin).

## Lingkungan

| Item | Nilai |
|---|---|
| Interpreter | `.venv/bin/python` → CPython 3.11.15 (dibuat dengan `uv 0.11.26`) |
| Runtime deps | `requirements.txt` (discord.py 2.7.1, aiosqlite, aiohttp, boto3, reportlab, Pillow, …) |
| Dev deps | `requirements-dev.txt` (pytest 9.2.0, ruff 0.17.6, pre-commit 4.7.0) |
| Cek terpasang | `uv pip install -r requirements-dev.txt` → `Checked 10 packages` (semua sudah sesuai pin) |

## Perintah gerbang mutu

```bash
make lint    # .venv/bin/ruff check .        (aturan bug-level, lihat ruff.toml)
make test    # .venv/bin/pytest              (testpaths = tests)
make check   # lint + test  ← wajib hijau sebelum deploy
```

Hook git sudah terpasang (`.pre-commit-config.yaml`, hook lokal `language: system`):
- `pre-commit` → `ruff check`
- `pre-push` → `pytest -q`

## Hasil baseline tes

`228 passed` (setelah perbaikan di bawah; ~70 detik termasuk startup).
Ruff: `All checks passed!`

Koleksi tes dibatasi ke `tests/` lewat `pytest.ini`. Tanpa itu, koleksi gagal total
karena:
- `backups/memory-fix-20260828/tests/*` punya nama basis sama → `import file mismatch`;
- skrip manual di root (`test_translation_memory.py`, `translate_text_test.py`,
  `test_staff*.py`, `test_pydantic.py`, `test_review_render.py`, `typeset_test.py`)
  adalah sisa proyek lain, bukan tes pytest → di-ignore di `.gitignore`.

`conftest.py` menutup pool koneksi aiosqlite dashboard pada `pytest_sessionfinish`,
sehingga proses pytest tidak lagi menggantung setelah semua tes selesai.

## 8 kegagalan yang sudah diperbaiki

| Tes | Gejala | Perbaikan |
|---|---|---|
| `test_dashboard_api.py` (3 tes) | 422 "Deadline tidak boleh tanggal yang sudah lewat" | tanggal deadline fixture dimajukan ke 2027 |
| `test_omega_raw.py::test_equal_coverage_uses_business_priority` | urutan sumber beda (`mist` hilang) | ekspektasi memakai `SOURCE_ORDER` lengkap |
| `test_raw_retry.py` (2 tes) | `FakeResponse has no attribute 'read'` | stub `FakeResponse.read()` mengikuti unduhan streaming |
| `test_server_management.py::test_helper_private_category_detects_tickets_and_staff_areas` | `Staff Internal` tidak lagi dianggap kategori privat | tes sesuai kontrak: kategori privat = tiket/rekrutmen + channel operasional (`_helper_private_channel`) |
| `test_tools_raw_import.py` | target tes `_prepare_raw_archive` sudah tidak ada | tes diarahkan ke `_raw_zip` di `routers/tools.py` |

## Bug nyata yang ditemukan & diperbaiki

- `dashboard/backend/app.py` — salinan `send_paid_invoice_pdf()` tidak terpakai (router
  memakai `helpers.send_paid_invoice_pdf`) dan sempat `NameError` tanpa import
  `render_paid_invoice`. Salinan mati dihapus; satu implementasi di `helpers.py`.
- Proses pytest menggantung setelah semua tes selesai karena koneksi aiosqlite di pool
  dashboard tidak ditutup (thread non-daemon). Ditutup lewat hook
  `pytest_sessionfinish` di `conftest.py`.

## Line-ending & `.gitattributes`

Aturan repo: teks LF (`* text=auto eol=lf`), biner tidak dikonversi (`*.png`, `*.db`, …).
Commit `chore: normalisasi line-ending CRLF->LF` hanya menghapus `\r` (cek dengan
`git diff --ignore-cr-at-eol` → kosong) supaya diff berikutnya jujur dan tidak lagi
ribuan baris palsu.

## Lokasi skrip

- Skrip operasional yang masih dipakai → `tools/` (`check_staff.py`, `clean_invoices.py`,
  `fix_db.py`; path DB dihitung dari `__file__` → `../../data/...`).
- Sisa pipeline proyek lain (`review_render.py`, `ocr_prototype*.py`, `typeset_test.py`,
  `translate_text_test.py`, …) → `tools/manual/`, di-ignore `.gitignore`, tidak di-commit.

## SQLite vs PostgreSQL (jangan tertukar)

| Data | Tempat | Catatan |
|---|---|---|
| Bot (assignment, staff, backup) | SQLite `data/ryukomik.db`, mode **WAL** | Satu file; `_backup_sync` di `operations.py` kini menjalankan `PRAGMA wal_checkpoint(TRUNCATE)` sebelum `backup()` agar file utama utuh dan `-wal` tidak membengkak |
| Dashboard API | Postgres `ryukomik_project` | Dipakai juga antrean `project_discord_events` (lihat `project_event_sync_loop`) |

`data/staff_pay.db` dan `data/dashboard.db` = 0 byte, bukan DB produksi.

## Utang teknis yang sengaja dibiarkan

- `ruff.toml` masih konservatif (baru aturan bug-level). Dengan ruleset luas masih ada
  ~750 temuan (F401 123, I001 118, UP006 117, B008 94, BLE001 77, …) → aktifkan bertahap.
- `dashboard/backend/app.py` mendefinisikan ulang `PayrateUpdate`,
  `RecruitmentSettingsUpdate`, `create_pair_workspace` yang menimpa versi import dari
  `routers/` (F811 di-ignore khusus file ini karena perilaku sekarang bergantung ke
  definisi lokal). Perlu refactor sadar, bukan hapus asal.
