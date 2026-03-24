# Agent Dockerfile — lightweight, pip mirror for restricted networks
FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1
ENV PYTHONPATH=/app/agents

WORKDIR /app

# ── System deps ────────────────────────────────────────────────────────────
RUN apt-get update -o Acquire::ForceIPv4=true \
    && apt-get install -y --no-install-recommends iputils-ping \
    && rm -rf /var/lib/apt/lists/*

# ── Agent Python deps (minimal) ────────────────────────────────────────────
RUN pip install --no-cache-dir requests psutil \
        --index-url https://pypi.tuna.tsinghua.edu.cn/simple \
        --trusted-host pypi.tuna.tsinghua.edu.cn \
    || pip install --no-cache-dir requests psutil \
        --trusted-host pypi.org \
        --trusted-host files.pythonhosted.org

# ── Agent code ─────────────────────────────────────────────────────────────
COPY agents/ ./agents/

RUN mkdir -p /app/logs

WORKDIR /app/agents
CMD ["python", "edge_agent.py"]
