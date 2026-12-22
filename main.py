import math, os, secrets, sqlite3
from contextlib import closing
from uuid import UUID

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

DB = os.environ.get("RIDES_DB", "rides.db")
KEY = os.environ["RIDE_KEY"]
if len(KEY) < 24:
    raise SystemExit("RIDE_KEY must be at least 24 characters")
MAX_MPS = 30        # faster than this between points = GPS spike, dropped
MOVING_KMH = 1.5    # slower than this = stopped
ALT_STEP_M = 3      # altitude must move this far before it counts as climbing

# shortcut: SQLite, no PostGIS, one shared key and no per-user accounts. Upgrade when you need spatial queries or multiple users.
with closing(sqlite3.connect(DB)) as c, c:
    c.execute("create table if not exists points(ride_id text, ts integer, lat real, lng real, alt real, primary key(ride_id, ts))")

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
# The app's WebView sends cross-origin requests, so it asks permission first (OPTIONS).
# Any origin is fine: the X-Key header, not the origin, is what protects the API.
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["GET", "POST"], allow_headers=["X-Key", "Content-Type"])
app.add_middleware(GZipMiddleware, minimum_size=1000)  # the ride reply is big: shrink it


def auth(x_key: str = Header()):
    if not secrets.compare_digest(x_key.encode(), KEY.encode()):
        raise HTTPException(401)


class Batch(BaseModel):
    # [timestamp_ms, lat, lng, altitude_m|null]
    points: list[tuple[int, float, float, float | None]] = Field(max_length=1000)


def hav(a, b):
    p1, p2 = math.radians(a[1]), math.radians(b[1])
    h = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(b[2] - a[2]) / 2) ** 2
    return 12742000 * math.asin(math.sqrt(h))


def stats(rows):
    # shortcut: a bad first point makes every later point look like a spike. Upgrade: seed from median.
    kept = rows[:1]
    for p in rows[1:]:
        dt = (p[0] - kept[-1][0]) / 1000
        if dt > 0 and hav(kept[-1], p) / dt <= MAX_MPS:
            kept.append(p)
    dist = moving = vmax = gain = 0.0
    for a, b in zip(kept, kept[1:]):
        dt, d = (b[0] - a[0]) / 1000, hav(a, b)
        if d / dt * 3.6 >= MOVING_KMH:  # distance only while moving: stops the jitter adding fake km
            dist += d
            moving += dt
            vmax = max(vmax, d / dt)
    ref = None
    for p in kept:
        if p[3] is None:
            continue
        if ref is None:
            ref = p[3]
        elif p[3] - ref >= ALT_STEP_M:
            gain += p[3] - ref
            ref = p[3]
        elif ref - p[3] >= ALT_STEP_M:
            ref = p[3]
    return {
        "distance_m": dist, "moving_s": moving,
        "elapsed_s": (kept[-1][0] - kept[0][0]) / 1000,
        "avg_mps": dist / moving if moving else 0, "max_mps": vmax, "gain_m": gain,
        "path": [[p[1], p[2]] for p in kept],
    }


@app.post("/rides/{ride_id}/points", status_code=202, dependencies=[Depends(auth)])
def ingest(ride_id: UUID, b: Batch):
    if not all(-90 <= p[1] <= 90 and -180 <= p[2] <= 180 for p in b.points):
        raise HTTPException(422, "bad coordinates")
    with closing(sqlite3.connect(DB)) as c, c:
        # retries after a dropped request are harmless: (ride_id, ts) is the key
        c.executemany("insert or ignore into points values (?,?,?,?,?)", [(str(ride_id), *p) for p in b.points])
    return {"accepted": len(b.points)}


@app.get("/rides/{ride_id}", dependencies=[Depends(auth)])
def ride(ride_id: UUID):
    with closing(sqlite3.connect(DB)) as c:
        rows = c.execute("select ts,lat,lng,alt from points where ride_id=? order by ts", (str(ride_id),)).fetchall()
    if not rows:
        raise HTTPException(404)
    return stats(rows)


@app.get("/")
def index():
    return FileResponse("www/index.html")
