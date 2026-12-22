# Stage 1: Build React + Vite frontend
FROM node:20-slim AS fe-build
WORKDIR /fe
COPY frontend/package.json ./
RUN npm install --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# Stage 1b: Build UniApp Mobile H5 (/m/)
FROM node:20-slim AS mobile-build
WORKDIR /mob
COPY mobile/package.json ./
RUN npm install --legacy-peer-deps --no-audit --no-fund
COPY mobile/ ./
RUN npm run build:h5

# Stage 2: Python backend + FFmpeg + CJK fonts + built frontend + mobile H5
FROM python:3.12-slim
WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg \
    fonts-wqy-zenhei \
    fontconfig \
    curl \
    ca-certificates \
    && fc-cache -f \
    && rm -rf /var/lib/apt/lists/*

COPY backend/requirements.txt ./backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt

COPY backend/ ./backend/
COPY scripts/ ./scripts/
COPY --from=fe-build /fe/dist ./frontend/dist
COPY --from=mobile-build /mob/dist/build/h5 ./mobile/dist/build/h5

RUN mkdir -p /app/data/database /app/data/projects /app/data/assets /app/data/logs

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HOST=0.0.0.0 \
    PORT=8000

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD curl -fsS http://127.0.0.1:${PORT:-8000}/api/health || exit 1

CMD ["sh", "-c", "uvicorn backend.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
