# syntax=docker/dockerfile:1
FROM node:22-bookworm-slim AS web
WORKDIR /build/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/index.html frontend/tsconfig.json frontend/vite.config.ts ./
COPY frontend/src/ ./src/
COPY Chatbot/web/ /build/Chatbot/web/
RUN npm run build

FROM python:3.14-slim-bookworm
WORKDIR /app
ENV PYTHONPATH=/app/backend:/app \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    MPLCONFIGDIR=/tmp/matplotlib \
    OMP_NUM_THREADS=1 \
    MKL_NUM_THREADS=1 \
    SIGNOVA_ENVIRONMENT=production \
    SIGNOVA_REQUIRED_MODES='["alphabet","word"]'

# MediaPipe links to EGL and GLES even for CPU inference.
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        libatomic1 libegl1 libgl1 libgles2 libglib2.0-0 libgomp1 libportaudio2 \
    && rm -rf /var/lib/apt/lists/*

COPY backend/requirements.lock.txt backend/requirements-alphabet.in ./backend/
COPY Chatbot/requirements.txt ./Chatbot/
RUN python -m pip install --no-cache-dir --index-url https://download.pytorch.org/whl/cpu \
        torch==2.15.0 torchvision==0.29.2 \
    && python -m pip install --no-cache-dir -r backend/requirements.lock.txt \
        -r backend/requirements-alphabet.in -r Chatbot/requirements.txt \
    && python -m pip check

COPY backend/app/ ./backend/app/
COPY Chatbot/__init__.py Chatbot/api.py Chatbot/service.py Chatbot/knowledge.json ./Chatbot/
COPY data/labels/karsl_100_vocab.json ./data/labels/
COPY ml/alphabet/src/ ./ml/alphabet/src/
COPY ml/words/src/ ./ml/words/src/
COPY ml/common/assets/hand_landmarker.task ./ml/common/assets/
COPY ml/words/assets/pose_landmarker_lite.task ./ml/words/assets/
COPY ml/alphabet/checkpoints/aasl31_best.pth ./ml/alphabet/checkpoints/
COPY ml/words/checkpoints/karsl_vocab.pt ./ml/words/checkpoints/
COPY deploy/serve.py ./deploy/
COPY --from=web /build/frontend/dist/ ./frontend/dist/

USER 10001:10001

RUN python - <<'PY'
import uvloop

from deploy.serve import app


async def check_models():
    async with app.router.lifespan_context(app):
        modes = app.state.adapter_registry.readiness()
        unavailable = [mode for mode, ready in modes.items() if not ready]
        if unavailable:
            raise SystemExit(f"Model warmup failed: {', '.join(unavailable)}")
        print("Alphabet and word models are ready.")


uvloop.run(check_models())
PY

EXPOSE 8000
CMD ["python", "-m", "uvicorn", "deploy.serve:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--ws-max-size", "262144", "--ws-max-queue", "1", "--ws-per-message-deflate", "false", "--no-access-log", "--no-proxy-headers"]
