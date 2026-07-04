"""
Studio Event Gallery — Backend API
Flask + Supabase (Postgres + Storage)

Endpoints
---------
Public:
  GET  /api/gallery/<slug>          -> event info + photo list for the guest gallery page

Admin (require: Authorization: Bearer <token>):
  POST   /api/auth/login            -> {email, password} -> {token}
  GET    /api/events                -> list all events (with nested photos)
  POST   /api/events                -> create event {name, date, venue}
  DELETE /api/events/<event_id>     -> delete event + its photos
  POST   /api/events/<event_id>/photos  -> multipart upload, field name "photos" (multiple allowed)
  PATCH  /api/photos/<photo_id>     -> update {category}
  DELETE /api/photos/<photo_id>     -> delete a single photo

Run locally:
  pip install -r requirements.txt
  cp .env.example .env   # then fill in your values
  python app.py
"""

import os
import re
import uuid
import jwt
import datetime
from functools import wraps

from flask import Flask, request, jsonify
from flask_cors import CORS
from dotenv import load_dotenv
from supabase import create_client, Client

load_dotenv()

SUPABASE_URL = os.environ["SUPABASE_URL"]
SUPABASE_SERVICE_KEY = os.environ["SUPABASE_SERVICE_KEY"]
JWT_SECRET = os.environ.get("JWT_SECRET", "change-this-secret")
ADMIN_EMAIL = os.environ.get("ADMIN_EMAIL", "admin@studio.com")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "changeme")
FRONTEND_ORIGIN = os.environ.get("FRONTEND_ORIGIN", "*")
STORAGE_BUCKET = os.environ.get("STORAGE_BUCKET", "event-photos")

supabase: Client = create_client(SUPABASE_URL, SUPABASE_SERVICE_KEY)

app = Flask(__name__)
CORS(app, origins=[FRONTEND_ORIGIN] if FRONTEND_ORIGIN != "*" else "*")

CATEGORY_DEFAULT = "Candid"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def slugify(text: str) -> str:
    text = text.lower().strip()
    text = re.sub(r"[^a-z0-9]+", "-", text)
    return text.strip("-") or "event"


def make_token(email: str) -> str:
    payload = {
        "email": email,
        "exp": datetime.datetime.utcnow() + datetime.timedelta(hours=24),
    }
    return jwt.encode(payload, JWT_SECRET, algorithm="HS256")


def require_admin(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        auth = request.headers.get("Authorization", "")
        if not auth.startswith("Bearer "):
            return jsonify({"error": "Missing or invalid Authorization header"}), 401
        token = auth.split(" ", 1)[1]
        try:
            jwt.decode(token, JWT_SECRET, algorithms=["HS256"])
        except jwt.ExpiredSignatureError:
            return jsonify({"error": "Session expired, please sign in again"}), 401
        except jwt.InvalidTokenError:
            return jsonify({"error": "Invalid token"}), 401
        return fn(*args, **kwargs)
    return wrapper


def photo_row_to_json(row):
    return {
        "id": row["id"],
        "url": row["url"],
        "category": row.get("category") or CATEGORY_DEFAULT,
    }


def event_row_to_json(row, photos=None):
    return {
        "id": row["id"],
        "slug": row["slug"],
        "name": row["name"],
        "date": row.get("event_date"),
        "venue": row.get("venue"),
        "photos": [photo_row_to_json(p) for p in (photos or [])],
    }


# ---------------------------------------------------------------------------
# Health check (useful for Render/Oracle uptime checks)
# ---------------------------------------------------------------------------
@app.route("/")
def health():
    return jsonify({"status": "ok", "service": "studio-gallery-api"})


# ---------------------------------------------------------------------------
# Auth
# ---------------------------------------------------------------------------
@app.route("/api/auth/login", methods=["POST"])
def login():
    data = request.get_json(silent=True) or {}
    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""

    if email != ADMIN_EMAIL.lower() or password != ADMIN_PASSWORD:
        return jsonify({"error": "Invalid email or password"}), 401

    return jsonify({"token": make_token(email), "email": email})


# ---------------------------------------------------------------------------
# Events (admin)
# ---------------------------------------------------------------------------
@app.route("/api/events", methods=["GET"])
@require_admin
def list_events():
    events = supabase.table("events").select("*").order("created_at", desc=True).execute().data
    result = []
    for evt in events:
        photos = (
            supabase.table("photos")
            .select("*")
            .eq("event_id", evt["id"])
            .order("created_at", desc=True)
            .execute()
            .data
        )
        result.append(event_row_to_json(evt, photos))
    return jsonify(result)


@app.route("/api/events", methods=["POST"])
@require_admin
def create_event():
    data = request.get_json(silent=True) or {}
    name = (data.get("name") or "").strip()
    if not name:
        return jsonify({"error": "Event name is required"}), 400

    base_slug = slugify(name)
    slug = base_slug
    suffix = 1
    while supabase.table("events").select("id").eq("slug", slug).execute().data:
        suffix += 1
        slug = f"{base_slug}-{suffix}"

    row = {
        "id": str(uuid.uuid4()),
        "slug": slug,
        "name": name,
        "event_date": data.get("date") or None,
        "venue": (data.get("venue") or "").strip(),
    }
    supabase.table("events").insert(row).execute()
    return jsonify(event_row_to_json(row, [])), 201


@app.route("/api/events/<event_id>", methods=["DELETE"])
@require_admin
def delete_event(event_id):
    photos = supabase.table("photos").select("*").eq("event_id", event_id).execute().data
    for p in photos:
        if p.get("storage_path"):
            try:
                supabase.storage.from_(STORAGE_BUCKET).remove([p["storage_path"]])
            except Exception:
                pass
    supabase.table("photos").delete().eq("event_id", event_id).execute()
    supabase.table("events").delete().eq("id", event_id).execute()
    return jsonify({"deleted": True})


# ---------------------------------------------------------------------------
# Photos (admin)
# ---------------------------------------------------------------------------
@app.route("/api/events/<event_id>/photos", methods=["POST"])
@require_admin
def upload_photos(event_id):
    event = supabase.table("events").select("*").eq("id", event_id).execute().data
    if not event:
        return jsonify({"error": "Event not found"}), 404

    files = request.files.getlist("photos")
    if not files:
        return jsonify({"error": "No files received (use field name 'photos')"}), 400

    category = request.form.get("category", CATEGORY_DEFAULT)
    created = []

    for file in files:
        ext = os.path.splitext(file.filename)[1] or ".jpg"
        storage_path = f"{event_id}/{uuid.uuid4().hex}{ext}"
        file_bytes = file.read()

        supabase.storage.from_(STORAGE_BUCKET).upload(
            storage_path,
            file_bytes,
            {"content-type": file.mimetype or "image/jpeg"},
        )
        public_url = supabase.storage.from_(STORAGE_BUCKET).get_public_url(storage_path)

        row = {
            "id": str(uuid.uuid4()),
            "event_id": event_id,
            "url": public_url,
            "storage_path": storage_path,
            "category": category,
        }
        supabase.table("photos").insert(row).execute()
        created.append(photo_row_to_json(row))

    return jsonify({"uploaded": created}), 201


@app.route("/api/photos/<photo_id>", methods=["PATCH"])
@require_admin
def update_photo(photo_id):
    data = request.get_json(silent=True) or {}
    category = data.get("category")
    if not category:
        return jsonify({"error": "category is required"}), 400
    supabase.table("photos").update({"category": category}).eq("id", photo_id).execute()
    return jsonify({"updated": True})


@app.route("/api/photos/<photo_id>", methods=["DELETE"])
@require_admin
def delete_photo(photo_id):
    row = supabase.table("photos").select("*").eq("id", photo_id).execute().data
    if row and row[0].get("storage_path"):
        try:
            supabase.storage.from_(STORAGE_BUCKET).remove([row[0]["storage_path"]])
        except Exception:
            pass
    supabase.table("photos").delete().eq("id", photo_id).execute()
    return jsonify({"deleted": True})


# ---------------------------------------------------------------------------
# Public gallery (used by the guest-facing page after QR scan)
# ---------------------------------------------------------------------------
@app.route("/api/gallery/<slug>", methods=["GET"])
def public_gallery(slug):
    events = supabase.table("events").select("*").eq("slug", slug).execute().data
    if not events:
        return jsonify({"error": "Gallery not found"}), 404
    evt = events[0]
    photos = (
        supabase.table("photos")
        .select("*")
        .eq("event_id", evt["id"])
        .order("created_at", desc=True)
        .execute()
        .data
    )
    return jsonify(event_row_to_json(evt, photos))


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=True)
