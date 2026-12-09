FROM python:3.12-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir --upgrade pip && pip install --no-cache-dir -r requirements.txt && useradd --uid 10001 --create-home omnis
COPY attendance ./attendance
COPY static ./static
USER omnis
EXPOSE 8080
CMD ["uvicorn", "attendance.server:create_app", "--factory", "--host", "0.0.0.0", "--port", "8080", "--no-access-log", "--no-proxy-headers"]

FROM base AS verification
USER root
COPY requirements-dev.txt .
RUN pip install --no-cache-dir -r requirements-dev.txt
COPY tests ./tests
COPY gateway ./gateway
COPY scripts/verify.py ./scripts/verify.py
USER omnis
CMD ["python", "scripts/verify.py", "--full"]

FROM base AS runtime
