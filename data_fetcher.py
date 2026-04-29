#!/usr/bin/env python
"""Fetch historical air-quality data for Chinese cities and save to CSV."""

from __future__ import annotations

import argparse
from datetime import date, datetime, timedelta
from typing import Dict, Iterable, List, Tuple

import pandas as pd
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

API_URL = "https://air-quality-api.open-meteo.com/v1/air-quality"
DEFAULT_TIMEZONE = "Asia/Shanghai"

# Chinese city names are represented with Unicode escapes to keep source ASCII-safe.
CITY_COORDS: Dict[str, Tuple[float, float]] = {
    "\u957f\u6625\u5e02": (43.8171, 125.3235),
    "\u5317\u4eac\u5e02": (39.9042, 116.4074),
    "\u4e0a\u6d77\u5e02": (31.2304, 121.4737),
    "\u6210\u90fd\u5e02": (30.5728, 104.0668),
    "\u6606\u660e\u5e02": (25.0389, 102.7183),
    "\u897f\u5b81\u5e02": (36.6171, 101.7782),
}


def build_session() -> requests.Session:
    """Create a requests session with retries for transient failures."""
    retry = Retry(
        total=5,
        connect=5,
        read=5,
        backoff_factor=0.8,
        status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=("GET",),
    )
    adapter = HTTPAdapter(max_retries=retry)
    session = requests.Session()
    session.mount("https://", adapter)
    session.mount("http://", adapter)
    session.headers.update({"User-Agent": "atmosphereforcast-data-fetcher/1.0"})
    return session


def parse_date(value: str) -> date:
    """Parse YYYY-MM-DD string to date."""
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"Invalid date '{value}', expected YYYY-MM-DD") from exc


def fetch_city_history(
    session: requests.Session,
    city_name: str,
    latitude: float,
    longitude: float,
    start_date: date,
    end_date: date,
    timezone: str = DEFAULT_TIMEZONE,
) -> pd.DataFrame:
    """Fetch hourly AQI/PM2.5/PM10 data for one city."""
    params = {
        "latitude": latitude,
        "longitude": longitude,
        "hourly": "us_aqi,pm2_5,pm10",
        "start_date": start_date.isoformat(),
        "end_date": end_date.isoformat(),
        "timezone": timezone,
    }
    response = session.get(API_URL, params=params, timeout=45)
    response.raise_for_status()

    payload = response.json()
    hourly = payload.get("hourly", {})
    required_fields = ["time", "us_aqi", "pm2_5", "pm10"]
    missing_fields = [field for field in required_fields if field not in hourly]
    if missing_fields:
        raise RuntimeError(
            f"City '{city_name}' missing expected fields from API response: {missing_fields}"
        )

    frame = pd.DataFrame(
        {
            "city": city_name,
            "datetime": pd.to_datetime(hourly["time"], errors="coerce"),
            "AQI": pd.to_numeric(hourly["us_aqi"], errors="coerce"),
            "PM2.5": pd.to_numeric(hourly["pm2_5"], errors="coerce"),
            "PM10": pd.to_numeric(hourly["pm10"], errors="coerce"),
        }
    )
    return frame


def clean_missing_values(frame: pd.DataFrame) -> pd.DataFrame:
    """Apply initial missing-value handling city by city."""
    if frame.empty:
        return frame

    cleaned = frame.copy()
    cleaned = cleaned.sort_values(["city", "datetime"]).reset_index(drop=True)

    metrics = ["AQI", "PM2.5", "PM10"]
    for metric in metrics:
        cleaned[metric] = cleaned.groupby("city", group_keys=False)[metric].transform(
            lambda series: series.interpolate(method="linear", limit_direction="both")
        )
        cleaned[metric] = cleaned.groupby("city", group_keys=False)[metric].transform(
            lambda series: series.ffill().bfill()
        )
    return cleaned


def aggregate_daily(frame: pd.DataFrame) -> pd.DataFrame:
    """Aggregate hourly data into daily averages by city."""
    if frame.empty:
        return frame

    daily = frame.copy()
    daily["date"] = pd.to_datetime(daily["datetime"], errors="coerce").dt.date
    daily = (
        daily.groupby(["city", "date"], as_index=False)[["AQI", "PM2.5", "PM10"]]
        .mean()
        .sort_values(["city", "date"])
        .reset_index(drop=True)
    )
    return daily


def parse_city_list(raw: str) -> List[str]:
    items = [item.strip() for item in raw.split(",") if item.strip()]
    if not items:
        raise argparse.ArgumentTypeError("City list cannot be empty.")
    return items


def iter_city_coords(cities: Iterable[str]) -> List[Tuple[str, float, float]]:
    pairs = []
    for city in cities:
        if city not in CITY_COORDS:
            available = ", ".join(CITY_COORDS.keys())
            raise ValueError(f"Unsupported city '{city}'. Supported cities: {available}")
        latitude, longitude = CITY_COORDS[city]
        pairs.append((city, latitude, longitude))
    return pairs


def build_arg_parser() -> argparse.ArgumentParser:
    default_end = date.today() - timedelta(days=1)
    default_start = default_end - timedelta(days=30)
    default_cities = ",".join(CITY_COORDS.keys())

    parser = argparse.ArgumentParser(
        description="Fetch historical AQI/PM2.5/PM10 data and save as CSV."
    )
    parser.add_argument(
        "--start-date",
        type=parse_date,
        default=default_start,
        help=f"Start date in YYYY-MM-DD format (default: {default_start.isoformat()})",
    )
    parser.add_argument(
        "--end-date",
        type=parse_date,
        default=default_end,
        help=f"End date in YYYY-MM-DD format (default: {default_end.isoformat()})",
    )
    parser.add_argument(
        "--cities",
        type=parse_city_list,
        default=parse_city_list(default_cities),
        help=(
            "Comma-separated city list (default: \u957f\u6625\u5e02,\u5317\u4eac\u5e02,\u4e0a\u6d77\u5e02,"
            "\u6210\u90fd\u5e02,\u6606\u660e\u5e02,\u897f\u5b81\u5e02). "
            "Only built-in cities are supported."
        ),
    )
    parser.add_argument(
        "--output",
        type=str,
        default="air_quality_history.csv",
        help="Output CSV file path (default: air_quality_history.csv)",
    )
    parser.add_argument(
        "--daily",
        action="store_true",
        help="Aggregate cleaned hourly data to daily averages by city.",
    )
    return parser


def main() -> None:
    parser = build_arg_parser()
    args = parser.parse_args()

    if args.start_date > args.end_date:
        raise ValueError("--start-date must be <= --end-date")

    city_coords = iter_city_coords(args.cities)
    session = build_session()
    frames: List[pd.DataFrame] = []

    for city_name, latitude, longitude in city_coords:
        print(f"[INFO] Fetching {city_name} ({latitude}, {longitude}) ...")
        city_frame = fetch_city_history(
            session=session,
            city_name=city_name,
            latitude=latitude,
            longitude=longitude,
            start_date=args.start_date,
            end_date=args.end_date,
            timezone=DEFAULT_TIMEZONE,
        )
        frames.append(city_frame)

    raw_data = pd.concat(frames, ignore_index=True)
    missing_before = raw_data[["AQI", "PM2.5", "PM10"]].isna().sum().to_dict()
    print(f"[INFO] Missing values before cleaning: {missing_before}")

    clean_data = clean_missing_values(raw_data)
    missing_after = clean_data[["AQI", "PM2.5", "PM10"]].isna().sum().to_dict()
    print(f"[INFO] Missing values after cleaning: {missing_after}")

    output_data = clean_data
    if args.daily:
        output_data = aggregate_daily(clean_data)
        print(f"[INFO] Daily aggregation enabled. Rows after aggregation: {len(output_data)}")

    output_data.to_csv(args.output, index=False, encoding="utf-8-sig")
    print(f"[DONE] Saved {len(output_data)} rows to {args.output}")


if __name__ == "__main__":
    main()
