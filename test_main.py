import os, tempfile, uuid
os.environ["RIDES_DB"] = tempfile.mktemp()
KEY = "k" * 24
os.environ["RIDE_KEY"] = KEY
from fastapi.testclient import TestClient
from main import app

c = TestClient(app, headers={"x-key": KEY})
rid = uuid.uuid4()
# 60 s due north at 5 m/s (1 deg lat = 111195 m), 1 point/s, plus one GPS spike
pts = [[1_000_000 + i * 1000, i * 5 / 111195, 0.0, 10.0, None] for i in range(61)]
pts.insert(30, [1_030_500, 50.0, 50.0, 10.0, None])
assert c.post(f"/rides/{rid}/points", json={"points": pts}).status_code == 202
assert c.post(f"/rides/{rid}/points", json={"points": pts}).status_code == 202  # retry: no duplicates
s = c.get(f"/rides/{rid}").json()
assert abs(s["distance_m"] - 300) < 3, s["distance_m"]
assert abs(s["avg_mps"] - 5) < 0.1 and len(s["path"]) == 61  # spike dropped, no dupes
assert s["alt_m"] == 10.0 and s["alt_max_m"] == 10.0
# standing still adds no distance
rid2 = uuid.uuid4()
still = [[i * 1000, 1e-6 * (i % 2), 0.0, None, None] for i in range(30)]
c.post(f"/rides/{rid2}/points", json={"points": still})
assert c.get(f"/rides/{rid2}").json()["distance_m"] == 0
assert c.post(f"/rides/{rid}/points", json={"points": [[1, 99.0, 0.0, None, None]]}).status_code == 422
assert c.get(f"/rides/{uuid.uuid4()}").status_code == 404
assert TestClient(app).get(f"/rides/{rid}").status_code == 422  # no key header
assert TestClient(app, headers={"x-key": "bad"}).get(f"/rides/{rid}").status_code == 401
pre = TestClient(app).options(f"/rides/{rid}/points", headers={"Origin": "https://localhost", "Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "x-key,content-type"})
assert pre.status_code == 200 and pre.headers["access-control-allow-origin"] == "*"
assert c.get(f"/rides/{rid}", headers={"accept-encoding": "gzip"}).headers.get("content-encoding") == "gzip"

# ---- archiving: finished rides become one summary row, their points are deleted
import sqlite3, time
now = int(time.time() * 1000)
npts = lambda r: sqlite3.connect(os.environ["RIDES_DB"]).execute("select count(*) from points where ride_id=?", (str(r),)).fetchone()[0]
old, fresh = uuid.uuid4(), uuid.uuid4()
oldpts = [[1_000_000 + i * 1000, i * 5 / 111195, 0.0, 10.0, None] for i in range(2000)]
for k in (0, 1000):  # the server takes at most 1000 points per request
    assert c.post(f"/rides/{old}/points", json={"points": oldpts[k:k + 1000]}).status_code == 202
c.post(f"/rides/{fresh}/points", json={"points": [[now - i * 1000, i * 5 / 111195, 0.0, None, None] for i in range(5)]})
assert c.post("/archive").json()["archived"] == 3  # rid, rid2, old; not the ride from a few seconds ago
assert npts(old) == 0 and npts(fresh) == 5
s = c.get(f"/rides/{old}").json()
assert abs(s["distance_m"] - 9995) < 50 and len(s["path"]) <= 501 and s["path"][-1][0] == oldpts[-1][1]
assert len(c.get(f"/rides/{fresh}").json()["path"]) == 5  # still recording: served from the raw points
ids = [r["ride_id"] for r in c.get("/rides").json()]
assert str(old) in ids and str(fresh) not in ids
assert c.post("/archive?hours=0").json()["archived"] == 1 and npts(fresh) == 0  # flush everything
assert c.post("/archive?hours=-1").status_code == 422
assert TestClient(app).post("/archive").status_code == 422  # no key header

# ---- the phone's own speed decides "stopped" (60 s at a light with 3 m of GPS wobble)
wob = lambda spd: [[5_000_000 + i * 1000, 22.57 + ((i * 3) % 7 - 3) / 111195, 88.36 + ((i * 5) % 7 - 3) / 111195, None, spd] for i in range(60)]
w0, w1 = uuid.uuid4(), uuid.uuid4()
c.post(f"/rides/{w0}/points", json={"points": wob(0.0)})
c.post(f"/rides/{w1}/points", json={"points": wob(None)})
assert c.get(f"/rides/{w0}").json()["distance_m"] == 0   # phone says 0 m/s: no distance
assert c.get(f"/rides/{w1}").json()["distance_m"] > 50   # no speed sent: falls back to the wobble
fast = uuid.uuid4()
c.post(f"/rides/{fast}/points", json={"points": [[7_000_000 + i * 1000, i * 5 / 111195, 0.0, None, 6.0] for i in range(10)]})
assert abs(c.get(f"/rides/{fast}").json()["max_mps"] - 6.0) < 1e-9  # max speed is the phone's number

# ---- an older database without the speed column is upgraded and keeps its rows
import subprocess, sys
old_db = tempfile.mktemp()
db = sqlite3.connect(old_db)
db.execute("create table points(ride_id text, ts integer, lat real, lng real, alt real, primary key(ride_id, ts))")
db.execute("insert into points values ('a', 1, 1.0, 1.0, null)")
db.commit(); db.close()
subprocess.run([sys.executable, "-c", "import main"], check=True, env={**os.environ, "RIDES_DB": old_db}, capture_output=True)
cols = [r[1] for r in sqlite3.connect(old_db).execute("pragma table_info(points)")]
assert "spd" in cols
kept = sqlite3.connect(old_db).execute("select (select count(*) from points where ride_id='a') + (select count(*) from rides where ride_id='a')").fetchone()[0]
assert kept == 1  # the old row is still there, as a point or already summarized

# ---- elevation: now = middle of the last 5 altitudes, highest = best of those. The first reading is a GPS spike.
seq = [200, 90, 52, 50, 53, 47, 52, 48, 55, 45, 51, 49, 56, 58, 57, 54, 50]
elev = uuid.uuid4()
c.post(f"/rides/{elev}/points", json={"points": [[9_000_000 + i * 1000, i * 5 / 111195, 0.0, a, None] for i, a in enumerate(seq)]})
e = c.get(f"/rides/{elev}").json()
assert e["alt_m"] == 56 and e["alt_max_m"] == 56 and "gain_m" not in e   # the 200 m spike never became the highest
few = uuid.uuid4()
c.post(f"/rides/{few}/points", json={"points": [[9_500_000 + i * 1000, i * 5 / 111195, 0.0, 70.0, None] for i in range(4)]})
f = c.get(f"/rides/{few}").json()
assert f["alt_m"] == 70.0 and f["alt_max_m"] is None   # fewer than 5 readings: no highest yet
nalt = uuid.uuid4()
c.post(f"/rides/{nalt}/points", json={"points": [[9_700_000 + i * 1000, i * 5 / 111195, 0.0, None, None] for i in range(6)]})
assert c.get(f"/rides/{nalt}").json()["alt_m"] is None   # the phone sent no altitude

# ---- an older database with climb in the rides table is upgraded and keeps its rows
old2 = tempfile.mktemp()
db = sqlite3.connect(old2)
db.execute("create table points(ride_id text, ts integer, lat real, lng real, alt real, primary key(ride_id, ts))")
db.execute("create table rides(ride_id text primary key, started_ms integer, distance_m real, moving_s real, elapsed_s real, avg_mps real, max_mps real, gain_m real, n_points integer, path text)")
db.execute("insert into rides values ('old', 1, 5.0, 1.0, 1.0, 1.0, 1.0, 42.0, 3, '[]')")
db.commit(); db.close()
subprocess.run([sys.executable, "-c", "import main"], check=True, env={**os.environ, "RIDES_DB": old2}, capture_output=True)
rc = [r[1] for r in sqlite3.connect(old2).execute("pragma table_info(rides)")]
assert "alt_max_m" in rc and "gain_m" not in rc
assert sqlite3.connect(old2).execute("select distance_m from rides where ride_id='old'").fetchone()[0] == 5.0
print("ok")
