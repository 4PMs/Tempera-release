FROM node:24-bookworm-slim AS frontend-build
WORKDIR /opt/tempera/console/frontend-src
COPY console/frontend-src/package.json console/frontend-src/package-lock.json ./
# shortcut: npm ci rejects the repo's intentional React 18 aliases, switch back after the lockfile is normalized
RUN npm install --legacy-peer-deps --no-audit --no-fund
COPY console/frontend-src/ ./
RUN npm run build:bundle

FROM python:3.12-slim
ARG TEMPERA_MOBILE_SAFE_PROOF=0
ARG TEMPERA_MOBILE_PRESENTATION_CAPTURE=0
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/opt/tempera/apps:/opt/tempera/apps/gateway/observer:/opt/tempera/apps/gateway/controller:/opt/tempera/packages/tempera-agent/src:/opt/tempera/packages/tempera-contracts/src
WORKDIR /opt/tempera
COPY apps/console/requirements.txt .
COPY packages/tempera-agent/requirements.txt attacker-requirements.txt
COPY scripts/mobile_playwright_capture.mjs ./scripts/mobile_playwright_capture.mjs
RUN apt-get update && apt-get install -y --no-install-recommends chromium libatomic1 adb aapt nodejs npm && rm -rf /var/lib/apt/lists/* \
    && pip install --no-cache-dir -r requirements.txt -r attacker-requirements.txt 'flask>=3.0,<4.0' 'werkzeug>=3.0,<4.0' \
    && if [ "$TEMPERA_MOBILE_SAFE_PROOF" = "1" ]; then pip install --no-cache-dir 'frida>=17.0,<18.0'; fi \
    && if [ "$TEMPERA_MOBILE_PRESENTATION_CAPTURE" = "1" ]; then npm install --no-save --prefix /opt/tempera playwright; fi \
    && useradd -u 10001 -M tempera && install -d -o tempera -g tempera /state /keys /gateway-ipc /gateway-evidence /observations && install -d /input/agent /input/gateway
ENV HOME=/tmp
# The embedding model for meaning search, inside the image so a machine that only has Docker needs nothing else.
COPY scripts/fetch_embedding_model.py /tmp/fetch_embedding_model.py
RUN python /tmp/fetch_embedding_model.py /opt/models/e5 && rm /tmp/fetch_embedding_model.py
ENV TEMPERA_EMBEDDING_DIR=/opt/models/e5
COPY packages/tempera-contracts ./packages/tempera-contracts
COPY apps/gateway ./apps/gateway
COPY apps/console ./apps/console
COPY deployment/config ./deployment/config
COPY packages/tempera-agent ./packages/tempera-agent
COPY attacker/tempera_recon ./recon/tempera_recon
COPY --from=frontend-build /opt/tempera/apps/console/frontend ./apps/console/frontend
COPY RELEASE apps/console/packaged-release.txt
USER 10001
CMD ["python","-m","uvicorn","console.backend.app:app","--host","0.0.0.0","--port","8000"]
