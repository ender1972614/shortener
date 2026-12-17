import re
import secrets
import sqlite3
import string
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, HttpUrl

from .db import get_conn, init_db

ALPHABET = string.ascii_letters + string.digits
CODE_LENGTH = 7
CUSTOM_CODE_RE = re.compile(r"^[A-Za-z0-9_-]{3,32}$")
RESERVED = {"health", "links", "docs", "openapi.json", "redoc"}


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield


app = FastAPI(title="URL Shortener", version="1.0.0", lifespan=lifespan)


class LinkCreate(BaseModel):
    url: HttpUrl
    custom_code: str | None = None


class LinkOut(BaseModel):
    code: str
    url: str
    clicks: int
    created_at: str


def generate_code() -> str:
    return "".join(secrets.choice(ALPHABET) for _ in range(CODE_LENGTH))


@app.get("/health")
def health():
    """Used by Azure App Service health checks."""
    with get_conn() as conn:
        conn.execute("SELECT 1")
    return {"status": "ok"}


@app.post("/links", response_model=LinkOut, status_code=201)
def create_link(payload: LinkCreate):
    url = str(payload.url)

    if payload.custom_code:
        code = payload.custom_code
        if not CUSTOM_CODE_RE.match(code) or code.lower() in RESERVED:
            raise HTTPException(400, "Invalid custom code")
        attempts = 1
    else:
        code = generate_code()
        attempts = 5

    for _ in range(attempts):
        try:
            with get_conn() as conn:
                conn.execute(
                    "INSERT INTO links (code, url) VALUES (?, ?)", (code, url)
                )
                row = conn.execute(
                    "SELECT * FROM links WHERE code = ?", (code,)
                ).fetchone()
            return dict(row)
        except sqlite3.IntegrityError:
            if payload.custom_code:
                raise HTTPException(409, "Code already in use")
            code = generate_code()  # collision, try again

    raise HTTPException(500, "Could not generate a unique code")


@app.get("/links", response_model=list[LinkOut])
def list_links(limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0)):
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM links ORDER BY created_at DESC, rowid DESC LIMIT ? OFFSET ?",
            (limit, offset),
        ).fetchall()
    return [dict(r) for r in rows]


@app.get("/links/{code}", response_model=LinkOut)
def get_link(code: str):
    with get_conn() as conn:
        row = conn.execute("SELECT * FROM links WHERE code = ?", (code,)).fetchone()
    if row is None:
        raise HTTPException(404, "Link not found")
    return dict(row)


@app.delete("/links/{code}", status_code=204)
def delete_link(code: str):
    with get_conn() as conn:
        cur = conn.execute("DELETE FROM links WHERE code = ?", (code,))
    if cur.rowcount == 0:
        raise HTTPException(404, "Link not found")


# Keep this route LAST so it doesn't shadow the routes above.
@app.get("/{code}")
def redirect(code: str):
    with get_conn() as conn:
        row = conn.execute("SELECT url FROM links WHERE code = ?", (code,)).fetchone()
        if row is None:
            raise HTTPException(404, "Link not found")
        conn.execute("UPDATE links SET clicks = clicks + 1 WHERE code = ?", (code,))
    # 302 (not 301) so browsers don't cache it and every click is counted.
    return RedirectResponse(row["url"], status_code=302)


# --- Web page at "/" (added later; "/" does not clash with /{code}) ---
from pathlib import Path  # noqa: E402
from fastapi.responses import FileResponse  # noqa: E402


@app.get("/", include_in_schema=False)
def home():
    return FileResponse(Path(__file__).parent / "static" / "index.html")
