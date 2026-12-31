# OneWay vs. Strava: Testing & Benchmark Results

## 1. Test Setup & Environment

- **Test Activity Type: Cycling**
- **Data Source: Mobile Data**
- **Device / OS: Android(OnePlus Node CE 2 Lite)**
- **Date of Test: 29-december-2026**
- **App Version: 0.1.0**

---

## 2. Activity Metrics Comparison (Accuracy)

| Metric                   | Strava Value | OneWay    | Error (%) | Status / Notes       |
| :----------------------- | :----------- | :-------- | :-------- | :------------------- |
| **Total Distance**       | 29.10 km     | 29.18 km  | +0.27     | Satisfactory         |
| **Moving Time**          | 2:53:20      | 2:58:39   | +2.99     | Satisfactory (N1)    |
| **Average Pace / Speed** | 10.1 km/h    | 9.8 km/h  | -2.97     | Satisfactory         |
| **Max Speed**            | 48.2 km/h    | 31.8 km/h | -34.02    | Need improvment (N2) |
| **Elevation Gain**       | 145 m        | 1958 m    | +1250.34  | Broken (N3)          |

- N1: Strva Auto-pause causes time difference, OneWay doesn't send points if v\*3.6 < 1.5 km/h

- N2: GPS spike guard caused the sudden speed rise to be ignored

- N3: Feature dropped, replacing with max elevation,, planing to add current elevation

---

## 3. Calculation & Algorithm Methodology

- **Distance Formula:**
  - _OneWay:_ Haversine formula between consecutive (lat, lng) coordinates.
  - _Strava:_ Haversine + proprietary GPS drift filtering.
- **Auto-Pause / Moving Time Logic:**
  - _OneWay:_ Pauses when speed drops below 1.5 km/h.(Time doesn't)
  - _Strava:_ Dynamic speed threshold based on activity type.
- **Elevation Smoothing:**
  - _OneWay:_ -
  - _Strava:_ Digital Elevation Model (DEM) basemap lookup + barometric altimeter priority.

---

## 4. App Performance & Technical Benchmarks

| Performance Metric                     | Strava          | OneWay         | Notes                                 |
| :------------------------------------- | :-------------- | :------------- | :------------------------------------ |
| **GPX / FIT Upload & Parse Time**      | -               | Test_pending   |                                       |
| **Map Render Time**                    | -               | Test_pendiing  |                                       |
| **Feed API Response Time**             | -               | Test_pnding    |                                       |
| **Battery Drain (Trip duration)**      | 5.12%           | 6.96%          |                                       |
| **Data Usage(foreground, background)** | (78 MB, 181 KB) | (3.9 MB, 4 KB) | attributed to Strva's unrelated usage |

- According to reserch Strva should take about of 6-10 MB for a 3 Hour trip

---

## 5. Feature Parity Checklist

- [x] GPS route polyline rendering
- [ ] Split times calculation
- [ ] Elevation profile chart
- [ ] Social feed, leaderboard, and comments
- [ ] GPX / FIT file export

---

## 6. Key Findings & Next Steps

- **Wins: The performance of the core app is satisfactory**
- **Discrepancies Found: elevation gain was to Janky and GPS spike guard needs improvment**
- **Action Items:**

> **Note:** As Strva does not say much about about how it calculates distance or and thing about that to be exact, the above is just my speculation and may not be reality
