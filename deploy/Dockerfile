# Validator, one miner and the demo page. Unused papers go into unused/ before the build and must never be published.
FROM python:3.11-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY poq poq
COPY papers papers
COPY deploy deploy
COPY unused unused
ENV PYTHONPATH=/app PYTHONUNBUFFERED=1
CMD ["python", "deploy/start.py"]
