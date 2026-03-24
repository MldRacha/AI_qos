# Backend Dockerfile — optimised for restricted networks (Algeria / no VPN)
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
ENV PYTHONPATH=/app

WORKDIR /app

# ── System deps (curl only — no libpq needed for SQLite) ───────────────────
RUN apt-get update -o Acquire::ForceIPv4=true \
    && apt-get install -y --no-install-recommends curl gcc \
    && rm -rf /var/lib/apt/lists/*

# ── Python deps via pip mirror (faster / no TLS issues) ───────────────────
COPY backend/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir --upgrade pip \
        --index-url https://pypi.tuna.tsinghua.edu.cn/simple \
        --trusted-host pypi.tuna.tsinghua.edu.cn \
    && pip install --no-cache-dir -r requirements.txt \
        --index-url https://pypi.tuna.tsinghua.edu.cn/simple \
        --trusted-host pypi.tuna.tsinghua.edu.cn \
    || pip install --no-cache-dir -r requirements.txt \
        --index-url https://pypi.org/simple \
        --trusted-host pypi.org \
        --trusted-host files.pythonhosted.org

# ── Application code ───────────────────────────────────────────────────────
COPY backend/ ./backend/
COPY models/  ./models/

# ── Runtime dirs ───────────────────────────────────────────────────────────
RUN mkdir -p /app/data /app/logs /app/uploads

# ── Health check (no curl dependency on Python image) ─────────────────────
HEALTHCHECK --interval=20s --timeout=10s --start-period=30s --retries=5 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/health')" || exit 1

EXPOSE 8000

CMD ["uvicorn", "backend.api.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--log-level", "info"]
