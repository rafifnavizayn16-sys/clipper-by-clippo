# Clipper by Clippo

MVP dashboard untuk alur campaign, upload video, pencatatan timestamp klip, render vertikal dengan FFmpeg, QC manual, dan persetujuan boss.

## Jalankan lokal

```bash
pip install -r requirements.txt
uvicorn app.main:app --reload
```

Buka `http://127.0.0.1:8000`.

## Docker

```bash
docker build -t clipper-by-clippo .
docker run -p 8000:8000 -v clippo-data:/app/data clipper-by-clippo
```

Lihat `README_HOSTED.md` untuk catatan deployment.
