"""Real-time Phishing Detection API with Kafka streaming and PSI concept-drift monitoring."""

import asyncio
import json
import logging
import os
import random
import time
from collections import deque
from datetime import datetime, timezone
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from fastapi import FastAPI, Response
from fastapi.middleware.cors import CORSMiddleware
from kafka import KafkaConsumer, KafkaProducer
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Gauge, Histogram, generate_latest
from pydantic import BaseModel

from features import compute_psi
from train import train_and_evaluate


# --- STRUCTURED JSON LOGGING ---
class JsonFormatter(logging.Formatter):
    def format(self, record):
        return json.dumps(
            {
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "level": record.levelname,
                "message": record.getMessage(),
                "component": "backend",
            }
        )


logger = logging.getLogger("PhishingDetector")
handler = logging.StreamHandler()
handler.setFormatter(JsonFormatter())
logger.addHandler(handler)
logger.setLevel(logging.INFO)

# --- PROMETHEUS METRICS ---
PREDICTION_COUNT = Counter("phishing_predictions_total", "Total predictions", ["pred_class", "source"])
PREDICTION_LATENCY = Histogram("prediction_latency_seconds", "Time taken for prediction")
DRIFT_GAUGE = Gauge("model_drift_score", "Population Stability Index (PSI) drift score over live window")

# --- MODEL & REFERENCE DISTRIBUTION LOADING ---
ARTIFACT_DIR = Path(os.getenv("ARTIFACT_DIR", "artifacts"))
MODEL_PATH = ARTIFACT_DIR / "phishing_model.joblib"
REF_PROBS_PATH = ARTIFACT_DIR / "reference_probs.npy"
DATA_PATH = Path(os.getenv("DATA_PATH", "urldata.csv"))
KAFKA_BOOTSTRAP = os.getenv("KAFKA_BOOTSTRAP_SERVERS", "kafka:9092")
DRIFT_WINDOW_SIZE = int(os.getenv("DRIFT_WINDOW_SIZE", "200"))

if not MODEL_PATH.exists() or not REF_PROBS_PATH.exists():
    logger.info("Serialized model artifacts not found; training model from urldata.csv...")
    train_and_evaluate(
        data_path=str(DATA_PATH),
        artifact_dir=str(ARTIFACT_DIR),
        sample_size=int(os.getenv("TRAIN_SAMPLE_SIZE", "100000")),
    )

pipeline = joblib.load(MODEL_PATH)
reference_probs = np.load(REF_PROBS_PATH)
logger.info(f"Loaded serialized phishing model ({MODEL_PATH}) and {len(reference_probs)} reference scores.")

# Optional pool of real URLs for automated traffic replay
_sample_urls: list[str] = []
if DATA_PATH.exists():
    try:
        _sample_urls = pd.read_csv(DATA_PATH, usecols=["url"], nrows=5000)["url"].dropna().tolist()
    except Exception as exc:
        logger.warning(f"Could not preload replay URLs from {DATA_PATH}: {exc}")

# --- FASTAPI APP ---
app = FastAPI(title="Phishing Detection System")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

# --- KAFKA PRODUCER ---
_producer = None


def get_producer():
    global _producer
    if _producer is None:
        try:
            _producer = KafkaProducer(
                bootstrap_servers=[KAFKA_BOOTSTRAP],
                value_serializer=lambda x: json.dumps(x).encode("utf-8"),
                acks=0,
            )
        except Exception:
            pass
    return _producer


# --- CORE INFERENCE ---
def analyze_url(url_input: str, source: str):
    url = url_input.strip()
    start = time.perf_counter()
    prob = float(pipeline.predict_proba([url])[0][1])
    result = "phishing" if prob >= 0.5 else "benign"

    PREDICTION_LATENCY.observe(time.perf_counter() - start)
    PREDICTION_COUNT.labels(pred_class=result, source=source).inc()

    prod = get_producer()
    if prod:
        try:
            prod.send("phishing-traffic", {"url": url, "prediction": result, "probability": prob})
        except Exception as exc:
            logger.error(f"Kafka Send Error: {exc}")

    return result, prob


class URLReq(BaseModel):
    url: str


@app.get("/health")
async def health():
    return {"status": "ok", "model_loaded": pipeline is not None}


@app.post("/predict")
async def predict_endpoint(req: URLReq):
    result, prob = analyze_url(req.url, source="user")
    return {
        "url": req.url,
        "prediction": result,
        "confidence": prob,
        "risk_level": "CRITICAL" if prob >= 0.8 else ("MEDIUM" if prob >= 0.5 else "LOW"),
    }


@app.get("/metrics")
async def metrics():
    return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)


# --- ASYNC TRAFFIC REPLAY GENERATOR ---
async def traffic_generator():
    if os.getenv("ENABLE_TRAFFIC_SIM", "true").lower() != "true":
        return
    logger.info("Starting Automated Traffic Replay...")
    fallback_urls = [
        "https://www.google.com/search?q=mlops",
        "https://github.com/vexter16",
        "http://192.168.1.45/secure-login/verify-account.php?id=992",
    ]
    pool = _sample_urls if _sample_urls else fallback_urls
    while True:
        await asyncio.sleep(random.uniform(0.3, 1.0))
        try:
            analyze_url(random.choice(pool), source="automated_traffic")
        except Exception:
            pass


# --- KAFKA CONSUMER & SLIDING-WINDOW PSI DRIFT MONITOR ---
async def kafka_consumer_task():
    logger.info("Initializing Kafka Consumer for PSI drift monitoring...")
    consumer = None
    while consumer is None:
        try:
            consumer = KafkaConsumer(
                "phishing-traffic",
                bootstrap_servers=[KAFKA_BOOTSTRAP],
                group_id="drift-group-psi-v1",
                value_deserializer=lambda x: json.loads(x.decode("utf-8")),
            )
            logger.info("Kafka Consumer connected.")
        except Exception as exc:
            logger.warning(f"Kafka not ready, retrying in 5s... ({exc})")
            await asyncio.sleep(5)

    live_window: deque[float] = deque(maxlen=DRIFT_WINDOW_SIZE)

    while True:
        try:
            msg_pack = consumer.poll(timeout_ms=100)
            if not msg_pack:
                await asyncio.sleep(0.1)
                continue

            for _, messages in msg_pack.items():
                for msg in messages:
                    prob = float(msg.value["probability"])
                    live_window.append(prob)

            if len(live_window) >= 20:
                psi = compute_psi(reference_probs, np.asarray(live_window, dtype=np.float64))
                DRIFT_GAUGE.set(psi)

            await asyncio.sleep(0.01)
        except Exception as exc:
            logger.error(f"Consumer Error: {exc}")
            await asyncio.sleep(1)


@app.on_event("startup")
async def startup_event():
    asyncio.create_task(traffic_generator())
    asyncio.create_task(kafka_consumer_task())


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8000)
