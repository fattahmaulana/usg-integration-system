# usg-integration-system

[English](README.md)

Sistem open source yang menerima gambar dari alat USG berstandar DICOM, menyimpannya, menampilkannya di browser,
dan (mulai Fase 2/3) menautkannya ke pasien yang benar dan ke SIMRS mana pun lewat adapter.

> **Status: Fase 1 (fondasi). Belum untuk penggunaan klinis.** Baru diuji dengan gambar sintetis.
> Belum ada alat fisik yang diuji.

## Mulai cepat

Butuh Docker dengan Docker Compose v2.

```sh
cp .env.example .env      # lalu isi setiap nilai kosong dengan string acak yang panjang
docker compose up -d
```

Buka `https://<USG_HOSTNAME>` dan masuk dengan `USG_ADMIN_USER` / `USG_ADMIN_PASSWORD`.

Sertifikat berasal dari CA privat yang dibuat Caddy saat pertama berjalan. Agar browser tidak memberi peringatan,
pasang sertifikat akarnya di setiap komputer klien:

```sh
docker compose cp caddy:/data/caddy/pki/authorities/local/root.crt usgis-root.crt
```

## Kirim gambar uji

```sh
pip install -r requirements-dev.txt
python tools/synth/generate.py build/synth
docker compose --profile test run --rm simulator storescu +sd -aet USGSIM -aec USGIS orthanc 4242 /data
```

## Menyambungkan alat

Di alat USG: AE Title tujuan `USGIS`, IP server, port `USG_DICOM_PORT` (bawaan 4242).
Di server (Fase 1): tambahkan AE Title alat ke `DicomModalities` di `deploy/orthanc/orthanc.json`,
lalu jalankan `docker compose restart orthanc`. AE Title yang tidak dikenal ditolak.

## Pengembangan

```sh
pip install -r requirements-dev.txt
ruff check . && ruff format --check . && mypy tools tests
```

Uji integrasi butuh stack yang berjalan. CI menjalankannya di setiap pull request (`.github/workflows/ci.yml`).
Keputusan arsitektur ada di `docs/adr/`.

## Lisensi

Apache-2.0. Lihat [LICENSE](LICENSE).
