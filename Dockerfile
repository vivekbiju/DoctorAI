FROM python:3.12-slim

LABEL org.opencontainers.image.title="DoctorAI Research Prototype"
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    DOCTORAI_DB_PATH=/app/data/doctorai.db \
    DOCTORAI_MODEL_MODE=demo \
    DOCTORAI_WORKFLOW_ENGINE=langgraph \
    DOCTORAI_ENABLE_BENCHMARK=0

WORKDIR /app
RUN groupadd --gid 10001 doctorai \
    && useradd --uid 10001 --gid 10001 --create-home --shell /usr/sbin/nologin doctorai \
    && install -d -o doctorai -g doctorai /app/data
COPY requirements.txt requirements-ai.txt ./
RUN python -m pip install --no-cache-dir -r requirements-ai.txt
COPY --chown=10001:10001 app/ ./app/

USER 10001:10001
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=3s --start-period=20s --retries=3 CMD ["python", "-c", "import json, urllib.request; r=json.load(urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2)); assert r['status']=='ok' and r['clinical_use'] is False"]
CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
