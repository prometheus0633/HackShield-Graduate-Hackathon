FROM python:3.12-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
RUN apt-get update && apt-get install -y --no-install-recommends \
    tesseract-ocr tesseract-ocr-eng tesseract-ocr-fra libcairo2 libgomp1 fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 10001 appuser
WORKDIR /srv/ai-service
COPY ai-service/requirements.lock ai-service/requirements-gemini.lock ./
ARG INSTALL_GEMINI=false
RUN pip install -r requirements.lock \
    && if [ "$INSTALL_GEMINI" = "true" ]; then pip install -r requirements-gemini.lock; fi
COPY ai-service/app ./app
COPY contracts/evidence-store.schema.json /srv/contracts/evidence-store.schema.json
COPY data/synthetic-dataset/contracts /srv/data/synthetic-dataset/contracts
RUN mkdir -p /srv/ai-service/.cache/contracts && chown -R appuser:appuser /srv/ai-service/.cache
USER appuser
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=3)"
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
