import os
import uuid
from datetime import datetime, timezone
from flask import Flask, render_template, request, redirect, url_for, flash, Response, abort
from werkzeug.utils import secure_filename
from google.cloud import storage, firestore

app = Flask(__name__)
app.secret_key = os.environ.get("FLASK_SECRET_KEY", "dev-secret-change-in-prod")

BUCKET_NAME = os.environ.get("BUCKET_NAME", "")
FIRESTORE_COLLECTION = os.environ.get("FIRESTORE_COLLECTION", "flood_reports")
ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "webp"}

_storage_client = None
_firestore_client = None


def get_storage_client():
    global _storage_client
    if _storage_client is None:
        _storage_client = storage.Client()
    return _storage_client


def get_firestore_client():
    global _firestore_client
    if _firestore_client is None:
        _firestore_client = firestore.Client()
    return _firestore_client


def allowed_file(filename: str) -> bool:
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS


@app.route("/health")
def health():
    return {"status": "ok", "bucket_configured": bool(BUCKET_NAME)}, 200


@app.route("/")
def index():
    reports = []
    error_msg = None
    try:
        db = get_firestore_client()
        docs = (
            db.collection(FIRESTORE_COLLECTION)
            .order_by("uploaded_at", direction=firestore.Query.DESCENDING)
            .limit(24)
            .stream()
        )
        for doc in docs:
            data = doc.to_dict()
            data["id"] = doc.id
            reports.append(data)
    except Exception as e:
        error_msg = f"Gagal memuat data dari Firestore: {e}"

    return render_template("index.html", reports=reports, error_msg=error_msg)


@app.route("/upload", methods=["POST"])
def upload():
    if not BUCKET_NAME:
        flash("Environment variable BUCKET_NAME belum diatur.", "error")
        return redirect(url_for("index"))

    desa = request.form.get("desa", "").strip()
    kecamatan = request.form.get("kecamatan", "").strip()
    pelapor = request.form.get("pelapor", "Warga").strip() or "Warga"
    deskripsi = request.form.get("deskripsi", "").strip()
    file = request.files.get("photo")

    if not desa or not kecamatan:
        flash("Nama desa dan kecamatan/kabupaten wajib diisi.", "error")
        return redirect(url_for("index"))

    if not file or file.filename == "":
        flash("Silakan pilih file foto terlebih dahulu.", "error")
        return redirect(url_for("index"))

    if not allowed_file(file.filename):
        flash("Format file harus PNG, JPG, JPEG, atau WEBP.", "error")
        return redirect(url_for("index"))

    safe_name = secure_filename(file.filename)
    unique_id = uuid.uuid4().hex[:10]
    blob_name = f"uploads/{unique_id}_{safe_name}"

    try:
        client = get_storage_client()
        bucket = client.bucket(BUCKET_NAME)
        blob = bucket.blob(blob_name)
        blob.metadata = {
            "desa": desa,
            "kecamatan": kecamatan,
            "pelapor": pelapor,
            "deskripsi": deskripsi,
            "uploaded_at": datetime.now(timezone.utc).isoformat(),
        }
        blob.upload_from_file(file.stream, content_type=file.content_type)
        flash(
            f"Foto banjir dari Desa {desa} berhasil di-upload! Thumbnail dan metadata sedang diproses otomatis.",
            "success",
        )
    except Exception as e:
        flash(f"Gagal meng-upload foto: {e}", "error")

    return redirect(url_for("index"))


@app.route("/media/<path:blob_name>")
def serve_media(blob_name):
    if not BUCKET_NAME:
        abort(404)
    if not (blob_name.startswith("uploads/") or blob_name.startswith("thumbnails/")):
        abort(403)
    try:
        client = get_storage_client()
        bucket = client.bucket(BUCKET_NAME)
        blob = bucket.blob(blob_name)
        if not blob.exists():
            abort(404)
        data = blob.download_as_bytes()
        return Response(data, mimetype=blob.content_type or "image/jpeg")
    except Exception:
        abort(404)


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8080))
    app.run(host="0.0.0.0", port=port, debug=False)
