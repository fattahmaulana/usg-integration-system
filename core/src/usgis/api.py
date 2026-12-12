"""REST API, login, and the forward_auth check Caddy uses to guard the viewer and DICOMweb."""

import hashlib
import secrets
from collections.abc import Callable, Iterator
from datetime import UTC, date, datetime
from typing import Annotated, Any, Literal

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from pydicom.uid import generate_uid

from . import audit, config, db, worklist

settings = config.load()
hasher = PasswordHasher()
DUMMY_HASH = hasher.hash(secrets.token_hex(16))  # verify against it when the user is unknown: same timing
COOKIE = "usgis_session"
MAX_FAILED_LOGINS = 10
LOCK_MINUTES = 15

app = FastAPI(
    title="usg-integration-system",
    version="0.1.0-dev",
    docs_url="/api/docs",
    redoc_url=None,
    openapi_url="/api/openapi.json",
)

Role = Literal["admin", "operator", "doctor"]
# DICOM SH (16 chars); also safe as a worklist file name.
Accession = Annotated[str, Field(pattern=r"^[A-Za-z0-9._-]{1,16}$")]


def get_conn() -> Iterator[db.Conn]:
    with db.connect(settings.database_url, settings.timezone) as conn:
        yield conn


Conn = Annotated[db.Conn, Depends(get_conn)]


def session_user(conn: db.Conn, request: Request) -> dict[str, Any] | None:
    token = request.cookies.get(COOKIE)
    if not token:
        return None
    return conn.execute(
        "SELECT u.id, u.username, u.role FROM session s JOIN users u ON u.id = s.user_id"
        " WHERE s.token_hash = %s AND s.expires_at > now() AND u.active",
        (hashlib.sha256(token.encode()).hexdigest(),),
    ).fetchone()


def require(*roles: Role) -> Callable[[db.Conn, Request], dict[str, Any]]:
    def dep(conn: Conn, request: Request) -> dict[str, Any]:
        user = session_user(conn, request)
        if user is None:
            raise HTTPException(401, "login required")
        if roles and user["role"] not in roles:
            raise HTTPException(403, "not allowed for your role")
        return user

    return dep


AnyUser = Annotated[dict[str, Any], Depends(require())]
Staff = Annotated[dict[str, Any], Depends(require("admin", "operator"))]
Admin = Annotated[dict[str, Any], Depends(require("admin"))]


# ---------- auth ----------


class Login(BaseModel):
    username: str = Field(max_length=100)
    password: str = Field(max_length=200)


@app.post("/api/login")
def login(body: Login, conn: Conn, response: Response) -> dict[str, str]:
    u = conn.execute(
        "SELECT id, password_hash, role, failed_logins, locked_until FROM users WHERE username = %s AND active",
        (body.username,),
    ).fetchone()
    if u and u["locked_until"] and u["locked_until"] > datetime.now(UTC):
        raise HTTPException(429, "too many failed logins, try again later")
    try:
        hasher.verify(u["password_hash"] if u else DUMMY_HASH, body.password)
        ok = u is not None
    except VerificationError:
        ok = False
    with conn.transaction():
        if not ok:
            if u:
                conn.execute(
                    "UPDATE users SET failed_logins = failed_logins + 1, locked_until = CASE WHEN"
                    " failed_logins + 1 >= %s THEN now() + make_interval(mins => %s) END WHERE id = %s",
                    (MAX_FAILED_LOGINS, LOCK_MINUTES, u["id"]),
                )
            audit.append(conn, body.username, "auth.login_failed", "user", body.username)
        else:
            assert u is not None
            token = secrets.token_urlsafe(32)
            conn.execute("UPDATE users SET failed_logins = 0, locked_until = NULL WHERE id = %s", (u["id"],))
            conn.execute(
                "INSERT INTO session VALUES (%s, %s, now() + make_interval(hours => %s))",
                (hashlib.sha256(token.encode()).hexdigest(), u["id"], settings.session_hours),
            )
            audit.append(conn, body.username, "auth.login", "user", body.username)
    if not ok or u is None:
        raise HTTPException(401, "wrong username or password")
    response.set_cookie(
        COOKIE, token, httponly=True, secure=True, samesite="strict", max_age=settings.session_hours * 3600
    )
    return {"role": u["role"]}


@app.post("/api/logout")
def logout(conn: Conn, request: Request, response: Response) -> dict[str, str]:
    token = request.cookies.get(COOKIE, "")
    conn.execute("DELETE FROM session WHERE token_hash = %s", (hashlib.sha256(token.encode()).hexdigest(),))
    response.delete_cookie(COOKIE)
    return {"status": "ok"}


@app.get("/auth/check")
def auth_check(conn: Conn, request: Request) -> Response:
    """Caddy forward_auth target: 2xx lets the request through to OHIF or DICOMweb."""
    uri = request.headers.get("x-forwarded-uri", "/")
    method = request.headers.get("x-forwarded-method", "GET")
    user = session_user(conn, request)
    if user is None:
        if uri.startswith("/dicom-web"):
            return Response(status_code=401)
        return Response(status_code=302, headers={"Location": "/login"})
    # Only admins may write through DICOMweb (STOW-RS); everyone logged in may read.
    if uri.startswith("/dicom-web") and method not in ("GET", "HEAD", "OPTIONS") and user["role"] != "admin":
        return Response(status_code=403)
    return Response(status_code=204)


LOGIN_PAGE = """<!doctype html>
<html lang="id"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Masuk / Sign in</title>
<style>body{font-family:system-ui,sans-serif;display:grid;place-items:center;min-height:100vh;margin:0}
form{display:grid;gap:.75rem;width:18rem}input,button{font-size:1rem;padding:.5rem}#err{color:#b00020}</style>
</head><body><form id="f">
<h1>Masuk <small>/ Sign in</small></h1>
<label for="u">Nama pengguna / Username</label><input id="u" autocomplete="username" required>
<label for="p">Kata sandi / Password</label>
<input id="p" type="password" autocomplete="current-password" required>
<button>Masuk / Sign in</button><p id="err" role="alert"></p>
</form><script>
document.getElementById('f').onsubmit = async (e) => {
  e.preventDefault();
  const r = await fetch('/api/login', {method: 'POST', headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({username: u.value, password: p.value})});
  if (r.ok) location.href = '/';
  else document.getElementById('err').textContent =
    r.status === 429 ? 'Terlalu banyak percobaan / Too many attempts' : 'Login gagal / Login failed';
};
</script></body></html>"""


@app.get("/login", response_class=HTMLResponse)
def login_page() -> str:
    return LOGIN_PAGE


# ---------- orders ----------


class Patient(BaseModel):
    mrn: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=200)
    birth_date: date | None = None
    sex: Literal["M", "F", "O"] | None = None


class NewOrder(BaseModel):
    accession_number: Accession | None = None
    patient: Patient
    procedure_description: str = Field(min_length=1, max_length=64)
    station_aet: str | None = Field(default=None, max_length=16)
    scheduled_at: datetime
    external_id: str | None = Field(default=None, max_length=200)


ORDER_COLUMNS = (
    "o.accession_number, o.status, o.procedure_description, o.station_aet, o.scheduled_at,"
    " o.study_instance_uid, o.external_id, p.mrn AS patient_mrn, p.name AS patient_name"
)


@app.post("/api/orders", status_code=201)
def create_order(body: NewOrder, conn: Conn, user: Staff) -> dict[str, Any]:
    accession = body.accession_number or "U" + secrets.token_hex(6).upper()
    p = body.patient
    with conn.transaction():
        patient_id = conn.execute(
            "INSERT INTO patient (mrn, name, birth_date, sex) VALUES (%s, %s, %s, %s)"
            " ON CONFLICT (mrn) DO UPDATE SET name = EXCLUDED.name, birth_date = EXCLUDED.birth_date,"
            " sex = EXCLUDED.sex RETURNING id",
            (p.mrn, p.name, p.birth_date, p.sex),
        ).fetchone()["id"]  # type: ignore[index]
        if conn.execute("SELECT 1 FROM orders WHERE accession_number = %s", (accession,)).fetchone():
            raise HTTPException(409, "accession number already exists")
        conn.execute(
            "INSERT INTO orders (accession_number, patient_id, procedure_description, station_aet,"
            " scheduled_at, study_instance_uid, external_id) VALUES (%s, %s, %s, %s, %s, %s, %s)",
            (
                accession,
                patient_id,
                body.procedure_description,
                body.station_aet,
                body.scheduled_at,
                generate_uid(),
                body.external_id,
            ),
        )
        audit.append(conn, user["username"], "order.created", "order", accession)
    worklist.sync(conn, settings.worklist_dir)
    return get_order(accession, conn, user)


@app.get("/api/orders")
def list_orders(conn: Conn, user: AnyUser, status: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
    return conn.execute(
        f"SELECT {ORDER_COLUMNS} FROM orders o JOIN patient p ON p.id = o.patient_id"  # noqa: S608
        " WHERE %(status)s::text IS NULL OR o.status = %(status)s ORDER BY o.scheduled_at DESC LIMIT %(limit)s",
        {"status": status, "limit": min(limit, 1000)},
    ).fetchall()


@app.get("/api/orders/{accession}")
def get_order(accession: str, conn: Conn, user: AnyUser) -> dict[str, Any]:
    row = conn.execute(
        f"SELECT {ORDER_COLUMNS} FROM orders o JOIN patient p ON p.id = o.patient_id"  # noqa: S608
        " WHERE o.accession_number = %s",
        (accession,),
    ).fetchone()
    if row is None:
        raise HTTPException(404, "order not found")
    return row


@app.post("/api/orders/{accession}/cancel")
def cancel_order(accession: str, conn: Conn, user: Staff) -> dict[str, Any]:
    with conn.transaction():
        done = conn.execute(
            "UPDATE orders SET status = 'cancelled', updated_at = now()"
            " WHERE accession_number = %s AND status = 'scheduled'",
            (accession,),
        ).rowcount
        if not done:
            raise HTTPException(409, "only scheduled orders can be cancelled")
        audit.append(conn, user["username"], "order.cancelled", "order", accession)
    worklist.sync(conn, settings.worklist_dir)
    return get_order(accession, conn, user)


# ---------- studies and the verification queue ----------


@app.get("/api/studies")
def list_studies(
    conn: Conn,
    user: AnyUser,
    link_status: Literal["auto", "manual", "pending"] | None = None,
    limit: int = 100,
) -> list[dict[str, Any]]:
    return conn.execute(
        "SELECT s.study_instance_uid, s.link_status, s.pending_reason, s.dicom_patient_id, s.dicom_patient_name,"
        " s.dicom_accession, s.received_at, o.accession_number,"
        " (SELECT count(*) FROM instance i WHERE i.study_instance_uid = s.study_instance_uid) AS instances"
        " FROM study s LEFT JOIN orders o ON o.id = s.order_id"
        " WHERE %(ls)s::text IS NULL OR s.link_status = %(ls)s ORDER BY s.received_at DESC LIMIT %(limit)s",
        {"ls": link_status, "limit": min(limit, 1000)},
    ).fetchall()


class Link(BaseModel):
    accession_number: Accession


@app.post("/api/studies/{study_uid}/link")
def link_study(study_uid: str, body: Link, conn: Conn, user: Staff) -> dict[str, str]:
    with conn.transaction():
        study = conn.execute(
            "SELECT link_status FROM study WHERE study_instance_uid = %s FOR UPDATE", (study_uid,)
        ).fetchone()
        if study is None:
            raise HTTPException(404, "study not found")
        if study["link_status"] != "pending":
            raise HTTPException(409, "study is already linked")
        order = conn.execute(
            "SELECT id, status FROM orders WHERE accession_number = %s FOR UPDATE", (body.accession_number,)
        ).fetchone()
        if order is None or order["status"] == "cancelled":
            raise HTTPException(409, "order not found or cancelled")
        conn.execute(
            "UPDATE study SET order_id = %s, link_status = 'manual', pending_reason = NULL"
            " WHERE study_instance_uid = %s",
            (order["id"], study_uid),
        )
        conn.execute(
            "UPDATE orders SET status = 'images_received', updated_at = now() WHERE id = %s AND status = 'scheduled'",
            (order["id"],),
        )
        audit.append(conn, user["username"], "study.linked_manual", "study", study_uid, accession=body.accession_number)
    worklist.sync(conn, settings.worklist_dir)
    return {
        "study_instance_uid": study_uid,
        "link_status": "manual",
        "accession_number": body.accession_number,
    }


# ---------- users, audit, health ----------


class NewUser(BaseModel):
    username: str = Field(pattern=r"^[A-Za-z0-9._-]{3,50}$")
    password: str = Field(min_length=12, max_length=200)
    role: Role


@app.post("/api/users", status_code=201)
def create_user(body: NewUser, conn: Conn, user: Admin) -> dict[str, str]:
    with conn.transaction():
        if conn.execute("SELECT 1 FROM users WHERE username = %s", (body.username,)).fetchone():
            raise HTTPException(409, "username already exists")
        conn.execute(
            "INSERT INTO users (username, password_hash, role) VALUES (%s, %s, %s)",
            (body.username, hasher.hash(body.password), body.role),
        )
        audit.append(conn, user["username"], "user.created", "user", body.username, role=body.role)
    return {"username": body.username, "role": body.role}


@app.get("/api/audit")
def list_audit(conn: Conn, user: Admin, limit: int = 100) -> list[dict[str, Any]]:
    return conn.execute(
        "SELECT seq, ts, actor, action, entity, entity_id FROM audit_log ORDER BY seq DESC LIMIT %s",
        (min(limit, 1000),),
    ).fetchall()


@app.get("/api/audit/verify")
def verify_audit(conn: Conn, user: Admin) -> dict[str, Any]:
    broken = audit.verify(conn)
    return {"ok": broken is None, "first_broken_seq": broken}


@app.get("/api/health")
def health(conn: Conn) -> dict[str, str]:
    conn.execute("SELECT 1")
    return {"status": "ok"}
