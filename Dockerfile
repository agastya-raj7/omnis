# Pinned by digest: a rebuild can never silently pick up a different base image. To update, pull the
# new python:3.12-slim deliberately and replace the digest.
FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016 AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
# Every library is installed from requirements.lock with its sha256 fingerprint checked (--require-hashes).
COPY requirements.lock .
RUN pip install --no-cache-dir --disable-pip-version-check --require-hashes -r requirements.lock && useradd --uid 10001 --create-home omnis
COPY attendance ./attendance
COPY static ./static
USER omnis
EXPOSE 8080
CMD ["uvicorn", "attendance.server:create_app", "--factory", "--host", "0.0.0.0", "--port", "8080", "--no-access-log", "--no-proxy-headers"]

FROM base AS verification
USER root
COPY requirements-dev.lock .
RUN pip install --no-cache-dir --disable-pip-version-check --require-hashes -r requirements-dev.lock
COPY tests ./tests
COPY gateway ./gateway
COPY scripts/verify.py ./scripts/verify.py
USER omnis
CMD ["python", "scripts/verify.py", "--full"]

FROM base AS runtime
