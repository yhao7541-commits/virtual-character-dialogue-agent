FROM node:22-alpine AS web-build
ARG VITE_VOICE_ENABLED=false
ENV VITE_VOICE_ENABLED=${VITE_VOICE_ENABLED}
WORKDIR /build/web
COPY web/package*.json ./
RUN npm ci
COPY web/ ./
RUN npm run build

FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    APP_ENV=production \
    APP_DATA_DIR=/data \
    DATABASE_URL=sqlite:////data/app.db \
    LEGACY_API_ENABLED=false \
    WEB_DIST_DIR=/app/web/dist
WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app
COPY harness ./harness
COPY pyproject.toml ./
COPY --from=web-build /build/web/dist ./web/dist
RUN mkdir -p /data
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--forwarded-allow-ips=*"]
