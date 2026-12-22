import os, tempfile, uuid
os.environ["RIDES_DB"] = tempfile.mkdtemp()
KEY = "k" * 24
os.environ["RIDE_KEY"] = KEY
from fastapi.testclient import TestClient
from main import app

c = TestClient(app, headers={"x-key": KEY})
rid = uuid.uuid4()
# 60 s due north at 5 m/s (1 deg lat = 111195 m), 1 point/s, plus one GPS spike
pts = [[1_000_000 + i * 1000, i * 5 / 111195, 0.0, 10.0] for i in range(61)]
pts.insert(30, [1_030_500, 50.0, 50.0, 10.0])
assert c.post(f"/rides/{rid}/points", json={"points": pts}).status_code == 202
assert c.post(f"/rides/{rid}/points", json={"points": pts}).status_code == 202  # retry: no duplicates
s = c.get(f"/rides/{rid}").json()
assert abs(s["distance_m"] - 300) < 3, s["distance_m"]
assert abs(s["avg_mps"] - 5) < 0.1 and len(s["path"]) == 61  # spike dropped, no dupes
assert s["gain_m"] == 0
# standing still adds no distance
rid2 = uuid.uuid4()
still = [[i * 1000, 1e-6 * (i % 2), 0.0, None] for i in range(30)]
c.post(f"/rides/{rid2}/points", json={"points": still})
assert c.get(f"/rides/{rid2}").json()["distance_m"] == 0
assert c.post(f"/rides/{rid}/points", json={"points": [[1, 99.0, 0.0, None]]}).status_code == 422
assert c.get(f"/rides/{uuid.uuid4()}").status_code == 404
assert TestClient(app).get(f"/rides/{rid}").status_code == 422  # no key header
assert TestClient(app, headers={"x-key": "bad"}).get(f"/rides/{rid}").status_code == 401
pre = TestClient(app).options(f"/rides/{rid}/points", headers={"Origin": "https://localhost", "Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "x-key,content-type"})
assert pre.status_code == 200 and pre.headers["access-control-allow-origin"] == "*"
assert c.get(f"/rides/{rid}", headers={"accept-encoding": "gzip"}).headers.get("content-encoding") == "gzip"
print("ok")
