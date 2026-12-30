# Validator, one miner and the demo page. Unused papers go into unused/ before the build and must never be published.
FROM python:3.11-slim AS build
RUN apt-get update && apt-get install -y --no-install-recommends build-essential cmake git
RUN CMAKE_ARGS="-DGGML_NATIVE=OFF -DGGML_AVX2=ON -DGGML_FMA=ON -DGGML_F16C=ON" pip install --no-cache-dir --prefix=/out "llama-cpp-python[server]==0.3.38"

FROM python:3.11-slim
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 curl ca-certificates && rm -rf /var/lib/apt/lists/*
COPY --from=build /out /usr/local
WORKDIR /app
RUN curl -fsSL -o model.gguf https://huggingface.co/Qwen/Qwen2.5-3B-Instruct-GGUF/resolve/main/qwen2.5-3b-instruct-q4_k_m.gguf
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY poq poq
COPY papers papers
COPY deploy deploy
COPY unused unused
ENV PYTHONPATH=/app PYTHONUNBUFFERED=1
CMD ["python", "deploy/start.py"]
