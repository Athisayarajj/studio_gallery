# Studio Event Gallery

Guests scan a QR code and see the event's photos. The studio uploads photos and manages events from an admin dashboard.

```
studio-gallery/
├── backend/                 Flask API (Supabase for data + storage)
│   ├── app.py
│   ├── requirements.txt
│   ├── .env.example
│   └── supabase_schema.sql
└── frontend/                Static pages (deploy anywhere, e.g. Netlify)
    ├── admin-dashboard.html
    └── event-gallery.html
```

## 1. Set up Supabase

1. Create a free project at supabase.com.
2. Open **SQL Editor** and run everything in `backend/supabase_schema.sql`.
3. Open **Storage** → create a bucket named `event-photos` → set it to **Public**.
4. Open **Project Settings → API** and copy:
   - `Project URL` → `SUPABASE_URL`
   - `service_role` key (not the anon key) → `SUPABASE_SERVICE_KEY`

## 2. Run the backend locally

```bash
cd backend
python -m venv venv && source venv/bin/activate   # optional but recommended
pip install -r requirements.txt
cp .env.example .env
# edit .env with your Supabase values, admin email/password, and a long random JWT_SECRET
python app.py
```

The API runs at `http://localhost:5000`. Check `http://localhost:5000/` — it should return `{"status": "ok"}`.

## 3. Run the frontend locally

Open `frontend/event-gallery.html` and `frontend/admin-dashboard.html` directly, or serve the folder with any static server (e.g. VS Code's Live Server). At the top of each file's `<script>` block, confirm:

- `admin-dashboard.html`: `API_BASE` points to your backend, `GUEST_BASE_URL` points to where `event-gallery.html` will live.
- `event-gallery.html`: `API_BASE` points to your backend.

Sign in to the admin dashboard with the `ADMIN_EMAIL` / `ADMIN_PASSWORD` you set in `.env`, create an event, upload a few photos, then click "Download QR" or "Copy guest link" to test the guest page.

## 4. Deploy

**Backend** — Render (free tier) or Oracle Cloud Always Free:
- Push `backend/` to a repo, create a Web Service, set the start command to `gunicorn app:app`, and add the same environment variables from `.env` in the host's dashboard.
- Set `FRONTEND_ORIGIN` to your deployed frontend's exact URL once you know it (tighter CORS than `*`).

**Frontend** — Netlify or any static host:
- Deploy the `frontend/` folder.
- Update `API_BASE` in both HTML files to your deployed backend URL, and `GUEST_BASE_URL` in `admin-dashboard.html` to your deployed `event-gallery.html` URL.
- Re-deploy after changing these constants (they're plain JS variables, not env vars, since this is static hosting).

## How a QR code maps to a gallery

Each event gets a `slug` (auto-generated from its name, e.g. `aparna-vishal-wedding`). The admin dashboard's QR code encodes:

```
<GUEST_BASE_URL>?event=<slug>
```

`event-gallery.html` reads the `event` query parameter and calls `GET /api/gallery/<slug>` to fetch that event's photos — no login required, since guests should never need an account.

## Notes

- Admin auth is a simple JWT issued against a single hardcoded admin account (from `.env`). Good enough for one studio; if you ever need multiple staff logins, add a `users` table and hash passwords with `bcrypt` instead of comparing plaintext.
- Photo uploads go straight to Supabase Storage from the Flask backend using the service-role key, so the storage bucket itself doesn't need public write access — only public *read* (for guests to view images).
- The admin token is kept in memory in the browser tab (not `localStorage`), so refreshing the admin page requires signing in again. If you want the session to survive a refresh, store the token in `localStorage` once this is deployed outside of any sandboxed preview.
