# OneWay <sup>`Ver-0.2.0 Beta`</sup>

A personal bike-ride tracker. An Android app records GPS in the background, shows live speed and distance, and uploads the ride to your own small server, which keeps a history.

```
Phone (Capacitor app, www/index.html)         Your PC
  GPS -> live stats, map, local copy   --->   FastAPI + SQLite (main.py)
  uploads every 30 s over HTTPS               reached through Tailscale Funnel
```

## What you need

- Python 3.10 or newer (tested on 3.12)
- Node.js, Android Studio (use its bundled JDK 21 as the Gradle JDK), an Android phone
- A free Tailscale account (gives the server a fixed HTTPS address) or a domain
- Windows, for `run.bat` (the server itself runs anywhere)

## Setup

### 1. Server

```
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

Create `.env` next to `main.py`. One line, no spaces around `=`, no quotes, at least 24 characters:

```
RIDE_KEY=your-long-random-key
```

Make a key with `python -c "import secrets; print(secrets.token_urlsafe(32))"`. The server refuses to start with a shorter key.

Start it by double-clicking `run.bat`. It listens on `127.0.0.1:8000` only.
if double-clicking doesn't work run `cmd //c run.bat`

### 2. Public address (once)

```
tailscale funnel --bg 8000
tailscale funnel status
```

for quick testing

```
tailscale funnel 8000
```

`status` prints your fixed URL, like `https://<pc-name>.<tailnet>.ts.net`. Funnel keeps running in the background. Open that URL in a browser to check it.

### 3. Android app

1. In `www/index.html`, set `API` to your Funnel URL (no trailing slash, no port).
2. In `capacitor.config.json`, set your own `appId`. Pick it before you share the app, because changing it later makes Android treat it as a different app.
3. Install and create the Android project:
   ```
   npm install @capacitor/core@8 @capacitor/cli@8 @capacitor/android@8 @capacitor-community/background-geolocation@1
   npx cap add android
   ```
4. Replace `android/app/src/main/AndroidManifest.xml` with the one in this repo. It adds the location permissions and the background service.
5. Sync and run:
   ```
   npx cap sync android
   npx cap open android
   ```
   In Android Studio, press Run with the phone attached (USB debugging on).

After any change in `www/` or `capacitor.config.json`, run `npx cap sync android` and press Run again.

## Using it

1. Run `run.bat` on the PC.
2. Open the app and tap **Start**. Allow location "all the time" and notifications. The first upload asks for the server key once.
3. Ride. The app shows current speed, distance, moving time, average, max, and climb, and draws the path. The coloured dot is GPS accuracy: green 10 m or better, amber up to 20 m, red worse. The grey line under it shows raw GPS numbers.
4. Tap **Stop**. Every Start is a new ride.

**Resend all** sends every ride saved on the phone to the server again. Use it after the server lost data. Run it when no ride is recording. The server ignores points it already has.

## Server API

All routes need the header `X-Key: <RIDE_KEY>`.

| Route                     | What it does                                                                                                              |
| ------------------------- | ------------------------------------------------------------------------------------------------------------------------- |
| `POST /rides/{id}/points` | Add up to 1000 points. A point is `[timestamp_ms, lat, lng, altitude_m or null, speed_mps or null]`. Repeats are ignored. |
| `GET /rides/{id}`         | Stats and path for one ride.                                                                                              |
| `GET /rides`              | List of finished rides, newest first.                                                                                     |
| `POST /archive?hours=24`  | Summarize rides idle for that long and delete their raw points.                                                           |
| `GET /`                   | The web version of the page.                                                                                              |

## Data

- `points`: raw GPS points of rides still being recorded.
- `rides`: one summary row per finished ride (distance, times, speeds, climb, and a path thinned to about 500 points).
- A ride with no new point for 24 hours (`ARCHIVE_AFTER_S` in `main.py`) is summarized and its points are deleted. This runs at server start and at most every 10 minutes during uploads. The database file shrinks afterwards.
- Flush everything now: `curl -X POST "http://127.0.0.1:8000/archive?hours=0" -H "X-Key: <key>"`. Do not do this while recording.
- The phone also keeps every point in its own storage. Uninstalling the app erases it.

## How the numbers are worked out

- A point worse than 20 m accuracy is ignored by the app.
- A jump faster than 30 m/s from the last point is treated as a GPS spike and dropped.
- Distance and moving time count only while moving: the phone's own speed is 1.5 km/h or more (or, if the phone sends no speed, the speed between points).
- Elevation(alt) is the middle value of the last 5 GPS altitudes, and high(altMax) is the highest of those. GPS altitude is noisy and may sit a constant offset from sea level, so treat it as rough.
- The live numbers on the phone (`addPoint` in `index.html`) mirror `stats()` in `main.py`. Change one, change the other.

## Tests

```
python test_main.py
```

It prints `ok` when everything passes.

## Limits

- One shared key and one database. There are no user accounts, so give the key only to people you trust.
- The PC must be on and `run.bat` running while you ride. Uploads wait in the phone's buffer if the server is down.
- The browser version needs the screen on. Only the Android app tracks with the screen off.
- Archiving uses the phone's clock. A clock a day off archives at the wrong time.

## Files

```
main.py                 server
test_main.py            server tests
run.bat                 starts the server (reads .env)
requirements.txt        Python dependencies
capacitor.config.json   app settings (native HTTP on, legacy bridge on)
www/index.html          the app page (also the web version)
android/                generated by Capacitor; the manifest is the part you edit
```
