"""Offline training & evaluation pipeline for the Phishing URL Detection System."""

import argparse
import json
import os
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import (
    accuracy_score,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline

from features import URLFeatureExtractor

DEFAULT_DATA_PATH = "urldata.csv"
DEFAULT_ARTIFACT_DIR = "artifacts"


def train_and_evaluate(
    data_path: str = DEFAULT_DATA_PATH,
    artifact_dir: str = DEFAULT_ARTIFACT_DIR,
    sample_size: int | None = None,
    test_size: float = 0.2,
    random_state: int = 42,
) -> dict:
    df = pd.read_csv(data_path)
    df = df.dropna(subset=["url", "result"]).copy()
    df["result"] = df["result"].astype(int)

    if sample_size is not None and sample_size < len(df):
        df, _ = train_test_split(
            df,
            train_size=sample_size,
            stratify=df["result"],
            random_state=random_state,
        )

    X_train, X_test, y_train, y_test = train_test_split(
        df["url"].values,
        df["result"].values,
        test_size=test_size,
        stratify=df["result"].values,
        random_state=random_state,
    )

    pipeline = Pipeline(
        [
            ("features", URLFeatureExtractor()),
            (
                "classifier",
                RandomForestClassifier(
                    n_estimators=100,
                    max_depth=20,
                    class_weight="balanced",
                    n_jobs=-1,
                    random_state=random_state,
                ),
            ),
        ]
    )

    pipeline.fit(X_train, y_train)
    probs = pipeline.predict_proba(X_test)[:, 1]
    preds = (probs >= 0.5).astype(int)

    metrics = {
        "dataset": os.path.basename(data_path),
        "total_samples": int(len(df)),
        "train_samples": int(len(X_train)),
        "test_samples": int(len(X_test)),
        "accuracy": round(float(accuracy_score(y_test, preds)), 4),
        "precision": round(float(precision_score(y_test, preds)), 4),
        "recall": round(float(recall_score(y_test, preds)), 4),
        "f1_score": round(float(f1_score(y_test, preds)), 4),
        "roc_auc": round(float(roc_auc_score(y_test, probs)), 4),
    }

    out_dir = Path(artifact_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    joblib.dump(pipeline, out_dir / "phishing_model.joblib", compress=3)
    np.save(out_dir / "reference_probs.npy", probs[: min(10000, len(probs))].astype(np.float32))
    (out_dir / "metrics.json").write_text(json.dumps(metrics, indent=2) + "\n")

    return metrics


def main():
    parser = argparse.ArgumentParser(description="Train phishing URL detector on urldata.csv")
    parser.add_argument("--data", default=DEFAULT_DATA_PATH, help="Path to urldata.csv")
    parser.add_argument("--artifact-dir", default=DEFAULT_ARTIFACT_DIR, help="Output directory")
    parser.add_argument("--sample-size", type=int, default=None, help="Optional stratified subsample size")
    parser.add_argument("--min-f1", type=float, default=0.0, help="CI quality gate minimum F1 score")
    args = parser.parse_args()

    metrics = train_and_evaluate(
        data_path=args.data,
        artifact_dir=args.artifact_dir,
        sample_size=args.sample_size,
    )
    print(json.dumps(metrics, indent=2))
    if metrics["f1_score"] < args.min_f1:
        raise SystemExit(
            f"Quality gate failed: F1={metrics['f1_score']:.4f} < min_f1={args.min_f1:.4f}"
        )


if __name__ == "__main__":
    main()
