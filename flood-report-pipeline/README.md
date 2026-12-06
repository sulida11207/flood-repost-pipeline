# Flood Report Photo Pipeline (Topik 5 - Cloud Computing)

Aplikasi web dan pipeline pemrosesan foto laporan banjir dari desa-desa di Aceh menggunakan **Google Cloud Platform (GCP)** di region `asia-southeast2` (Jakarta).

## Arsitektur Layanan
1. **Cloud Run (`flood-web-app`)**: Web app Flask dengan URL publik HTTPS untuk warga meng-upload foto banjir beserta nama desa, kecamatan, dan keterangan, serta melihat galeri laporan terbaru.
2. **Cloud Storage**: Menyimpan foto asli di folder `uploads/` dan hasil thumbnail di folder `thumbnails/`.
3. **Cloud Run Functions (`process-flood-photo`)**: Terpicu otomatis (Eventarc `google.cloud.storage.object.v1.finalized`) saat foto baru masuk ke `uploads/`, membuat thumbnail 400x400 px dengan Pillow, lalu menyimpan metadata ke Firestore.
4. **Cloud Firestore (Native Mode)**: Menyimpan metadata laporan (`desa`, `kecamatan`, `pelapor`, `deskripsi`, `original_path`, `thumbnail_path`, `uploaded_at`, `processed_at`).

Diagram arsitektur tersedia di file `architecture.drawio` (buka melalui https://app.diagrams.net).

---

## Struktur Folder
```text
.
├── .gitignore
├── README.md
├── architecture.drawio
├── web-app/
│   ├── app.py
│   ├── Dockerfile
│   └── requirements.txt
│   └── templates/
│       └── index.html
└── function/
    ├── main.py
    └── requirements.txt
```

---

## Prasyarat & Keamanan (IAM Least Privilege)
- Hanya **1 anggota** yang memiliki role `Owner` pada project GCP.
- Anggota lain ditambahkan melalui **IAM & Admin** dengan akun Google masing-masing dan role minimal sesuai tugasnya (misal `Cloud Run Admin`, `Storage Object Admin`, `Cloud Datastore User`, atau `Viewer`).
- **Jangan pernah** meng-upload file JSON service account key, password, atau `.env` ke GitHub.

---

## Langkah Setup & Deploy di GCP

### 1. Set Variabel Lingkungan & Aktifkan API
```bash
export PROJECT_ID="ganti-dengan-project-id"
export REGION="asia-southeast2"
export BUCKET_NAME="${PROJECT_ID}-flood-photos"

gcloud config set project $PROJECT_ID

gcloud services enable \
  run.googleapis.com \
  cloudfunctions.googleapis.com \
  cloudbuild.googleapis.com \
  artifactregistry.googleapis.com \
  eventarc.googleapis.com \
  storage.googleapis.com \
  firestore.googleapis.com
```

### 2. Buat Cloud Storage Bucket & Firestore Database
```bash
# Buat bucket privat (tanpa akses publik allUsers)
gcloud storage buckets create gs://$BUCKET_NAME \
  --location=$REGION \
  --uniform-bucket-level-access

# Buat database Firestore Native mode
gcloud firestore databases create --location=$REGION
```

### 3. Beri Izin Eventarc ke Service Account Cloud Storage
```bash
PROJECT_NUMBER=$(gcloud projects describe $PROJECT_ID --format="value(projectNumber)")
GCS_SA=$(gcloud storage service-agent --project=$PROJECT_ID)

gcloud projects add-iam-policy-binding $PROJECT_ID \
  --member="serviceAccount:${GCS_SA}" \
  --role="roles/pubsub.publisher"
```

### 4. Deploy Cloud Run Function (`process-flood-photo`)
```bash
cd function
gcloud functions deploy process-flood-photo \
  --gen2 \
  --runtime=python311 \
  --region=$REGION \
  --source=. \
  --entry-point=process_flood_photo \
  --trigger-event-filters="type=google.cloud.storage.object.v1.finalized" \
  --trigger-event-filters="bucket=${BUCKET_NAME}" \
  --set-env-vars="FIRESTORE_COLLECTION=flood_reports"
cd ..
```

### 5. Deploy Web App Flask ke Cloud Run (`flood-web-app`)
```bash
cd web-app
gcloud run deploy flood-web-app \
  --source=. \
  --region=$REGION \
  --allow-unauthenticated \
  --set-env-vars="BUCKET_NAME=${BUCKET_NAME},FIRESTORE_COLLECTION=flood_reports"
cd ..
```
Setelah selesai, Cloud Run akan menampilkan **Service URL** berbasis `https://...run.app` yang siap didemokan.

---

## Kontrol Biaya
1. Buka **Billing -> Budgets & alerts** di GCP Console, lalu buat budget alert (misal batas Rp 100.000 atau $5 dengan alert di 50%, 80%, 100%).
2. Buat estimasi biaya bulanan melalui **Google Cloud Pricing Calculator** untuk Cloud Run, Cloud Storage, Cloud Run Functions, dan Firestore.
3. Ambil screenshot halaman **Billing** dan **Pricing Calculator** untuk dimasukkan ke laporan PDF.
