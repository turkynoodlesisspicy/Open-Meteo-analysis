#!/usr/bin/env python
"""FastAPI backend for air-quality history, metrics and forecasting APIs."""

from __future__ import annotations

import json
import logging
from datetime import date, datetime, timedelta
from pathlib import Path
from threading import Lock
from typing import Any, Dict, List, Optional
from zoneinfo import ZoneInfo

import joblib
import pandas as pd
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware

BASE_DIR = Path(__file__).resolve().parent
DATA_FILE = BASE_DIR / "air_quality_daily.csv"
MODEL_DIR_CANDIDATES = [BASE_DIR / "model_outputs", BASE_DIR / "model_compare_outputs"]
SHANGHAI_TZ = ZoneInfo("Asia/Shanghai")
HISTORY_UPDATE_LOCK = Lock()
HISTORY_MERGE_COLUMNS = ["city", "date", "AQI", "PM2.5", "PM10"]

logger = logging.getLogger("atmosphereforcast.app")


app = FastAPI(title="Atmosphere Forecast API", version="1.0.0")

# Development-friendly CORS setup for Vue/React frontend integration.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _resolve_latest_file(filename: str) -> Path:
    candidates: List[Path] = []
    for model_dir in MODEL_DIR_CANDIDATES:
        file_path = model_dir / filename
        if file_path.exists():
            candidates.append(file_path)
    if not candidates:
        raise FileNotFoundError(f"Cannot find artifact file: {filename}")
    return sorted(candidates, key=lambda p: p.stat().st_mtime, reverse=True)[0]


def _today_in_shanghai() -> date:
    return datetime.now(tz=SHANGHAI_TZ).date()


def _detect_time_column(df: pd.DataFrame) -> str:
    if "date" in df.columns:
        return "date"
    if "datetime" in df.columns:
        return "datetime"
    raise ValueError("History data must contain either 'date' or 'datetime' column")


def _normalize_history_for_merge(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty:
        return pd.DataFrame(columns=HISTORY_MERGE_COLUMNS)

    time_col = _detect_time_column(df)
    work = df.copy()
    work[time_col] = pd.to_datetime(work[time_col], errors="coerce")
    work["date"] = work[time_col].dt.date

    work["AQI"] = pd.to_numeric(work["AQI"], errors="coerce")
    work["PM2.5"] = pd.to_numeric(work["PM2.5"], errors="coerce")
    work["PM10"] = pd.to_numeric(work["PM10"], errors="coerce")

    normalized = (
        work[HISTORY_MERGE_COLUMNS]
        .dropna(subset=HISTORY_MERGE_COLUMNS)
        .sort_values(["city", "date"])
        .reset_index(drop=True)
    )
    return normalized


def _read_history_for_merge() -> pd.DataFrame:
    if not DATA_FILE.exists():
        return pd.DataFrame(columns=HISTORY_MERGE_COLUMNS)
    raw = pd.read_csv(DATA_FILE)
    required = {"city", "AQI", "PM2.5", "PM10"}
    missing = required - set(raw.columns)
    if missing:
        raise ValueError(f"History data missing required columns: {sorted(missing)}")
    return _normalize_history_for_merge(raw)


def _latest_history_date(local_df: pd.DataFrame) -> Optional[date]:
    if local_df.empty:
        return None
    return max(local_df["date"])


def _fetch_missing_daily_data(start_date: date, end_date: date) -> pd.DataFrame:
    if start_date > end_date:
        return pd.DataFrame(columns=HISTORY_MERGE_COLUMNS)

    # Lazy import avoids hard-coupling at app startup and keeps this path optional.
    from data_fetcher import (
        CITY_COORDS,
        DEFAULT_TIMEZONE,
        aggregate_daily,
        build_session,
        clean_missing_values,
        fetch_city_history,
    )

    session = build_session()
    frames: List[pd.DataFrame] = []
    for city_name, (latitude, longitude) in CITY_COORDS.items():
        city_frame = fetch_city_history(
            session=session,
            city_name=city_name,
            latitude=latitude,
            longitude=longitude,
            start_date=start_date,
            end_date=end_date,
            timezone=DEFAULT_TIMEZONE,
        )
        frames.append(city_frame)

    if not frames:
        return pd.DataFrame(columns=HISTORY_MERGE_COLUMNS)

    raw = pd.concat(frames, ignore_index=True)
    cleaned = clean_missing_values(raw)
    daily = aggregate_daily(cleaned)
    return _normalize_history_for_merge(daily)


def _save_merged_history(existing_df: pd.DataFrame, incoming_df: pd.DataFrame) -> int:
    merged = pd.concat([existing_df, incoming_df], ignore_index=True)
    merged["date"] = pd.to_datetime(merged["date"], errors="coerce").dt.date
    merged = (
        merged.dropna(subset=["city", "date", "AQI", "PM2.5", "PM10"])
        .sort_values(["city", "date"])
        .drop_duplicates(subset=["city", "date"], keep="last")
        .reset_index(drop=True)
    )
    merged.to_csv(DATA_FILE, index=False, encoding="utf-8-sig")
    return len(merged)


def ensure_history_data_up_to_date() -> Dict[str, Any]:
    status: Dict[str, Any] = {
        "triggered": False,
        "updated": False,
        "from": None,
        "to": None,
        "latest_local_date": None,
        "error": None,
    }

    with HISTORY_UPDATE_LOCK:
        local_df = _read_history_for_merge()
        latest_local = _latest_history_date(local_df)
        status["latest_local_date"] = latest_local.isoformat() if latest_local else None

        yesterday = _today_in_shanghai() - timedelta(days=1)
        if latest_local is not None and latest_local >= yesterday:
            return status

        fetch_start = latest_local + timedelta(days=1) if latest_local else (yesterday - timedelta(days=30))
        if fetch_start > yesterday:
            return status

        status["triggered"] = True
        status["from"] = fetch_start.isoformat()
        status["to"] = yesterday.isoformat()

        try:
            incoming_df = _fetch_missing_daily_data(fetch_start, yesterday)
            if incoming_df.empty:
                return status

            full_rows = _save_merged_history(local_df, incoming_df)
            status["updated"] = True
            status["added_rows"] = int(len(incoming_df))
            status["full_rows"] = int(full_rows)
        except Exception as exc:  # noqa: BLE001 - graceful fallback is required for API stability.
            status["error"] = str(exc)
            logger.exception("Auto-update failed for /api/history, fallback to local CSV.")

    return status


def load_history_df() -> pd.DataFrame:
    if not DATA_FILE.exists():
        raise FileNotFoundError(f"History data file not found: {DATA_FILE}")
    df = pd.read_csv(DATA_FILE)
    required = {"city", "AQI", "PM2.5", "PM10"}
    missing = required - set(df.columns)
    if missing:
        raise ValueError(f"History data missing required columns: {sorted(missing)}")

    time_col = "date" if "date" in df.columns else "datetime" if "datetime" in df.columns else None
    if not time_col:
        raise ValueError("History data must contain either 'date' or 'datetime' column")

    df[time_col] = pd.to_datetime(df[time_col], errors="coerce")
    df = df.dropna(subset=["city", time_col]).sort_values(["city", time_col]).reset_index(drop=True)
    df["AQI"] = pd.to_numeric(df["AQI"], errors="coerce")
    df["PM2.5"] = pd.to_numeric(df["PM2.5"], errors="coerce")
    df["PM10"] = pd.to_numeric(df["PM10"], errors="coerce")
    df = df.dropna(subset=["AQI", "PM2.5", "PM10"])
    df["_time_col"] = time_col
    return df


def load_model_comparison() -> List[Dict[str, Any]]:
    comparison_file = _resolve_latest_file("model_comparison.json")
    with comparison_file.open("r", encoding="utf-8") as f:
        payload = json.load(f)
    if not isinstance(payload, list) or not payload:
        raise ValueError("model_comparison.json is empty or invalid")
    return payload


def _select_model(metrics_rows: List[Dict[str, Any]], model_name: str) -> Dict[str, Any]:
    if model_name == "auto":
        sorted_rows = sorted(metrics_rows, key=lambda row: float(row.get("RMSE", row.get("rmse", 1e18))))
        return sorted_rows[0]

    for row in metrics_rows:
        if str(row.get("model")) == model_name:
            return row
    raise HTTPException(status_code=404, detail=f"Model '{model_name}' not found in model_comparison.json")


def _city_df(df: pd.DataFrame, city: str) -> pd.DataFrame:
    filtered = df[df["city"] == city].copy()
    if filtered.empty:
        available = sorted(df["city"].unique().tolist())
        raise HTTPException(status_code=404, detail={"message": f"City '{city}' not found", "available_cities": available})
    return filtered


def _build_feature_row(aqi_hist: List[float], pm25_hist: List[float], pm10_hist: List[float], lags: int) -> pd.DataFrame:
    if len(aqi_hist) < lags + 1 or len(pm25_hist) < lags + 1 or len(pm10_hist) < lags + 1:
        raise ValueError("Insufficient history length to build feature row")

    row: Dict[str, float] = {
        "AQI": float(aqi_hist[-1]),
        "PM2.5": float(pm25_hist[-1]),
        "PM10": float(pm10_hist[-1]),
    }
    for i in range(1, lags + 1):
        row[f"AQI_lag{i}"] = float(aqi_hist[-1 - i])
        row[f"PM2.5_lag{i}"] = float(pm25_hist[-1 - i])
        row[f"PM10_lag{i}"] = float(pm10_hist[-1 - i])
    return pd.DataFrame([row])


def _safe_float(value: Any) -> float:
    return float(value) if value is not None else float("nan")


def predict_future(city_frame: pd.DataFrame, selected_model: Dict[str, Any], days: int) -> List[Dict[str, Any]]:
    if days < 1:
        raise HTTPException(status_code=400, detail="days must be >= 1")

    model_name = str(selected_model.get("model"))
    lags = int(selected_model.get("lags", 7) or 7)
    time_col = str(city_frame["_time_col"].iloc[0])
    city_frame = city_frame.sort_values(time_col).reset_index(drop=True)

    aqi_hist = city_frame["AQI"].tolist()
    pm25_hist = city_frame["PM2.5"].tolist()
    pm10_hist = city_frame["PM10"].tolist()

    if len(aqi_hist) < lags + 1:
        raise HTTPException(
            status_code=400,
            detail=f"Not enough records for city to predict with lags={lags}; need at least {lags + 1}",
        )

    last_date = city_frame[time_col].iloc[-1].date()

    ratio_window = min(30, len(city_frame))
    recent = city_frame.tail(ratio_window)
    valid = recent[recent["AQI"] > 0]
    if valid.empty:
        pm25_ratio = 0.45
        pm10_ratio = 0.65
    else:
        pm25_ratio = max(0.05, min(2.0, float((valid["PM2.5"] / valid["AQI"]).mean())))
        pm10_ratio = max(0.05, min(3.0, float((valid["PM10"] / valid["AQI"]).mean())))

    predictions: List[Dict[str, Any]] = []

    if model_name == "moving_average":
        ma_window = int(selected_model.get("ma_window") or selected_model.get("lags") or 7)
        ma_window = max(1, ma_window)
        for step in range(1, days + 1):
            next_date = last_date + timedelta(days=step)
            next_aqi = float(pd.Series(aqi_hist[-ma_window:]).mean())
            next_pm25 = max(0.0, next_aqi * pm25_ratio)
            next_pm10 = max(0.0, next_aqi * pm10_ratio)

            aqi_hist.append(next_aqi)
            pm25_hist.append(next_pm25)
            pm10_hist.append(next_pm10)

            predictions.append(
                {
                    "date": next_date.isoformat(),
                    "AQI": round(next_aqi, 4),
                    "PM2.5": round(next_pm25, 4),
                    "PM10": round(next_pm10, 4),
                }
            )
        return predictions

    model_file_map = {
        "linear_regression": "linear_regression_model.pkl",
        "decision_tree": "decision_tree_model.pkl",
    }
    if model_name not in model_file_map:
        raise HTTPException(status_code=400, detail=f"Unsupported prediction model: {model_name}")

    model_file = _resolve_latest_file(model_file_map[model_name])
    model = joblib.load(model_file)

    for step in range(1, days + 1):
        next_date = last_date + timedelta(days=step)
        feature_row = _build_feature_row(aqi_hist, pm25_hist, pm10_hist, lags)
        next_aqi = float(model.predict(feature_row)[0])
        next_aqi = max(0.0, next_aqi)

        next_pm25 = max(0.0, next_aqi * pm25_ratio)
        next_pm10 = max(0.0, next_aqi * pm10_ratio)

        aqi_hist.append(next_aqi)
        pm25_hist.append(next_pm25)
        pm10_hist.append(next_pm10)

        predictions.append(
            {
                "date": next_date.isoformat(),
                "AQI": round(next_aqi, 4),
                "PM2.5": round(next_pm25, 4),
                "PM10": round(next_pm10, 4),
            }
        )

    return predictions


@app.get("/")
def health() -> Dict[str, str]:
    return {"status": "ok", "service": "atmosphere-forecast-api"}


@app.get("/api/history")
def api_history(
    city: Optional[str] = Query(default=None, description="城市名，例如 北京市"),
    start_date: Optional[date] = Query(default=None, description="开始日期 YYYY-MM-DD"),
    end_date: Optional[date] = Query(default=None, description="结束日期 YYYY-MM-DD"),
    limit: int = Query(default=1000, ge=1, le=20000, description="最大返回条数"),
) -> Dict[str, Any]:
    update_status: Dict[str, Any] = {}
    try:
        update_status = ensure_history_data_up_to_date()
        df = load_history_df()
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    time_col = str(df["_time_col"].iloc[0])
    filtered = df.copy()

    if city:
        filtered = filtered[filtered["city"] == city]

    if start_date:
        filtered = filtered[filtered[time_col] >= pd.to_datetime(start_date)]
    if end_date:
        filtered = filtered[filtered[time_col] <= pd.to_datetime(end_date)]

    filtered = filtered.sort_values(time_col).tail(limit)

    records: List[Dict[str, Any]] = []
    for _, row in filtered.iterrows():
        records.append(
            {
                "city": row["city"],
                "date": row[time_col].date().isoformat(),
                "AQI": float(row["AQI"]),
                "PM2.5": float(row["PM2.5"]),
                "PM10": float(row["PM10"]),
            }
        )

    return {
        "count": len(records),
        "city": city,
        "start_date": start_date.isoformat() if start_date else None,
        "end_date": end_date.isoformat() if end_date else None,
        "auto_update": update_status,
        "data": records,
    }


@app.get("/api/metrics")
def api_metrics() -> Dict[str, Any]:
    try:
        rows = load_model_comparison()
    except (FileNotFoundError, ValueError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    normalized: List[Dict[str, Any]] = []
    for row in rows:
        normalized.append(
            {
                "model": row.get("model"),
                "MAE": row.get("MAE", row.get("mae")),
                "RMSE": row.get("RMSE", row.get("rmse")),
                "R2": row.get("R2", row.get("r2")),
                "extra": {
                    "scaler": row.get("scaler"),
                    "lags": row.get("lags"),
                    "horizon": row.get("horizon"),
                    "best_max_depth": row.get("best_max_depth"),
                    "best_min_samples_split": row.get("best_min_samples_split"),
                    "best_min_samples_leaf": row.get("best_min_samples_leaf"),
                    "best_val_rmse": row.get("best_val_rmse"),
                    "ma_window": row.get("ma_window"),
                },
            }
        )

    return {"count": len(normalized), "models": normalized}


@app.get("/api/predict")
def api_predict(
    city: str = Query(..., description="城市名，例如 北京市"),
    days: int = Query(default=7, ge=1, le=30, description="预测未来天数"),
    model: str = Query(default="auto", description="auto|moving_average|linear_regression|decision_tree"),
) -> Dict[str, Any]:
    try:
        history_df = load_history_df()
        metrics_rows = load_model_comparison()
    except (FileNotFoundError, ValueError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    city_frame = _city_df(history_df, city)
    selected = _select_model(metrics_rows, model)

    try:
        preds = predict_future(city_frame, selected, days)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    time_col = str(city_frame["_time_col"].iloc[0])
    last_date = city_frame[time_col].max().date().isoformat()

    return {
        "city": city,
        "model": selected.get("model"),
        "days": days,
        "last_observed_date": last_date,
        "metrics": {
            "MAE": selected.get("MAE", selected.get("mae")),
            "RMSE": selected.get("RMSE", selected.get("rmse")),
            "R2": selected.get("R2", selected.get("r2")),
        },
        "predictions": preds,
    }


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app:app", host="0.0.0.0", port=8000, reload=True)
