# usg-integration-system

[English](README.md)

Sistem open source yang menerima gambar dari alat USG berstandar DICOM, menyimpannya, menampilkannya di browser,
menautkannya ke order dan pasien yang benar, dan menyambung ke SIMRS mana pun lewat adapter.

> **Versi 0.1.0. Belum untuk penggunaan klinis.** Baru diuji dengan gambar sintetis.
> Belum ada alat fisik yang diuji ([alat yang sudah diuji](docs/devices.md)).

## Mulai cepat

Butuh Docker dengan Docker Compose v2.

```sh
sh scripts/init-env.sh <IP-LAN-server>   # membuat .env berisi kata sandi acak dan menampilkan login pertama
docker compose up -d --build
```

Buka `https://<server>/app` (halaman staf: order dan antrean verifikasi) atau `https://<server>/` (penampil gambar).
Panduan lengkap instalasi, backup, pemulihan, pemantauan, dan pembaruan: [docs/id/operations.md](docs/id/operations.md).
Referensi REST API: `https://<USG_HOSTNAME>/api/docs`.

Sertifikat berasal dari CA privat yang dibuat Caddy saat pertama berjalan. Agar browser tidak memberi peringatan,
pasang sertifikat akarnya di setiap komputer klien:

```sh
docker compose cp caddy:/data/caddy/pki/authorities/local/root.crt usgis-root.crt
```

## Menyambungkan alat

1. Di alat USG: AE Title tujuan `USGIS`, IP server, port `USG_DICOM_PORT` (bawaan 4242).
2. Di server: salin `devices/example.yaml.sample` menjadi `devices/<nama>.yaml`, isi AE Title dan IP alat,
   lalu jalankan `docker compose restart ingest`. Gambar atau query worklist dari AE Title atau IP lain ditolak.

Pengecekan IP butuh server Linux: Docker Desktop (Windows/macOS) menyembunyikan IP asli alat.

## Cara gambar ditautkan

Buat order di halaman staf `/app` atau lewat `POST /api/orders`; setiap order terjadwal muncul di Modality Worklist alat.
Saat gambar masuk, study ditautkan ke order lewat nomor akses, lalu lewat Study Instance UID, dan hanya jika
ID pasien cocok. Selain itu masuk antrean verifikasi (`GET /api/studies?link_status=pending`), tempat petugas
menautkannya manual di `/app` (atau `POST /api/studies/{uid}/link`). Tidak ada yang dibuang. Setiap tindakan tercatat di log
audit; `GET /api/audit/verify` memeriksa rantai hash-nya.

Peran: `admin` (semua), `operator` (order, penautan), `doctor` (baca dan lihat gambar).

Menyambungkan SIMRS (REST, FHIR, adapter sendiri, mode tautan): [docs/adapters.md](docs/adapters.md#panduan-cepat-bahasa-indonesia).

## Kirim gambar uji

```sh
pip install -r requirements-dev.txt
python tools/synth/generate.py build/synth/demo
cp tests/integration/devices/simulator.yaml devices/
docker compose --profile test up -d
docker compose exec simulator storescu +sd -aet USGSIM -aec USGIS orthanc 4242 /data/demo
```

## Tidak ada Docker di komputer Anda?

Uji integrasi berjalan di GitHub Actions pada setiap pull request. Untuk mencoba sistem secara manual tanpa Docker
lokal, buka repositori di GitHub Codespaces (image bawaannya sudah berisi Docker) lalu jalankan langkah mulai cepat di sana.

## Pengembangan

```sh
pip install -r requirements-dev.txt
pip install -r core/requirements.txt
ruff check . && ruff format --check . && mypy core/src core/tests tools tests && pytest
```

Uji integrasi butuh stack yang berjalan. CI menjalankannya di setiap pull request (`.github/workflows/ci.yml`).
Keputusan arsitektur ada di `docs/adr/`.

## Kontribusi dan keamanan

[CONTRIBUTING.md](CONTRIBUTING.md), [SECURITY.md](SECURITY.md), [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md),
[CHANGELOG.md](CHANGELOG.md).

## Lisensi

Apache-2.0. Lihat [LICENSE](LICENSE).
