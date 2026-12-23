# Upload Tugas via Link Sekali Pakai + Google Drive — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Staff submit task results through a one-time upload link on `staff.ryukomik.com`. The upload converts PNG/JPG to WebP and stores the files in the admin's Google Drive. The staff presses "Kirim" to mark the task submitted; the admin reviews in Discord exactly as before.

**Architecture:** The Discord bot generates a DB-backed one-time upload token when a staff member chooses to submit a task, and sends the link to the staff ticket. The link opens a **public** upload page (no dashboard login) that validates the token, accepts PNG/JPG, converts to WebP with the existing converter (`tools._convert_one`), and uploads the files to a per-task folder in the admin's Google Drive (Drive REST API via `aiohttp`, OAuth refresh token). Pressing "Kirim" reuses the existing submission path (`database.submit_assignment` + review card in `#・staff-mod`), with `assignments.gdrive_link` pointing at the Drive folder, so the QC viewer and the approve/revise flow keep working unchanged.

**Tech Stack:** FastAPI, aiohttp (Drive REST), Pillow, cryptography Fernet (token encryption), Authlib (Google OAuth), Vue 3 SPA (upload page), discord.py (bot), SQLite (aiosqlite). **No new Python dependencies** — Authlib and aiohttp are already installed.

**Spec:** Requirements approved in chat on 2026-11-09 (reproduced below). This plan argues from those requirements.

## Requirements (approved in chat 2026-11-09)

1. Staff klik **Submit Hasil** di Discord → mendapat **link upload sekali pakai** (ganti form isi link Drive yang lama).
2. Link membuka halaman di `staff.ryukomik.com` untuk **tugas itu** (terikat assignment, bukan link umum).
3. Staff upload PNG/JPG → sistem **konversi ke WebP** → file masuk ke **Google Drive admin**.
4. Staff pencet **Kirim** → tugas jadi `submitted` → admin cek → acc/revisi seperti biasa.
5. Tugas **tidak** otomatis `submitted` saat upload — baru saat Kirim.

## Global Constraints

- Reuse `dashboard/backend/routers/tools.py::_convert_one(file_data, filename, quality)` for conversion (quality + split >16.000px). Do not reimplement.
- Reuse the existing review flow: `database.submit_assignment`, `views/ticket_views.approve_task`, `send_ticket_review_notice`.
- Reuse `payment_service._cipher()` (Fernet, key `PAYMENT_DATA_ENCRYPTION_KEY`) to encrypt the Google refresh token. Never store it plaintext.
- The upload page is public (no dashboard session). Auth = the unguessable token in the URL.
- `assignments.gdrive_link` = the Drive folder link (QC viewer + review flow read it unchanged).
- The Drive folder must be readable by the QC viewer → set "anyone with the link can view".
- `DASHBOARD_URL` (`config.py`) is the base for the upload link.
- Keep the old Drive-link modal as a fallback until the new flow is verified in production.

## Review Focus

1. **Token dipakai ulang setelah Kirim** → harus ditolak (bukan upload kedua).
2. **Token kedaluwarsa** → ditolak dengan pesan jelas.
3. **Token dipakai untuk assignment/staff lain** → ditolak.
4. **Google belum tersambung / refresh token invalid** → pesan salah, server tidak crash.
5. **File non-gambar / gambar corrupt** → ditolak, tidak crash.
6. **Upload sangat besar** → dibatasi (nginx 200m, endpoint memvalidasi ekstensi/ukuran).
7. **Folder Drive belum publik** → QC viewer tidak bisa membaca (test wajib).
8. **Staff bukan pemilik tugas** → tidak bisa upload ke tugas orang lain.

---

## Setup (one-time, bukan kode — admin)

1. Buat project di [Google Cloud Console](https://console.cloud.google.com/).
2. Enable **Google Drive API**.
3. Buat **OAuth consent screen** (External). Tambahkan akun Google admin sebagai *test user*, ATAU set app ke **"In production"** supaya refresh token tidak kedaluwarsa 7 hari.
4. Buat **OAuth 2.0 Client ID** (tipe Web application). Redirect URI: `https://staff.ryukomik.com/auth/google/callback`.
5. Tambahkan `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_REDIRECT_URI` ke `.env` (repo root, dipakai dashboard).
6. Admin membuka dashboard → **Settings → Hubungkan Google Drive** → login Google sekali.

---

## Task 1: Google Drive client + tabel kredensial

**Files:**
- Create: `dashboard/backend/drive.py`
- Modify: `dashboard/backend/app.py` (`setup_dashboard_tables`)
- Test: `tests/test_drive_client.py`

**Interfaces:**
- Consumes: `payment_service.encrypt_value/decrypt_value`, `dashboard.backend.deps.dashboard_db`, env `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`.
- Produces:
  - `async def drive_access_token() -> str`
  - `async def drive_ensure_folder(name: str, parent_id: str | None = None) -> str`
  - `async def drive_upload_file(folder_id: str, name: str, data: bytes, mime: str) -> str`
  - `async def drive_set_public(folder_id: str) -> None`
  - `def drive_folder_url(folder_id: str) -> str`
  - `async def drive_connected() -> bool`
  - `async def drive_disconnect() -> None`

- [ ] **Step 1: Write the failing test**

```python
# tests/test_drive_client.py
import pytest
from dashboard.backend import drive

def test_folder_url_format():
    assert drive.drive_folder_url("abc123") == "https://drive.google.com/drive/folders/abc123"

@pytest.mark.asyncio
async def test_ensure_folder_calls_drive_api(monkeypatch):
    calls = {}
    class FakeResponse:
        status = 200
        async def json(self): return {"id": "folder-1"}
    class FakeSession:
        async def __aenter__(self): return self
        async def __aexit__(self, *a): return False
        async def post(self, url, **kw):
            calls["url"] = url; calls["payload"] = kw.get("json")
            return FakeResponse()
    monkeypatch.setattr(drive.aiohttp, "ClientSession", lambda *a, **k: FakeSession())
    folder_id = await drive.drive_ensure_folder("Manga Ch.1 (TL)")
    assert folder_id == "folder-1"
    assert calls["url"].startswith("https://www.googleapis.com/drive/v3/files")
```

- [ ] **Step 2: Run test to verify it fails**

Run: `dashboard/.venv/bin/python -m pytest tests/test_drive_client.py -v`
Expected: FAIL (module `dashboard.backend.drive` not found).

- [ ] **Step 3: Implement `dashboard/backend/drive.py`**

- `drive_access_token()`: read the encrypted refresh token from `drive_credentials` (single row id=1); if missing raise `RuntimeError("Google Drive belum terhubung.")`; POST `https://oauth2.googleapis.com/token` with `client_id`, `client_secret`, `refresh_token`, `grant_type=refresh_token`; on non-200 raise `RuntimeError("Izin Google Drive kedaluwarsa. Hubungkan ulang dari dashboard.")`.
- `drive_ensure_folder(name, parent_id)`: POST `/drive/v3/files` with `name`, `mimeType="application/vnd.google-apps.folder"`, `parents=[parent_id]` (if given); return `id`.
- `drive_upload_file(folder_id, name, data, mime)`: multipart POST to `https://www.googleapis.com/upload/drive/v3/files?uploadType=multipart&supportsAllDrives=true` with metadata + media; return file `id`.
- `drive_set_public(folder_id)`: POST `/drive/v3/files/{id}/permissions` with `{"role":"reader","type":"anyone"}`.
- `drive_folder_url(folder_id)`: return `https://drive.google.com/drive/folders/{folder_id}`.
- `drive_connected()`: True if a refresh token row exists.
- `drive_disconnect()`: delete the row.
- Add the table in `setup_dashboard_tables`:

```sql
CREATE TABLE IF NOT EXISTS drive_credentials (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    refresh_token TEXT NOT NULL,
    email TEXT,
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
);
```

- [ ] **Step 4: Run test to verify it passes**

Run: `dashboard/.venv/bin/python -m pytest tests/test_drive_client.py -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add dashboard/backend/drive.py dashboard/backend/app.py tests/test_drive_client.py
git commit -m "feat(drive): add Google Drive client and credentials table"
```

---

## Task 2: Google OAuth connect/disconnect

**Files:**
- Create: `dashboard/backend/routers/google_drive.py`
- Modify: `dashboard/backend/app.py` (register router, register Authlib Google client)
- Modify: `dashboard/backend/deps.py` (env vars)
- Test: `tests/test_google_drive_auth.py`

**Interfaces:**
- Consumes: `drive.py` (Task 1), Authlib `OAuth`.
- Produces:
  - `GET /auth/google/login` (admin session) → redirect Google.
  - `GET /auth/google/callback` → simpan refresh token, redirect `DASHBOARD_ORIGIN`.
  - `GET /api/drive/status` (admin) → `{"connected": bool, "email": str | None}`.
  - `POST /api/drive/disconnect` (admin) → hapus token.

- [ ] **Step 1: Write the failing test**

```python
# tests/test_google_drive_auth.py
import pytest
from fastapi.testclient import TestClient
from dashboard.backend.app import app

def test_drive_status_requires_admin():
    client = TestClient(app)
    response = client.get("/api/drive/status")
    assert response.status_code in (401, 403)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `dashboard/.venv/bin/python -m pytest tests/test_google_drive_auth.py -v`
Expected: FAIL (404, route belum ada).

- [ ] **Step 3: Implement**

- Register a Google OAuth client with Authlib (same pattern as Discord in `app.py`), scope `https://www.googleapis.com/auth/drive.file`, `access_type=offline`, `prompt=consent`.
- `/auth/google/login`: `admin_user` dependency → `oauth.google.authorize_redirect(request, GOOGLE_REDIRECT_URI)`.
- `/auth/google/callback`: `admin_user` → `token = await oauth.google.authorize_access_token(request)`; simpan `token["refresh_token"]` terenkripsi via `payment_service.encrypt_value`; fetch email admin via Discord session (already known) or `token.get("email")`; simpan ke `drive_credentials`.
- `/api/drive/status`: return `connected` + `email`.
- `/api/drive/disconnect`: `drive_disconnect()`.
- Env: `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_REDIRECT_URI` di `deps.py`.

- [ ] **Step 4: Run test to verify it passes**

Run: `dashboard/.venv/bin/python -m pytest tests/test_google_drive_auth.py -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add dashboard/backend/routers/google_drive.py dashboard/backend/app.py dashboard/backend/deps.py tests/test_google_drive_auth.py
git commit -m "feat(drive): add Google OAuth connect and disconnect endpoints"
```

---

## Task 3: Upload token (tabel + fungsi)

**Files:**
- Modify: `database.py` (tabel + fungsi)
- Test: `tests/test_upload_tokens.py`

**Interfaces:**
- Consumes: `database.get_db`, `assignments` table.
- Produces:
  - `async def create_upload_token(assignment_id: int, staff_id: int) -> str`
  - `async def get_upload_token(token: str) -> dict | None` (return None kalau expired/consumed/tidak ada)
  - `async def consume_upload_token(token: str) -> bool`
  - `async def set_upload_token_folder(token: str, folder_id: str, folder_link: str) -> None`

- [ ] **Step 1: Write the failing test**

```python
# tests/test_upload_tokens.py
import pytest
import database as db

@pytest.mark.asyncio
async def test_token_lifecycle():
    token = await db.create_upload_token(999, 123)
    assert isinstance(token, str) and len(token) == 32
    row = await db.get_upload_token(token)
    assert row["assignment_id"] == 999 and row["staff_id"] == 123
    assert await db.consume_upload_token(token) is True
    assert await db.get_upload_token(token) is None  # consumed
    assert await db.create_upload_token(999, 123) != token  # token baru berbeda
```

- [ ] **Step 2: Run test to verify it fails**

Run: `dashboard/.venv/bin/python -m pytest tests/test_upload_tokens.py -v`
Expected: FAIL (functions undefined).

- [ ] **Step 3: Implement**

- Table:

```sql
CREATE TABLE IF NOT EXISTS upload_tokens (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    token TEXT NOT NULL UNIQUE,
    assignment_id INTEGER NOT NULL,
    staff_id INTEGER NOT NULL,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    expires_at DATETIME NOT NULL,
    consumed_at DATETIME,
    drive_folder_id TEXT,
    drive_folder_link TEXT,
    FOREIGN KEY(assignment_id) REFERENCES assignments(id)
);
```

- `create_upload_token`: `secrets.token_hex(16)`; `expires_at = now + 7 hari`; insert; return token.
- `get_upload_token`: select where `token=? AND consumed_at IS NULL AND expires_at > now`; join `assignments` untuk manga/chapter/role/staff_name; return dict atau None.
- `consume_upload_token`: `UPDATE ... SET consumed_at=CURRENT_TIMESTAMP WHERE token=? AND consumed_at IS NULL AND expires_at > now`; return rowcount > 0.
- `set_upload_token_folder`: update `drive_folder_id`/`drive_folder_link`.

- [ ] **Step 4: Run test to verify it passes**

Run: `dashboard/.venv/bin/python -m pytest tests/test_upload_tokens.py -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add database.py tests/test_upload_tokens.py
git commit -m "feat(uploads): add one-time upload token table and helpers"
```

---

## Task 4: Upload API (public, token-bound)

**Files:**
- Create: `dashboard/backend/routers/uploads.py`
- Modify: `dashboard/backend/app.py` (register router)
- Test: `tests/test_upload_flow.py`

**Interfaces:**
- Consumes: `drive.py` (Task 1), `upload_tokens` (Task 3), `tools._convert_one`, `database.submit_assignment`.
- Produces:
  - `GET /api/uploads/{token}` → `{"assignment_id", "manga", "chapter", "role", "staff_name", "status", "folder_link"}` (public).
  - `POST /api/uploads/{token}` (multipart `files[]`, `quality`) → `{"ok", "folder_link", "files": [{"name","bytes"}]}` (public).
  - `POST /api/uploads/{token}/submit` (JSON `{"catatan": str | null}`) → `{"ok", "assignment_id", "notified"}` (public).

- [ ] **Step 1: Write the failing test**

```python
# tests/test_upload_flow.py
import pytest
from fastapi.testclient import TestClient
import database as db

@pytest.mark.asyncio
async def test_public_upload_requires_valid_token():
    client = TestClient(app)
    response = client.get("/api/uploads/deadbeef")
    assert response.status_code == 404

@pytest.mark.asyncio
async def test_submit_without_upload_fails():
    client = TestClient(app)
    token = await db.create_upload_token(999, 123)
    response = client.post(f"/api/uploads/{token}/submit", json={"catatan": None})
    assert response.status_code in (409, 422)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `dashboard/.venv/bin/python -m pytest tests/test_upload_flow.py -v`
Expected: FAIL (route 404).

- [ ] **Step 3: Implement**

- `GET /api/uploads/{token}`: `get_upload_token`; 404 kalau invalid; return info tugas.
- `POST /api/uploads/{token}`:
  - validasi token (404 kalau invalid).
  - validasi assignment masih `claimed`/`revision` (409 kalau tidak).
  - terima `files[]` (PNG/JPG saja, maks 60 file, total ≤100MB); validasi ekstensi + `Image.verify()`.
  - konversi tiap file via `tools._convert_one(file_data, filename, quality)` (quality clamp 1-100).
  - pastikan ada kredensial Drive (`drive_connected()`; 409 kalau belum).
  - buat folder Drive: `drive_ensure_folder(f"{manga} Ch.{chapter} ({role})")`; `drive_set_public(folder_id)`.
  - upload tiap webp via `drive_upload_file(folder_id, name, data, "image/webp")`.
  - simpan `set_upload_token_folder(token, folder_id, drive_folder_url(folder_id))`.
  - return `folder_link` + daftar file.
- `POST /api/uploads/{token}/submit`:
  - validasi token + folder sudah ada (409 kalau belum upload).
  - `db.submit_assignment(assignment_id, folder_link, catatan)` — status jadi `submitted`.
  - kirim kartu review ke `#・staff-mod` via `discord_api` (embed "Hasil Tugas #N Siap Direview" + komponen `task:approve:{id}:v2` / `task:revise:{id}:v2`, sama seperti `TicketSubmitModal`).
  - kirim konfirmasi ke tiket staff (embed "Hasil Berhasil Dikirim").
  - `consume_upload_token(token)`.
  - return `{"ok": True, "assignment_id", "notified"}`.

- [ ] **Step 4: Run test to verify it passes**

Run: `dashboard/.venv/bin/python -m pytest tests/test_upload_flow.py -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add dashboard/backend/routers/uploads.py dashboard/backend/app.py tests/test_upload_flow.py
git commit -m "feat(uploads): add public token-bound upload and submit endpoints"
```

---

## Task 5: Halaman upload (frontend)

**Files:**
- Create: `dashboard/frontend/src/pages/UploadPage.vue`
- Modify: `dashboard/frontend/src/App.vue` (path handling di `onMounted`)
- Modify: `dashboard/frontend/src/api.ts` (fungsi upload)

**Interfaces:**
- Consumes: `GET/POST /api/uploads/{token}`.
- Produces: halaman publik di `/upload/{token}`.

- [ ] **Step 1: Tambah fungsi di `api.ts`**

```ts
export async function uploadTaskInfo(token: string) { /* GET /api/uploads/{token} */ }
export async function uploadTaskFiles(token: string, files: File[], quality: number, onProgress: (pct:number)=>void) { /* POST multipart */ }
export async function submitUpload(token: string, catatan: string) { /* POST /api/uploads/{token}/submit */ }
```

- [ ] **Step 2: Tambah `UploadPage.vue`**

- Layout: judul tugas (manga, chapter, role), dropzone PNG/JPG, slider kualitas (default 95), tombol "Upload & Konversi", progress bar, lalu tombol **Kirim**, lalu layar sukses.
- Endpoint publik — jangan pakai `getCsrfToken()` (tidak ada sesi).
- Kalau token invalid/expired → tampilkan pesan "Link tidak valid atau sudah dipakai."
- Kalau Google belum terhubung → tampilkan pesan jelas (bukan crash).

- [ ] **Step 3: App.vue — handle path `/upload/{token}`**

Di `onMounted`, sebelum `api.me()`:

```ts
const match = location.pathname.match(/^\/upload\/([a-f0-9]{32})\/?$/);
if (match) {
  uploadToken.value = match[1];
  authChecked.value = true;
  return; // render UploadPage, bukan dashboard
}
```

Dan di template: `<UploadPage v-if="uploadToken" :token="uploadToken" />` sebelum `v-else-if="!user"`.

- [ ] **Step 4: Build frontend**

Run: `cd dashboard/frontend && npm run build`
Expected: build sukse, `dist/` diperbarui.

- [ ] **Step 5: Commit**

```bash
git add dashboard/frontend/src/pages/UploadPage.vue dashboard/frontend/src/App.vue dashboard/frontend/src/api.ts
git commit -m "feat(uploads): add public upload page"
```

---

## Task 6: Bot Discord kirim link upload

**Files:**
- Modify: `views/ticket_views.py` (`SubmitDynamicItem`, `SubmitSelectView` callback)
- Modify: `panels/staff_panel.py` (`submit_button`)
- Test: `tests/test_upload_link.py`

**Interfaces:**
- Consumes: `database.create_upload_token`, `config.DASHBOARD_URL`.
- Produces: pesan Discord berisi link `"{DASHBOARD_URL}/upload/{token}"`.

- [ ] **Step 1: Write the failing test**

```python
# tests/test_upload_link.py
import pytest
import database as db

@pytest.mark.asyncio
async def test_submit_returns_link_per_task():
    token = await db.create_upload_token(42, 7)
    assert token and len(token) == 32
```

- [ ] **Step 2: Run test to verify it fails**

Run: `dashboard/.venv/bin/python -m pytest tests/test_upload_link.py -v`
Expected: FAIL (belum ada).

- [ ] **Step 3: Implement**

- `SubmitDynamicItem.callback` dan `SubmitSelect.callback`: hapus `send_modal(TicketSubmitModal)`; ganti dengan `create_upload_token(assignment_id, user.id)` lalu kirim embed berisi link `"{DASHBOARD_URL}/upload/{token}"` + tombol "Buka Upload".
- `StaffPanelView.submit_button`: tetap buka dropdown, tapi callback-nya kirim link (bukan modal).
- Simpan token di DB (Task 3) supaya dashboard bisa validasi.
- Biarkan `TicketSubmitModal` dan `SubmitModal` lama ada (fallback), tapi tidak dipanggil dari alur utama.

- [ ] **Step 4: Run test to verify it passes**

Run: `dashboard/.venv/bin/python -m pytest tests/test_upload_link.py -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add views/ticket_views.py views/select_views.py panels/staff_panel.py tests/test_upload_link.py
git commit -m "feat(uploads): discord submit button now sends one-time upload link"
```

---

## Task 7: Deploy + verifikasi end-to-end

**Files:**
- Modify: `dashboard/deploy/ecosystem.config.cjs` (env Google, opsional)
- Verify: `data/ryukomik.db` (tabel baru)

- [ ] **Step 1: Migrasi DB**

Run: `dashboard/.venv/bin/python -c "import asyncio, database; asyncio.run(database.setup_database())"`
Expected: tabel `upload_tokens` dan `drive_credentials` dibuat.

- [ ] **Step 2: Restart PM2**

Run: `pm2 restart ryukomik-dashboard-api ryukomik-bot`
Expected: online.

- [ ] **Step 3: Deploy frontend**

Run: `sudo cp -r dashboard/frontend/dist/* /var/www/staff.ryukomik.com/`
Expected: halaman `/upload/{token}` termuat.

- [ ] **Step 4: Verifikasi manual**

1. Dashboard → Settings → Hubungkan Google Drive → login Google.
2. Buat tugas uji → klaim → klik Submit Hasil → terima link.
3. Buka link → upload 2 PNG → konversi → cek folder Drive admin berisi webp.
4. Klik Kirim → cek tugas `submitted` + kartu review masuk ke `#・staff-mod`.
5. Klik Setuju → cek laporan masuk ke tiket staff.
6. Buka link lama → harus ditolak (404).

- [ ] **Step 5: Commit + push**

```bash
git add -A
git commit -m "chore(uploads): deploy upload link flow"
git push
```

---

## Rollback

- Matikan tombol submit baru (kembali ke modal lama) dengan revert Task 6.
- Hapus router `uploads` dari `app.py` (revert Task 4).
- Tabel `upload_tokens`/`drive_credentials` bisa dibiarkan (tidak dipakai).
- Frontend: revert `App.vue`/`UploadPage.vue` (revert Task 5).
