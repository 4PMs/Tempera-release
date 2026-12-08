FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/opt/tempera/apps:/opt/tempera/apps/gateway/observer:/opt/tempera/apps/gateway/controller:/opt/tempera/packages/tempera-agent/src:/opt/tempera/packages/tempera-contracts/src
WORKDIR /opt/tempera
COPY apps/console/requirements.txt .
COPY packages/tempera-agent/requirements.txt attacker-requirements.txt
RUN pip install --no-cache-dir -r requirements.txt -r attacker-requirements.txt 'flask>=3.0,<4.0' 'werkzeug>=3.0,<4.0' && useradd -u 10001 -M tempera && install -d -o tempera -g tempera /state /keys /gateway-ipc /gateway-evidence /observations && install -d /input/agent /input/gateway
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
COPY RELEASE apps/console/packaged-release.txt
USER 10001
CMD ["python","-m","uvicorn","console.backend.app:app","--host","0.0.0.0","--port","8000"]
