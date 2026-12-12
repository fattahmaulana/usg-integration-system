# Connecting a SIMRS (adapter guide)

[Panduan cepat dalam Bahasa Indonesia](#panduan-cepat-bahasa-indonesia) is at the end.

usg-integration-system talks to a hospital/clinic information system (SIMRS) through an **adapter** with four calls:

| Call | Direction | When |
|---|---|---|
| `pending_orders()` | SIMRS → us | every `USGIS_SYNC_INTERVAL` seconds |
| `patient(mrn)` | SIMRS → us | when an order does not carry its patient |
| `images_received(order, study)` | us → SIMRS | a study was linked to the order (automatically or by staff) |
| `update_status(order, status)` | us → SIMRS | order became `images_received` or `cancelled` |

Pulled orders become worklist entries on the ultrasound devices. Notifications are written to an outbox in the same
transaction as the change, then delivered by the `sync` service with retry (30 s, 60 s, 2 min … up to 1 h), so a SIMRS
outage delays them but loses nothing. **Both notification calls may arrive more than once: make them idempotent.**

Pick one of four ways. Set it in `.env`, then `docker compose up -d`.

## 1. No SIMRS, or a SIMRS without orders ("link mode")

`USGIS_ADAPTER=none` (default). Staff create orders through the API (or the device operator types the patient in),
and nothing is sent back. To open a patient's images from any SIMRS screen, link to:

```
https://<USG_HOSTNAME>/api/patients/<patient MRN>/viewer   all studies of exactly this patient
https://<USG_HOSTNAME>/viewer?StudyInstanceUIDs=<uid>      one study
```

The user logs in if needed and lands on the images; every opening is written to the audit log.
Do **not** link to the viewer's own `/?mrn=` search: it matches substrings, so MRN `123` would also list `1234`.
Studies without an order wait in the verification queue, which in this mode is optional to work through.

## 2. Generic REST (recommended for most SIMRS; any language)

`USGIS_ADAPTER=rest`, `USGIS_ADAPTER_URL=https://simrs.local/api/usg`, `USGIS_ADAPTER_TOKEN=<secret>`
(sent as `Authorization: Bearer <secret>`), optional `USGIS_ADAPTER_CA=/app/custom/simrs-ca.crt` for a private CA.

Implement four endpoints under that base URL. All bodies are JSON; dates are ISO 8601 with a time zone.

**`GET /orders?status=pending`** → `200`, a list of orders:

```json
[{
  "external_id": "SR-1",                          // your order id (required, stable)
  "accession_number": "REST0001",                 // optional; 1-16 of A-Z a-z 0-9 . _ -  (generated if absent)
  "patient_mrn": "RM-000123",                     // required
  "procedure_description": "US ABDOMEN",          // required, max 64
  "scheduled_at": "2026-01-01T08:00:00+07:00",    // required, with time zone
  "station_aet": "USG_ROOM1",                     // optional: which device should see it
  "patient": {"mrn": "RM-000123", "name": "…", "birth_date": "1990-01-01", "sex": "F"}  // optional
}]
```

Returning an order that was already pulled is fine; it is matched on `external_id`. Stop returning it once it is no
longer pending.

**`GET /patients/{mrn}`** → `200 {"mrn", "name", "birth_date"?, "sex"? ("M"|"F"|"O")}`, or `404` if unknown.

**`POST /orders/{external_id}/images`** → any `2xx`. Body:
`{"accession_number", "study_instance_uid", "viewer_url", "instances", "received_at"}`.
Store `viewer_url` to open the images from your screen. A repeat for the same `study_instance_uid` must not duplicate.

**`PUT /orders/{external_id}/status`** → any `2xx`. Body: `{"accession_number", "status"}`, status is
`images_received` or `cancelled`.

Any non-2xx answer (or a timeout of 30 s) is retried later. A complete reference implementation in ~60 lines is in
`tools/mock_simrs/app.py`.

## 3. HL7 FHIR R4

`USGIS_ADAPTER=fhir`, `USGIS_ADAPTER_URL=https://fhir.example/fhir`, optional token and CA as above.
`USGIS_FHIR_ORDER_QUERY` narrows the order search (default `status=active`; e.g. `status=active&category=…`).

| Here | FHIR |
|---|---|
| pending orders | `GET ServiceRequest?{query}&_include=ServiceRequest:subject` |
| external id / accession | `ServiceRequest.id` / identifier with type `ACSN` (v2-0203) |
| procedure, scheduled time | `ServiceRequest.code` text or display / `occurrenceDateTime`, else `authoredOn` |
| patient MRN | `Patient.identifier` with type `MR`, else the first identifier |
| images received | `POST ImagingStudy` (conditional create on `urn:dicom:uid` identifier), `basedOn` the request |
| `images_received` / `cancelled` | `ServiceRequest.status` → `completed` / `revoked` (with `If-Match`) |

Tested against HAPI FHIR v9.0.0 only. Profiles of national platforms (e.g. SATUSEHAT) are **not** tested.

## 4. Your own Python adapter

For a SIMRS whose API fits none of the above. Put a module in `adapters/` (mounted at `/app/custom`) and set
`USGIS_ADAPTER=my_simrs:MySimrsAdapter`. The class needs a `from_env(env)` classmethod and the four methods of
`core/src/usgis/adapters/base.py`; only the packages already in the image are available (`httpx` for HTTP).

```python
from usgis.adapters import Order, OrderRef, Patient, Study


class MySimrsAdapter:
    @classmethod
    def from_env(cls, env):
        return cls(env["USGIS_ADAPTER_URL"])

    def __init__(self, url):
        self.url = url

    def pending_orders(self) -> list[Order]: ...
    def patient(self, mrn: str) -> Patient | None: ...
    def images_received(self, order: OrderRef, study: Study) -> None: ...
    def update_status(self, order: OrderRef, status: str) -> None: ...
```

Raise an exception on any failure; the call is retried.

## Check your adapter: contract test

Against a **staging** SIMRS with at least one pending order (it sends test notifications for that order):

```sh
docker compose exec sync python -m usgis contract-test
```

It prints `adapter conforms`, or one `FAIL` line per broken rule (missing time zone, unknown patient, rejected data,
error on a repeated notification, …). Never run it against production.

Watch delivery: `docker compose logs -f sync`. Failed notifications keep their last error in the `outbox` table.

---

## Panduan cepat (Bahasa Indonesia)

Sistem bicara dengan SIMRS lewat **adapter** yang punya empat fungsi: ambil order tertunda, ambil data pasien,
beri tahu gambar diterima, dan perbarui status order. Pilih salah satu cara di `.env`:

1. **Tanpa SIMRS / SIMRS tanpa order (mode tautan):** `USGIS_ADAPTER=none`. Order dibuat petugas. Dari SIMRS, cukup
   buat tautan `https://<host>/api/patients/<no. RM>/viewer` untuk membuka semua gambar pasien itu saja.
   Jangan memakai `/?mrn=` milik viewer: pencariannya substring, jadi RM `123` juga menampilkan `1234`.
2. **REST (disarankan, bahasa apa pun):** `USGIS_ADAPTER=rest`, isi `USGIS_ADAPTER_URL` dan `USGIS_ADAPTER_TOKEN`.
   SIMRS cukup membuat empat endpoint: `GET /orders?status=pending`, `GET /patients/{mrn}`,
   `POST /orders/{id}/images`, `PUT /orders/{id}/status`. Format JSON ada di bagian 2 di atas; contoh lengkap
   ada di `tools/mock_simrs/app.py`.
3. **FHIR R4:** `USGIS_ADAPTER=fhir` dan URL server FHIR.
4. **Adapter Python sendiri:** taruh modul di folder `adapters/`, isi `USGIS_ADAPTER=modul:NamaKelas`.

Notifikasi bisa terkirim lebih dari sekali (dicoba ulang jika SIMRS mati), jadi endpoint SIMRS harus tahan
pengiriman ganda. Setelah selesai, periksa dengan `docker compose exec sync python -m usgis contract-test`
terhadap SIMRS **staging** yang punya minimal satu order tertunda.
