# Hosted deployment notes

Repository ini menyertakan `render.yaml` dan Dockerfile agar dapat di-deploy sebagai web service Docker.

1. Push seluruh isi folder proyek ke repository GitHub.
2. Di Render, buat Blueprint dari repository tersebut dan tinjau konfigurasi sebelum menerapkan.
3. Setelah service aktif, buka URL yang disediakan Render.

## Batasan MVP

- Agent 01 (riset), Agent 03 (QC), dan Agent 04 (final review) masih berupa alur kerja manual/operator; belum ada model AI yang terhubung.
- Agent 02 menggunakan FFmpeg untuk render crop vertikal 9:16, 1080x1920.
- Tidak ada transkripsi otomatis, deteksi scene berbasis AI, subtitle otomatis, integrasi sosial, atau auto-publish.
- Approval boss harus dilakukan secara manual setelah QC PASSED.
- Paket ini belum menjamin data persisten pada layanan hosting dengan filesystem sementara. Konfigurasi Render free di `render.yaml` memakai `/tmp`; data unggahan/database dapat hilang saat restart atau redeploy. Gunakan persistent disk/database sebelum produksi.
- Batas unggah aplikasi: 2 GB per video.
