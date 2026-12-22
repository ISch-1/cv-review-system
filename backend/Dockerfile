# One image for the API and the worker (different commands).
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# Dependencies first, so code changes do not reinstall them.
COPY pyproject.toml ./
RUN python -c "import tomllib; d = tomllib.load(open('pyproject.toml', 'rb')); \
open('requirements.txt', 'w').write('\n'.join(d['project']['dependencies']))" \
 && pip install -r requirements.txt

COPY app ./app

RUN useradd --create-home --uid 10001 appuser \
 && mkdir -p /data/files && chown appuser /data/files
USER appuser

ENV STORAGE_DIR=/data/files
EXPOSE 8000

HEALTHCHECK --interval=15s --timeout=5s --start-period=20s --retries=5 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/api/health', timeout=4)"

# --proxy-headers: behind Azure Container Apps' ingress the client IP comes in X-Forwarded-For
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips", "*"]
