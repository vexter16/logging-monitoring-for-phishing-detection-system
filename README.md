# End-to-End DevSecOps Phishing Detection System

A real-time, event-driven Phishing URL Detection & MLOps Observability pipeline built with **FastAPI, Apache Kafka, Scikit-Learn, Prometheus, Grafana, Docker Compose, GitHub Actions, and React**.

The system extracts **16 lexical & structural URL features** (length, hostname/path breakdown, Shannon entropy, IP detection, suspicious tokens, special-character ratios), serves a trained **Random Forest** classifier over FastAPI, streams inference events through **Apache Kafka**, and monitors real-time prediction/concept drift using **Population Stability Index (PSI)** in Prometheus & Grafana.

---

## Verified Model Performance (`urldata.csv`)

Trained via `train.py` on a stratified **100,000-URL** split (`80,000` train / `20,000` held-out test) from `urldata.csv` (`450,176` total URLs; run `python train.py` without `--sample-size` to train on all 450k rows):

| Metric | Held-Out Test (`n = 20,000`) |
| :--- | :---: |
| **Accuracy** | **99.28%** |
| **Precision** | **99.60%** |
| **Recall** | **97.28%** |
| **F1-Score** | **98.43%** |
| **ROC-AUC** | **0.9963** |

Artifacts (`artifacts/phishing_model.joblib`, `artifacts/reference_probs.npy`, `artifacts/metrics.json`) are serialized for zero-retrain startup and used as the reference distribution for live PSI drift monitoring.

---

## Architecture

```text
React Dashboard (Vite/Tailwind)
        │  POST /predict
        ▼
FastAPI Inference Gateway (phishing_system.py)
        ├──▶ Prometheus Metrics (/metrics: latency, traffic, PSI drift)
        └──▶ Apache Kafka Topic ("phishing-traffic")
                    │
                    ▼
             Async Drift Consumer
             (Sliding-Window PSI vs. Reference Distribution)
                    │
                    ▼
             Grafana Dashboard (grafana_dashboard.json)
```

- **Lexical Feature Pipeline (`features.py`):** 16-feature `URLFeatureExtractor` + `compute_psi()` drift estimator (`PSI < 0.10` stable, `0.10–0.25` moderate drift, `>= 0.25` significant drift).
- **Offline Training & CI Gate (`train.py`):** Stratified train/test split, compressed `joblib` serialization, and `--min-f1` quality gate enforced in GitHub Actions (`.github/workflows/mlops.yml`).
- **Automated Testing (`tests/test_phishing.py`):** Unit tests covering feature extraction, PSI drift sensitivity, and end-to-end training on `urldata.csv`.

---

## Quick Start

### 1. Run Unit Tests & Retrain Locally (Optional)

```bash
pip install -r requirements.txt pytest
pytest tests/ -v
python train.py --sample-size 100000 --min-f1 0.85
```

### 2. Start the Full Stack (API + Kafka + Zookeeper + Prometheus + Grafana)

```bash
docker-compose up --build
```

### 3. Start the React Frontend

```bash
cd frontend
npm install
npm run dev
```

### Access Points

- **React Dashboard:** `http://localhost:5173`
- **FastAPI Swagger Docs:** `http://localhost:8000/docs`
- **Prometheus:** `http://localhost:9090`
- **Grafana (`admin`/`admin`):** `http://localhost:3000` (import `grafana_dashboard.json` from the repository root)

---

## License

MIT License.
