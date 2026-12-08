FROM python:3.12-slim
ARG TEMPERA_MOBILE_SAFE_PROOF=0
ARG TEMPERA_MOBILE_PRESENTATION_CAPTURE=0
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/opt/tempera/apps:/opt/tempera/apps/gateway/observer:/opt/tempera/apps/gateway/controller:/opt/tempera/packages/tempera-agent/src:/opt/tempera/packages/tempera-contracts/src
WORKDIR /opt/tempera
COPY apps/console/requirements.txt .
COPY packages/tempera-agent/requirements.txt attacker-requirements.txt
COPY scripts/mobile_playwright_capture.mjs ./scripts/mobile_playwright_capture.mjs
RUN apt-get update && apt-get install -y --no-install-recommends adb aapt \
    && if [ "$TEMPERA_MOBILE_PRESENTATION_CAPTURE" = "1" ]; then apt-get install -y --no-install-recommends nodejs npm; fi \
    && rm -rf /var/lib/apt/lists/* \
    && pip install --no-cache-dir -r requirements.txt -r attacker-requirements.txt 'flask>=3.0,<4.0' 'werkzeug>=3.0,<4.0' \
    && if [ "$TEMPERA_MOBILE_SAFE_PROOF" = "1" ]; then pip install --no-cache-dir 'frida>=17.0,<18.0'; fi \
    && if [ "$TEMPERA_MOBILE_PRESENTATION_CAPTURE" = "1" ]; then npm install --no-save --prefix /opt/tempera playwright; fi \
    && useradd -u 10001 -M tempera && install -d -o tempera -g tempera /state /keys /gateway-ipc /gateway-evidence /observations && install -d /input/agent /input/gateway /input/mobile
COPY packages/tempera-contracts ./packages/tempera-contracts
COPY apps/gateway ./apps/gateway
COPY apps/console ./apps/console
COPY deployment/config ./deployment/config
COPY packages/tempera-agent ./packages/tempera-agent
COPY attacker/tempera_recon ./recon/tempera_recon
COPY RELEASE apps/console/packaged-release.txt
USER 10001
CMD ["python","-m","uvicorn","console.backend.app:app","--host","0.0.0.0","--port","8000"]
