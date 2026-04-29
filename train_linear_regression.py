#!/usr/bin/env python
"""Clean air-quality data and compare forecasting models.

Models:
- Moving Average baseline
- Linear Regression (with StandardScaler)
- Decision Tree Regressor (with StandardScaler + tuning)
"""

from __future__ import annotations

import argparse
import itertools
import json
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

import joblib
import numpy as np
import pandas as pd
from sklearn.linear_model import LinearRegression
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.tree import DecisionTreeRegressor

METRICS = ["AQI", "PM2.5", "PM10"]


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Clean AQ data and compare moving-average, linear-regression, and decision-tree models."
    )
    parser.add_argument("--input", type=str, default="air_quality_daily.csv", help="Input CSV path")
    parser.add_argument(
        "--target",
        type=str,
        default="AQI",
        choices=METRICS,
        help="Target variable to predict (default: AQI)",
    )
    parser.add_argument(
        "--horizon",
        type=int,
        default=1,
        help="Forecast horizon steps (1 means next timestamp)",
    )
    parser.add_argument(
        "--lags",
        type=int,
        default=7,
        help="Number of lag steps for each metric feature",
    )
    parser.add_argument(
        "--ma-window",
        type=int,
        default=7,
        help="Moving-average window (uses current + lag features; default: 7)",
    )
    parser.add_argument(
        "--test-size",
        type=float,
        default=0.2,
        help="Ratio for chronological test split (default: 0.2)",
    )
    parser.add_argument(
        "--output-dir",
        type=str,
        default="model_outputs",
        help="Directory to save model and evaluation outputs",
    )
    parser.add_argument(
        "--models",
        type=str,
        default="moving_average,linear,tree",
        help="Comma-separated models: moving_average,linear,tree (default: all)",
    )
    parser.add_argument(
        "--random-state",
        type=int,
        default=42,
        help="Random state for decision tree (default: 42)",
    )
    parser.add_argument(
        "--tune-val-size",
        type=float,
        default=0.2,
        help="Validation ratio inside training split for decision-tree tuning (default: 0.2)",
    )
    parser.add_argument(
        "--dt-grid-max-depth",
        type=str,
        default="4,6,8,12,None",
        help="Grid for tree max_depth (comma-separated, supports None)",
    )
    parser.add_argument(
        "--dt-grid-min-samples-split",
        type=str,
        default="2,4,8,12",
        help="Grid for tree min_samples_split",
    )
    parser.add_argument(
        "--dt-grid-min-samples-leaf",
        type=str,
        default="1,2,4,6",
        help="Grid for tree min_samples_leaf",
    )
    return parser


def detect_time_column(df: pd.DataFrame) -> str:
    if "datetime" in df.columns:
        return "datetime"
    if "date" in df.columns:
        return "date"
    raise ValueError("Input data must contain either 'datetime' or 'date' column")


def clean_data(df: pd.DataFrame) -> pd.DataFrame:
    data = df.copy()

    if "city" not in data.columns:
        raise ValueError("Input data must contain 'city' column")

    for metric in METRICS:
        if metric not in data.columns:
            raise ValueError(f"Input data missing required metric column: {metric}")
        data[metric] = pd.to_numeric(data[metric], errors="coerce")

    time_col = detect_time_column(data)
    data[time_col] = pd.to_datetime(data[time_col], errors="coerce")

    data = data.dropna(subset=["city", time_col]).copy()
    data = data.sort_values(["city", time_col]).drop_duplicates(subset=["city", time_col], keep="last")

    # Missing value handling: interpolation + forward/backward fill per city.
    for metric in METRICS:
        data[metric] = data.groupby("city", group_keys=False)[metric].transform(
            lambda s: s.interpolate(method="linear", limit_direction="both")
        )
        data[metric] = data.groupby("city", group_keys=False)[metric].transform(lambda s: s.ffill().bfill())

    # Light outlier clipping by city to stabilize training.
    for metric in METRICS:
        lower = data.groupby("city")[metric].transform(lambda s: s.quantile(0.01))
        upper = data.groupby("city")[metric].transform(lambda s: s.quantile(0.99))
        data[metric] = data[metric].clip(lower=lower, upper=upper)

    return data.reset_index(drop=True)


def build_supervised_dataset(
    data: pd.DataFrame,
    target: str,
    horizon: int,
    lags: int,
) -> tuple[pd.DataFrame, pd.Series, pd.DataFrame, str]:
    if horizon < 1:
        raise ValueError("--horizon must be >= 1")
    if lags < 1:
        raise ValueError("--lags must be >= 1")

    time_col = detect_time_column(data)
    frame = data.copy().sort_values(["city", time_col]).reset_index(drop=True)

    feature_cols: List[str] = []

    # Current-timestamp features.
    for metric in METRICS:
        feature_cols.append(metric)

    # Lag features by city.
    for lag in range(1, lags + 1):
        for metric in METRICS:
            lag_col = f"{metric}_lag{lag}"
            frame[lag_col] = frame.groupby("city")[metric].shift(lag)
            feature_cols.append(lag_col)

    # Next-step target by city.
    frame["target"] = frame.groupby("city")[target].shift(-horizon)

    supervised = frame.dropna(subset=feature_cols + ["target"]).copy()
    X = supervised[feature_cols]
    y = supervised["target"]
    return X, y, supervised, time_col


def chronological_split(
    X: pd.DataFrame,
    y: pd.Series,
    meta: pd.DataFrame,
    time_col: str,
    test_size: float,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.Series, pd.Series, pd.DataFrame, pd.DataFrame]:
    if not 0 < test_size < 1:
        raise ValueError("--test-size must be between 0 and 1")

    order = np.argsort(meta[time_col].values)
    X_sorted = X.iloc[order].reset_index(drop=True)
    y_sorted = y.iloc[order].reset_index(drop=True)
    meta_sorted = meta.iloc[order].reset_index(drop=True)

    split_idx = int(len(X_sorted) * (1 - test_size))
    if split_idx <= 0 or split_idx >= len(X_sorted):
        raise ValueError("Not enough samples for the requested test split")

    X_train = X_sorted.iloc[:split_idx]
    X_test = X_sorted.iloc[split_idx:]
    y_train = y_sorted.iloc[:split_idx]
    y_test = y_sorted.iloc[split_idx:]
    meta_train = meta_sorted.iloc[:split_idx]
    meta_test = meta_sorted.iloc[split_idx:]
    return X_train, X_test, y_train, y_test, meta_train, meta_test


def parse_model_list(raw: str) -> List[str]:
    allowed = {"moving_average", "linear", "tree"}
    models = [item.strip() for item in raw.split(",") if item.strip()]
    if not models:
        raise ValueError("--models cannot be empty")
    unknown = [m for m in models if m not in allowed]
    if unknown:
        raise ValueError(f"Unsupported models: {unknown}. Allowed: {sorted(allowed)}")
    return models


def build_metric_record(model_name: str, scaler: str, args: argparse.Namespace, y_true: pd.Series, y_pred: np.ndarray) -> Dict[str, Any]:
    mae = float(mean_absolute_error(y_true, y_pred))
    rmse = float(np.sqrt(mean_squared_error(y_true, y_pred)))
    r2 = float(r2_score(y_true, y_pred))
    return {
        "model": model_name,
        "scaler": scaler,
        "target": args.target,
        "horizon": args.horizon,
        "lags": args.lags,
        "train_samples": int(args._train_samples),
        "test_samples": int(args._test_samples),
        "MAE": mae,
        "RMSE": rmse,
        "R2": r2,
        "mae": mae,
        "rmse": rmse,
        "r2": r2,
    }


def moving_average_predict(meta_df: pd.DataFrame, target: str, window: int) -> Tuple[np.ndarray, int]:
    if window < 1:
        raise ValueError("--ma-window must be >= 1")

    cols = [target] + [f"{target}_lag{i}" for i in range(1, window)]
    available_cols = [c for c in cols if c in meta_df.columns]
    if not available_cols:
        raise ValueError("No columns available for moving average prediction")

    pred = meta_df[available_cols].mean(axis=1).to_numpy()
    return pred, len(available_cols)


def parse_int_grid(raw: str, allow_none: bool = False) -> List[Optional[int]]:
    values: List[Optional[int]] = []
    for token in [x.strip() for x in raw.split(",") if x.strip()]:
        if allow_none and token.lower() == "none":
            values.append(None)
        else:
            values.append(int(token))
    if not values:
        raise ValueError("Grid list cannot be empty")
    return values


def split_train_validation(
    X_train: pd.DataFrame,
    y_train: pd.Series,
    meta_train: pd.DataFrame,
    val_size: float,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.Series, pd.Series]:
    if not 0 < val_size < 1:
        raise ValueError("--tune-val-size must be between 0 and 1")

    split_idx = int(len(X_train) * (1 - val_size))
    if split_idx <= 0 or split_idx >= len(X_train):
        raise ValueError("Not enough training samples for decision-tree validation split")

    X_sub_train = X_train.iloc[:split_idx].reset_index(drop=True)
    y_sub_train = y_train.iloc[:split_idx].reset_index(drop=True)
    X_val = X_train.iloc[split_idx:].reset_index(drop=True)
    y_val = y_train.iloc[split_idx:].reset_index(drop=True)

    # meta_train is kept for future extension; included intentionally for time-aware API symmetry.
    _ = meta_train
    return X_sub_train, X_val, y_sub_train, y_val


def tune_decision_tree(
    X_train: pd.DataFrame,
    y_train: pd.Series,
    meta_train: pd.DataFrame,
    args: argparse.Namespace,
) -> tuple[Pipeline, Dict[str, Any], pd.DataFrame]:
    depths = parse_int_grid(args.dt_grid_max_depth, allow_none=True)
    splits = [int(x) for x in parse_int_grid(args.dt_grid_min_samples_split)]
    leaves = [int(x) for x in parse_int_grid(args.dt_grid_min_samples_leaf)]

    X_sub_train, X_val, y_sub_train, y_val = split_train_validation(
        X_train,
        y_train,
        meta_train,
        val_size=args.tune_val_size,
    )

    trials: List[Dict[str, Any]] = []
    best_params: Dict[str, Any] = {}
    best_rmse = float("inf")

    for max_depth, min_samples_split, min_samples_leaf in itertools.product(depths, splits, leaves):
        pipeline = Pipeline(
            [
                ("scaler", StandardScaler()),
                (
                    "decision_tree",
                    DecisionTreeRegressor(
                        random_state=args.random_state,
                        max_depth=max_depth,
                        min_samples_split=min_samples_split,
                        min_samples_leaf=min_samples_leaf,
                    ),
                ),
            ]
        )
        pipeline.fit(X_sub_train, y_sub_train)
        y_val_pred = pipeline.predict(X_val)
        val_rmse = float(np.sqrt(mean_squared_error(y_val, y_val_pred)))

        trial = {
            "max_depth": max_depth,
            "min_samples_split": min_samples_split,
            "min_samples_leaf": min_samples_leaf,
            "val_rmse": val_rmse,
        }
        trials.append(trial)

        if val_rmse < best_rmse:
            best_rmse = val_rmse
            best_params = {
                "max_depth": max_depth,
                "min_samples_split": min_samples_split,
                "min_samples_leaf": min_samples_leaf,
            }

    best_model = Pipeline(
        [
            ("scaler", StandardScaler()),
            (
                "decision_tree",
                DecisionTreeRegressor(
                    random_state=args.random_state,
                    max_depth=best_params["max_depth"],
                    min_samples_split=best_params["min_samples_split"],
                    min_samples_leaf=best_params["min_samples_leaf"],
                ),
            ),
        ]
    )
    best_model.fit(X_train, y_train)

    tuning_df = pd.DataFrame(trials).sort_values("val_rmse").reset_index(drop=True)
    summary = {
        "best_params": best_params,
        "best_val_rmse": best_rmse,
        "trials": len(trials),
    }
    return best_model, summary, tuning_df


def save_json(path: Path, payload: Any) -> None:
    with path.open("w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2, allow_nan=False)


def main() -> None:
    args = build_arg_parser().parse_args()

    input_path = Path(args.input)
    if not input_path.exists():
        raise FileNotFoundError(f"Input file not found: {input_path}")

    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    raw = pd.read_csv(input_path)
    cleaned = clean_data(raw)

    X, y, supervised, time_col = build_supervised_dataset(
        cleaned,
        target=args.target,
        horizon=args.horizon,
        lags=args.lags,
    )

    if len(X) < 20:
        raise ValueError("Too few supervised samples after cleaning/lagging; increase data window")

    X_train, X_test, y_train, y_test, meta_train, meta_test = chronological_split(
        X,
        y,
        supervised,
        time_col=time_col,
        test_size=args.test_size,
    )

    args._train_samples = len(X_train)
    args._test_samples = len(X_test)

    cleaned.to_csv(output_dir / "cleaned_data.csv", index=False, encoding="utf-8-sig")

    selected_models = parse_model_list(args.models)
    metrics_list: List[Dict[str, Any]] = []

    if "moving_average" in selected_models:
        y_pred_ma, used_window = moving_average_predict(meta_test, args.target, args.ma_window)
        ma_metrics = build_metric_record("moving_average", "N/A", args, y_test, y_pred_ma)
        ma_metrics["ma_window"] = used_window
        metrics_list.append(ma_metrics)

        pred_ma = meta_test[["city", time_col]].copy()
        pred_ma["y_true"] = y_test.values
        pred_ma["y_pred"] = y_pred_ma
        pred_ma.to_csv(output_dir / "predictions_moving_average.csv", index=False, encoding="utf-8-sig")
        save_json(output_dir / "metrics_moving_average.json", ma_metrics)

    if "linear" in selected_models:
        linear_model = Pipeline(
            [
                ("scaler", StandardScaler()),
                ("linear_regression", LinearRegression()),
            ]
        )
        linear_model.fit(X_train, y_train)
        y_pred_linear = linear_model.predict(X_test)

        linear_metrics = build_metric_record("linear_regression", "StandardScaler", args, y_test, y_pred_linear)
        metrics_list.append(linear_metrics)

        pred_linear = meta_test[["city", time_col]].copy()
        pred_linear["y_true"] = y_test.values
        pred_linear["y_pred"] = y_pred_linear
        pred_linear.to_csv(output_dir / "predictions_linear_regression.csv", index=False, encoding="utf-8-sig")
        save_json(output_dir / "metrics_linear_regression.json", linear_metrics)
        joblib.dump(linear_model, output_dir / "linear_regression_model.pkl")

    if "tree" in selected_models:
        tree_model, tree_tuning_summary, tree_tuning_df = tune_decision_tree(
            X_train,
            y_train,
            meta_train,
            args,
        )
        y_pred_tree = tree_model.predict(X_test)

        tree_metrics = build_metric_record("decision_tree", "StandardScaler", args, y_test, y_pred_tree)
        tree_metrics.update(
            {
                "tuned": True,
                "best_max_depth": tree_tuning_summary["best_params"]["max_depth"],
                "best_min_samples_split": tree_tuning_summary["best_params"]["min_samples_split"],
                "best_min_samples_leaf": tree_tuning_summary["best_params"]["min_samples_leaf"],
                "best_val_rmse": tree_tuning_summary["best_val_rmse"],
            }
        )
        metrics_list.append(tree_metrics)

        pred_tree = meta_test[["city", time_col]].copy()
        pred_tree["y_true"] = y_test.values
        pred_tree["y_pred"] = y_pred_tree
        pred_tree.to_csv(output_dir / "predictions_decision_tree.csv", index=False, encoding="utf-8-sig")
        save_json(output_dir / "metrics_decision_tree.json", tree_metrics)
        tree_tuning_df.to_csv(output_dir / "decision_tree_tuning_trials.csv", index=False, encoding="utf-8-sig")
        save_json(output_dir / "decision_tree_tuning_summary.json", tree_tuning_summary)
        joblib.dump(tree_model, output_dir / "decision_tree_model.pkl")

    if not metrics_list:
        raise ValueError("No model was selected. Use --models with at least one model name.")

    comparison = pd.DataFrame(metrics_list).sort_values("RMSE").reset_index(drop=True)
    comparison.to_csv(output_dir / "model_comparison.csv", index=False, encoding="utf-8-sig")
    comparison_records = (
        comparison.astype(object).where(pd.notnull(comparison), None).to_dict(orient="records")
    )
    save_json(output_dir / "model_comparison.json", comparison_records)

    print(f"[DONE] Model training completed. Outputs saved to: {output_dir}")
    print(f"[INFO] Compared models: {', '.join(comparison['model'].tolist())}")
    print(comparison[["model", "MAE", "RMSE", "R2"]].to_string(index=False))


if __name__ == "__main__":
    main()
