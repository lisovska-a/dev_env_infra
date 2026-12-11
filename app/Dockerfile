FROM python:3.12-alpine3.24 AS dependencies

WORKDIR /build
COPY requirements.txt .
RUN apk upgrade --no-cache \
    && apk add --no-cache curl ca-certificates \
    && pip install --no-cache-dir --prefix=/install -r requirements.txt \
    && curl --fail --show-error --location --retry 5 \
       https://truststore.pki.rds.amazonaws.com/global/global-bundle.pem \
       --output /build/rds-global-bundle.pem

FROM python:3.12-alpine3.24 AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    APP_ENV=production \
    DB_SSLROOTCERT=/app/certs/rds-global-bundle.pem
WORKDIR /app
COPY --from=dependencies /install /usr/local

RUN apk upgrade --no-cache \
    && apk add --no-cache tzdata \
    && addgroup -S -g 10001 app \
    && adduser -S -D -H -u 10001 -G app app

COPY --chown=10001:10001 app.py database.py ./
COPY --chown=10001:10001 templates ./templates
COPY --chown=10001:10001 static ./static
COPY --from=dependencies /build/rds-global-bundle.pem ./certs/rds-global-bundle.pem

USER 10001:10001

EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2)"]
CMD ["gunicorn", "--bind", "0.0.0.0:8000", "--workers", "1", "--worker-class", "gthread", "--threads", "4", "--access-logfile", "-", "--error-logfile", "-", "app:app"]
