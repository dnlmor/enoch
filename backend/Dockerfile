# Enoch backend (FastAPI). Built from the repository root: docker compose build backend.
# Embeddings run on the CPU here (containers cannot use the Apple GPU); the language
# model stays in Ollama on the host.
FROM python:3.14-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    HF_HOME=/data/huggingface \
    UPLOAD_DIR=/data/uploads \
    MIGRATIONS_DIR=/app/migrations

WORKDIR /app/backend

# CPU-only PyTorch first (the default wheel on x86 bundles CUDA, several GB).
RUN pip install torch==2.16.0 --index-url https://download.pytorch.org/whl/cpu

COPY backend/pyproject.toml backend/constraints.txt ./
COPY backend/app ./app
# Install, then remove the source copy: the files keep the host's permissions (often
# owner-only), so the unprivileged user below must import the installed package instead.
RUN pip install -c constraints.txt . && rm -rf ./app ./build

COPY --chmod=755 supabase/migrations /app/migrations

RUN useradd --create-home enoch && mkdir -p /data && chown enoch /data
USER enoch

EXPOSE 8000
# Apply new migrations, then serve. 0.0.0.0 inside the container; compose publishes the
# port on 127.0.0.1 only.
CMD ["sh", "-c", "python -m app.db.migrate && uvicorn app.main:app --host 0.0.0.0 --port 8000"]
