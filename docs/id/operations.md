# Instalasi dan operasional

[English](../en/operations.md)

## 1. Server

- Komputer Linux di jaringan yang sama dengan alat USG (pengecekan IP alat tidak bekerja dengan Docker Desktop di
  Windows/macOS). Yang sudah diuji hanya Ubuntu 24.04 x86_64 (di CI); kebutuhan perangkat keras belum diukur.
- Alamat IP LAN tetap, agar alat bisa menjangkaunya.
- Ruang disk untuk gambar, ditambah disk kedua atau folder jaringan untuk backup.

Pasang Docker Engine beserta plugin Compose: https://docs.docker.com/engine/install/

## 2. Instalasi

```sh
git clone https://github.com/fattahmaulana/usg-integration-system.git
cd usg-integration-system
git checkout v0.1.0
sh scripts/init-env.sh 192.168.1.10      # IP LAN atau nama host server Anda
docker compose up -d --build
```

`init-env.sh` membuat `.env` berisi kata sandi acak, lalu menampilkan login admin pertama dan kata sandi backup.
**Catat kata sandi backup di tempat aman di luar server.** Tanpa itu backup tidak bisa dipulihkan.

Buka `https://<server>/app` lalu masuk. Segera ganti kata sandi admin:

```sh
curl -k -c c.txt -H 'Content-Type: application/json' -d '{"username":"admin","password":"<dari init-env>"}' https://<server>/api/login
curl -k -b c.txt -H 'Content-Type: application/json' -d '{"current_password":"<lama>","new_password":"<baru, min. 12 karakter>"}' https://<server>/api/users/me/password
```

Buat akun staf (`admin`, `operator`, atau `doctor`) lewat `POST /api/users`; lihat `https://<server>/api/docs`.

Agar browser tidak memberi peringatan sertifikat, pasang CA privat di setiap komputer klien:
`docker compose cp caddy:/data/caddy/pki/authorities/local/root.crt usgis-root.crt`.

## 3. Alat USG

Untuk setiap alat: salin `devices/example.yaml.sample` menjadi `devices/<nama>.yaml`, isi AE Title dan IP-nya, lalu
`docker compose restart ingest`. Di alat, isi AE Title tujuan `USGIS`, IP server, port 4242. Kirim gambar uji atau
jalankan fitur "verify" (C-ECHO) di alat. Lihat [devices.md](../devices.md) untuk daftar yang sudah diuji.

## 4. Pemakaian harian

- `https://<server>/app`: antrean verifikasi (studi yang tidak bisa ditautkan otomatis), order baru, daftar order.
  Bahasa Indonesia dan Inggris.
- `https://<server>/`: penampil gambar (OHIF).
- Sambungan SIMRS: [adapters.md](../adapters.md).

## 5. Pemantauan

`GET https://<server>/api/status` mengembalikan 200 bila sehat, dan 503 beserta daftar `problems` bila tidak:
`orthanc_unreachable`, `ingest_behind`, `simrs_unreachable`, `disk_low` (sisa ruang di bawah 10 %). Arahkan
pemantau uptime apa pun ke alamat ini. Halaman staf menampilkan status yang sama di bagian atas.

Pemeriksaan integritas:

```sh
docker compose exec ingest python -m usgis verify-files     # hitung ulang SHA-256 setiap gambar
curl -k -b c.txt https://<server>/api/audit/verify           # rantai hash log audit
```

## 6. Backup

Backup memakai restic (terenkripsi, tanpa duplikasi). Di `.env`:

```sh
COMPOSE_PROFILES=backup
USG_BACKUP_DIR=/mnt/disk-backup/usgis      # disk yang berbeda dari disk gambar
RESTIC_REPOSITORY_2=                       # opsional, salinan di luar lokasi: s3:..., sftp:..., atau path kedua
BACKUP_INTERVAL_HOURS=24
```

Lalu `docker compose up -d`. Setiap backup mengekspor kedua database, menyimpannya bersama semua gambar, menyimpan
7 snapshot harian, 4 mingguan, dan 12 bulanan, lalu memeriksa repositori. Jalankan sekarang:
`docker compose run --rm backup backup.sh`. Daftar snapshot: `docker compose run --rm backup restic snapshots`.

Simpan tiga salinan di dua jenis media, satu di luar lokasi (3-2-1). **Uji pemulihan di komputer cadangan secara
berkala.**

## 7. Pemulihan

Langkah ini **mengganti** semua data saat ini dengan isi snapshot.

```sh
docker compose down
docker compose run --rm backup restore.sh latest      # atau ID snapshot
docker compose up -d
docker compose exec ingest python -m usgis verify-files
```

Di server baru: pasang seperti bagian 2, tetapi salin `.env` lama alih-alih menjalankan `init-env.sh`, dan arahkan
`USG_BACKUP_DIR` ke backup. Jika volume data Caddy baru, setiap klien harus memasang sertifikat akar yang baru.

Prosedur ini diuji di CI (`test_backup_and_restore_round_trip`).

## 8. Pembaruan versi

```sh
docker compose run --rm backup backup.sh      # backup dulu
git fetch --tags && git checkout v<versi baru>
docker compose up -d --build
```

Migrasi database berjalan otomatis saat start. Baca [CHANGELOG.md](../../CHANGELOG.md) terlebih dahulu.
