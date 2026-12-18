import argparse
import sqlite3
from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd
import requests

GEOCODING_URL = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
DEFAULT_DB = "weather.db"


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
    """Resolve any city name worldwide to latitude, longitude, and timezone."""
    response = requests.get(
        GEOCODING_URL,
        params={"name": city_query, "count": 1, "language": "en", "format": "json"},
        timeout=15,
    )
    response.raise_for_status()
    results = response.json().get("results")
    if not results:
        raise ValueError(
            f"Could not find location '{city_query}'. Try adding a country name, e.g. 'Paris, France'."
        )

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
    response = requests.get(FORECAST_URL, params=params, timeout=20)
    response.raise_for_status()
    return response.json()


def store_observations(
    conn: sqlite3.Connection, loc: dict, payload: dict
) -> tuple[int, int]:
    inserted = 0
    skipped = 0

    city = loc["city"]
    country = loc["country"]
    lat = loc["latitude"]
    lon = loc["longitude"]

    hourly = payload.get("hourly", {})
    times = hourly.get("time", [])
    temps = hourly.get("temperature_2m", [])
    humidities = hourly.get("relative_humidity_2m", [])

    for ts, temp, hum in zip(times, temps, humidities):
        cursor = conn.execute(
            """
            INSERT OR IGNORE INTO observations
                (city, country, latitude, longitude, observed_at, temperature_c, humidity_pct, wind_speed_kmh)
            VALUES (?, ?, ?, ?, ?, ?, ?, NULL)
            """,
            (city, country, lat, lon, ts, temp, hum),
        )
        if cursor.rowcount > 0:
            inserted += 1
        else:
            skipped += 1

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
                city,
                country,
                lat,
                lon,
                current["time"],
                current.get("temperature_2m"),
                current.get("relative_humidity_2m"),
                current.get("wind_speed_10m"),
            ),
        )

    conn.commit()
    return inserted, skipped


def report_and_plot(
    conn: sqlite3.Connection, city: str, country: str, out_dir: Path
) -> None:
    df = pd.read_sql_query(
        """
        SELECT observed_at, temperature_c, humidity_pct, wind_speed_kmh
        FROM observations
        WHERE city = ?
        ORDER BY observed_at ASC
        """,
        conn,
        params=(city,),
    )
    if df.empty:
        print(f"No observations stored for {city}.")
        return

    df["observed_at"] = pd.to_datetime(df["observed_at"])
    label = f"{city}, {country}" if country else city
    slug = city.lower().replace(" ", "_")

    print(f"\n=== Weather Summary: {label} ({len(df)} rows) ===")
    print(
        f"Temp (°C)    -> min: {df['temperature_c'].min():.1f}, avg: {df['temperature_c'].mean():.1f}, max: {df['temperature_c'].max():.1f}"
    )
    print(
        f"Humidity (%) -> min: {df['humidity_pct'].min():.0f}, avg: {df['humidity_pct'].mean():.0f}, max: {df['humidity_pct'].max():.0f}"
    )

    out_dir.mkdir(parents=True, exist_ok=True)

    fig, ax = plt.subplots(figsize=(9.5, 4.4))
    ax.plot(df["observed_at"], df["temperature_c"], color="#d97706", linewidth=1.8)
    ax.set_title(f"Temperature Trend — {label}")
    ax.set_xlabel("Local Time")
    ax.set_ylabel("Temperature (°C)")
    ax.grid(True, linestyle="--", alpha=0.4)
    fig.autofmt_xdate()
    fig.tight_layout()
    temp_path = out_dir / f"{slug}_temperature.png"
    fig.savefig(temp_path, dpi=200)
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(9.5, 4.4))
    ax.plot(df["observed_at"], df["humidity_pct"], color="#2563eb", linewidth=1.8)
    ax.set_title(f"Relative Humidity Trend — {label}")
    ax.set_xlabel("Local Time")
    ax.set_ylabel("Humidity (%)")
    ax.grid(True, linestyle="--", alpha=0.4)
    fig.autofmt_xdate()
    fig.tight_layout()
    hum_path = out_dir / f"{slug}_humidity.png"
    fig.savefig(hum_path, dpi=200)
    plt.close(fig)

    print(f"Saved charts: {temp_path}, {hum_path}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Global Weather Time-Series Tracker")
    parser.add_argument(
        "--city",
        default=None,
        help="Any city name in the world (e.g. 'Tokyo', 'London', 'Lagos', 'New York')",
    )
    parser.add_argument("--db", default=DEFAULT_DB)
    parser.add_argument("--out-dir", default="outputs")
    args = parser.parse_args()

    city_query = args.city or input("Enter any city in the world: ").strip()
    if not city_query:
        raise SystemExit("City name cannot be empty.")

    loc = geocode_city(city_query)
    print(
        f"Resolved '{city_query}' -> {loc['city']}, {loc['country']} "
        f"({loc['latitude']:.4f}, {loc['longitude']:.4f}, {loc['timezone']})"
    )

    payload = fetch_weather(loc["latitude"], loc["longitude"], loc["timezone"])
    conn = connect_db(args.db)
    try:
        inserted, skipped = store_observations(conn, loc, payload)
        print(f"Stored {inserted} new hourly rows ({skipped} duplicates skipped).")
        report_and_plot(conn, loc["city"], loc["country"], Path(args.out_dir))
    finally:
        conn.close()


if __name__ == "__main__":
    main()
