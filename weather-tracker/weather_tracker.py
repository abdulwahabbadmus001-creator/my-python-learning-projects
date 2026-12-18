import argparse
import sqlite3
from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd
import requests

GEOCODING_URL = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
DEFAULT_DB = "weather.db"

MAJOR_GLOBAL_CITIES = [
    "Lagos", "London", "New York", "Tokyo", "Ankara", "Cairo",
    "Nairobi", "Paris", "Dubai", "Sydney", "São Paulo", "Mumbai",
]

def connect_db(db_path: str = DEFAULT_DB) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path)
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS observations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            city TEXT NOT NULL,
            country TEXT DEFAULT '',
            latitude REAL NOT NULL,
            longitude REAL NOT NULL,
            observed_at TEXT NOT NULL,
            temperature_c REAL,
            humidity_pct REAL,
            wind_speed_kmh REAL,
            fetched_at TEXT DEFAULT CURRENT_TIMESTAMP,
            UNIQUE (city, observed_at)
        );
        """
    )
    cols = [row[1] for row in conn.execute("PRAGMA table_info(observations)")]
    if "country" not in cols:
        conn.execute("ALTER TABLE observations ADD COLUMN country TEXT DEFAULT ''")
    conn.commit()
    return conn

def geocode_city(city_query: str) -> dict:
    r = requests.get(GEOCODING_URL, params={"name": city_query, "count": 1, "language": "en", "format": "json"}, timeout=15)
    r.raise_for_status()
    results = r.json().get("results")
    if not results:
        raise ValueError(f"Could not find location '{city_query}'.")
    top = results[0]
    return {
        "city": top["name"],
        "country": top.get("country", ""),
        "latitude": top["latitude"],
        "longitude": top["longitude"],
        "timezone": top.get("timezone", "auto"),
    }

def fetch_weather(lat: float, lon: float, timezone: str = "auto") -> dict:
    params = {
        "latitude": lat,
        "longitude": lon,
        "current": "temperature_2m,relative_humidity_2m,wind_speed_10m",
        "hourly": "temperature_2m,relative_humidity_2m",
        "past_days": 2,
        "forecast_days": 1,
        "timezone": timezone,
    }
    r = requests.get(FORECAST_URL, params=params, timeout=20)
    r.raise_for_status()
    return r.json()

def store_observations(conn: sqlite3.Connection, loc: dict, payload: dict) -> None:
    hourly = payload.get("hourly", {})
    for ts, temp, hum in zip(hourly.get("time", []), hourly.get("temperature_2m", []), hourly.get("relative_humidity_2m", [])):
        conn.execute(
            """
            INSERT OR IGNORE INTO observations
                (city, country, latitude, longitude, observed_at, temperature_c, humidity_pct, wind_speed_kmh)
            VALUES (?, ?, ?, ?, ?, ?, ?, NULL)
            """,
            (loc["city"], loc["country"], loc["latitude"], loc["longitude"], ts, temp, hum),
        )
    current = payload.get("current")
    if current and current.get("time"):
        conn.execute(
            """
            INSERT INTO observations
                (city, country, latitude, longitude, observed_at, temperature_c, humidity_pct, wind_speed_kmh)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(city, observed_at) DO UPDATE SET
                temperature_c = COALESCE(excluded.temperature_c, observations.temperature_c),
                humidity_pct = COALESCE(excluded.humidity_pct, observations.humidity_pct),
                wind_speed_kmh = COALESCE(excluded.wind_speed_kmh, observations.wind_speed_kmh)
            """,
            (
                loc["city"], loc["country"], loc["latitude"], loc["longitude"],
                current["time"], current.get("temperature_2m"),
                current.get("relative_humidity_2m"), current.get("wind_speed_10m"),
            ),
        )
    conn.commit()

def plot_metric(conn: sqlite3.Connection, locations: list[dict], column: str, ylabel: str, title: str, out_path: Path) -> None:
    fig, ax = plt.subplots(figsize=(11, 5.5))
    plotted = 0
    for loc in locations:
        df = pd.read_sql_query(
            f"SELECT observed_at, {column} FROM observations WHERE city = ? ORDER BY observed_at ASC",
            conn, params=(loc["city"],),
        )
        if df.empty:
            continue
        label = f"{loc['city']}, {loc['country']}" if loc["country"] else loc["city"]
        ax.plot(pd.to_datetime(df["observed_at"], utc=True), df[column], linewidth=1.6, label=label)
        plotted += 1
    if plotted == 0:
        plt.close(fig)
        return
    ax.set_title(title)
    ax.set_xlabel("Time (UTC)")
    ax.set_ylabel(ylabel)
    ax.legend(loc="center left", bbox_to_anchor=(1, 0.5), fontsize="small")
    ax.grid(True, linestyle="--", alpha=0.4)
    fig.autofmt_xdate()
    fig.tight_layout()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=200, bbox_inches="tight")
    plt.close(fig)

def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--cities", nargs="+", default=None)
    parser.add_argument("--db", default=DEFAULT_DB)
    parser.add_argument("--out-dir", default="outputs")
    args = parser.parse_args()

    cities = MAJOR_GLOBAL_CITIES if not args.cities else [c.strip() for item in args.cities for c in item.split(",") if c.strip()]
    prefix = "global" if not args.cities else "_".join(c.lower().replace(" ", "_") for c in cities[:3])

    conn = connect_db(args.db)
    locations, rows = [], []
    try:
        for q in cities:
            try:
                loc = geocode_city(q)
                payload = fetch_weather(loc["latitude"], loc["longitude"], loc["timezone"])
                store_observations(conn, loc, payload)
                locations.append(loc)
                cur = payload.get("current", {})
                rows.append((f"{loc['city']}, {loc['country']}", cur.get("temperature_2m"), cur.get("relative_humidity_2m"), cur.get("wind_speed_10m"), cur.get("time", "")))
            except Exception as e:
                print(f"[Skipped] {q}: {e}")
        print("\nCity                       Temp(C)  Hum(%)  Wind(km/h)  Local Time")
        print("-" * 72)
        for label, t, h, w, ts in rows:
            print(f"{label[:26]:<26} {str(t):>7}  {str(h):>6}  {str(w):>10}  {ts}")
        out_dir = Path(args.out_dir)
        plot_metric(conn, locations, "temperature_c", "Temperature (°C)", "Global Temperature Trend (UTC)", out_dir / f"{prefix}_temperature.png")
        plot_metric(conn, locations, "humidity_pct", "Humidity (%)", "Global Humidity Trend (UTC)", out_dir / f"{prefix}_humidity.png")
        print(f"\nSaved: {out_dir / f'{prefix}_temperature.png'} and {out_dir / f'{prefix}_humidity.png'}")
    finally:
        conn.close()

if __name__ == "__main__":
    main()
