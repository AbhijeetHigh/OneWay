import json
import math
import os
import secrets
import sqlite3
import time
from contextlib import closing
from itertools import pairwise
from uuid import UUID

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

DB = os.environ.get("RIDES_DB", "rides.db")
KEY = os.environ["RIDE_KEY"]
if len(KEY) < 24:
    raise SystemExit("RIDE_KEY must be at least 24 characters")
MAX_MPS = 30
MOVING_KMH = 1.5
ALT_STEP_M = 3  # altitude must move this far before it counts as climbing
ARCHIVE_AFTER_S = 24*3600


with closing(sqlite3.connect(DB)) as c, c:
    c.execute(
        "create table if not exists points(ride_id text, ts integer, lat real, lng real,"
        " alt real, primary key(ride_id, ts))"
    )
    try:
        c.execute("alter table points add column spd real")
    except sqlite3.OperationalError:
        pass
    c.execute(
        "create table if not exists rides(ride_id text primary key, started_ms integer, distance_m real, moving_s real, elapsed_s real, avg_mps real, max_mps real, gain_m real, n_points integer, path text)"
    )


app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
# Any origin is fine: the X-Key header, not the origin, is what protects the API.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["GET", "POST"],
    allow_headers=["X-Key", "Content-Type"],
)
app.add_middleware(
    GZipMiddleware, minimum_size=1000
)  # the ride reply is big: shrink it


def auth(x_key: str = Header()):
    if not secrets.compare_digest(x_key.encode(), KEY.encode()):
        raise HTTPException(401)


class Batch(BaseModel):
    # [timestamp_ms, lat, lng, altitude_m|null, speed_mps|null]
    points: list[tuple[int, float, float, float | None, float | None]] = Field(max_length=1000)


def hav(a, b):
    p1, p2 = math.radians(a[1]), math.radians(b[1])
    h = (
        math.sin((p2 - p1) / 2) ** 2
        + math.cos(p1) * math.cos(p2) * math.sin(math.radians(b[2] - a[2]) / 2) ** 2
    )
    return 12742000 * math.asin(math.sqrt(h))


def stats(rows):
    kept = rows[:1]
    for p in rows[1:]:
        dt = (p[0] - kept[-1][0]) / 1000
        if dt > 0 and hav(kept[-1], p) / dt <= MAX_MPS:
            kept.append(p)
    dist = moving = vmax = gain = 0.0
    for a, b in pairwise(kept):
        dt, d = (b[0] - a[0]) / 1000, hav(a, b)
        v = b[4] if b[4] is not None else d / dt
        if v * 3.6 >= MOVING_KMH:
            dist += d
            moving += dt
            vmax = max(vmax, v)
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
        "distance_m": dist,
        "moving_s": moving,
        "elapsed_s": (kept[-1][0] - kept[0][0]) / 1000,
        "avg_mps": dist / moving if moving else 0,
        "max_mps": vmax,
        "gain_m": gain,
        "path": [[p[1], p[2]] for p in kept],
    }


def archive(older_than_s):
    """Turn finished rides into one summary row each, then delete their raw points."""
    cutoff = int(time.time() * 1000) - int(older_than_s * 1000)
    with closing(sqlite3.connect(DB)) as c:
        with c:
            ids = [r[0] for r in c.execute("select ride_id from points group by ride_id having max(ts) <= ?", (cutoff,))]
            for rid in ids:
                rows = c.execute("select ts,lat,lng,alt,spd from points where ride_id=? order by ts", (rid,)).fetchall()
                s = stats(rows)
                step = -(-len(s["path"]) // 500)
                path = s["path"][::step]
                if path[-1] != s["path"][-1]:
                    path.append(s["path"][-1])
                c.execute("insert or replace into rides values (?,?,?,?,?,?,?,?,?,?)",
                          (rid, rows[0][0], s["distance_m"], s["moving_s"], s["elapsed_s"], s["avg_mps"],
                           s["max_mps"], s["gain_m"], len(rows), json.dumps(path)))
                c.execute("delete from points where ride_id=?", (rid,))
        if ids:
            c.execute("vacuum")
    return len(ids)


archive(ARCHIVE_AFTER_S)
_last_clean = time.time()


@app.post("/rides/{ride_id}/points", status_code=202, dependencies=[Depends(auth)])
def ingest(ride_id: UUID, b: Batch):
    if not all(-90 <= p[1] <= 90 and -180 <= p[2] <= 180 for p in b.points):
        raise HTTPException(422, "bad coordinates")
    with closing(sqlite3.connect(DB)) as c, c:
        # retries after a dropped request are harmless: (ride_id, ts) is the key
        c.executemany(
            "insert or ignore into points values (?,?,?,?,?,?)",
            [(str(ride_id), *p) for p in b.points],
        )
    global _last_clean
    if time.time() - _last_clean > 600:
        _last_clean = time.time()
        archive(ARCHIVE_AFTER_S)
    return {"accepted": len(b.points)}


@app.get("/rides/{ride_id}", dependencies=[Depends(auth)])
def ride(ride_id: UUID):
    with closing(sqlite3.connect(DB)) as c:
        c.row_factory = sqlite3.Row
        rows = c.execute(
            "select ts,lat,lng,alt,spd from points where ride_id=? order by ts",
            (str(ride_id),),
        ).fetchall()
        done = (
            None
            if rows
            else c.execute(
                "select * from rides where ride_id=?", (str(ride_id),)
            ).fetchone()
        )
    if rows:
        return stats([tuple(r) for r in rows])  # still recording: work it out from the raw points
    if not done:
        raise HTTPException(404)
    return {**dict(done), "path": json.loads(done["path"])}


@app.get("/rides", dependencies=[Depends(auth)])
def history():
    with closing(sqlite3.connect(DB)) as c:
        c.row_factory = sqlite3.Row
        cur = c.execute(
            "select ride_id,started_ms,distance_m,moving_s,avg_mps,max_mps,gain_m"
            " from rides order by started_ms desc limit 200"
        )
        return [dict(r) for r in cur]


@app.post("/archive", dependencies=[Depends(auth)])
def archive_now(hours: float = Query(24, ge=0)):
    # hours=0 archives every ride, even one still being recorded: do not flush mid-ride
    return {"archived": archive(hours * 3600)}


@app.get("/")
def index():
    return FileResponse("www/index.html")
