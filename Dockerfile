FROM python:3.11-slim

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends gcc && rm -rf /var/lib/apt/lists/*

COPY requirements.txt .
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt

COPY features.py train.py phishing_system.py urldata.csv ./
COPY artifacts ./artifacts

EXPOSE 8000

CMD ["uvicorn", "phishing_system:app", "--host", "0.0.0.0", "--port", "8000"]
