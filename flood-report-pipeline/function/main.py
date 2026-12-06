import io
import os
from datetime import datetime, timezone
import functions_framework
from PIL import Image, ImageOps
from google.cloud import storage, firestore

FIRESTORE_COLLECTION = os.environ.get("FIRESTORE_COLLECTION", "flood_reports")
THUMBNAIL_MAX_SIZE = (400, 400)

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


@functions_framework.cloud_event
def process_flood_photo(cloud_event):
    """Terpicu otomatis saat foto di-upload ke Cloud Storage (folder uploads/).
    Membuat thumbnail dan menyimpan metadata laporan banjir ke Firestore.
    """
    data = cloud_event.data
    bucket_name = data["bucket"]
    file_name = data["name"]

    # Hindari infinite loop: proses hanya file di dalam folder uploads/
    if not file_name.startswith("uploads/") or file_name.endswith("/"):
        print(f"Melewati objek non-upload: {file_name}")
        return

    storage_client = get_storage_client()
    bucket = storage_client.bucket(bucket_name)
    source_blob = bucket.blob(file_name)
    source_blob.reload()

    raw_bytes = source_blob.download_as_bytes()
    img = Image.open(io.BytesIO(raw_bytes))
    img = ImageOps.exif_transpose(img)
    orig_width, orig_height = img.size

    if img.mode in ("RGBA", "P", "LA"):
        img = img.convert("RGB")

    img.thumbnail(THUMBNAIL_MAX_SIZE, Image.Resampling.LANCZOS)
    thumb_buffer = io.BytesIO()
    img.save(thumb_buffer, format="JPEG", quality=82, optimize=True)
    thumb_bytes = thumb_buffer.getvalue()

    base_name = file_name.split("/")[-1].rsplit(".", 1)[0]
    thumb_path = f"thumbnails/{base_name}_thumb.jpg"

    thumb_blob = bucket.blob(thumb_path)
    thumb_blob.upload_from_string(thumb_bytes, content_type="image/jpeg")

    custom_meta = source_blob.metadata or {}
    doc_data = {
        "file_name": file_name.split("/")[-1],
        "original_path": file_name,
        "thumbnail_path": thumb_path,
        "bucket": bucket_name,
        "desa": custom_meta.get("desa", "Tidak diketahui"),
        "kecamatan": custom_meta.get("kecamatan", "Aceh"),
        "pelapor": custom_meta.get("pelapor", "Warga"),
        "deskripsi": custom_meta.get("deskripsi", ""),
        "original_size_kb": round((source_blob.size or len(raw_bytes)) / 1024, 1),
        "thumbnail_size_kb": round(len(thumb_bytes) / 1024, 1),
        "original_width": orig_width,
        "original_height": orig_height,
        "uploaded_at": custom_meta.get("uploaded_at", datetime.now(timezone.utc).isoformat()),
        "processed_at": datetime.now(timezone.utc).isoformat(),
    }

    db = get_firestore_client()
    doc_id = base_name
    db.collection(FIRESTORE_COLLECTION).document(doc_id).set(doc_data)
    print(f"Berhasil memproses {file_name} -> {thumb_path} & simpan metadata Firestore ({doc_id}).")
