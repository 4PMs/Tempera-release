FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/opt/tempera:/opt/tempera/packages/tempera-agent/src
WORKDIR /opt/tempera
COPY console/requirements.txt .
COPY packages/tempera-agent/requirements.txt attacker-requirements.txt
RUN pip install --no-cache-dir -r requirements.txt -r attacker-requirements.txt 'flask>=3.0,<4.0' 'werkzeug>=3.0,<4.0' && useradd -u 10001 -M tempera && install -d -o tempera -g tempera /state /keys /gateway-ipc /gateway-evidence /observations && install -d /input/agent /input/gateway
COPY gateway ./gateway
COPY gateway_controller ./gateway_controller
COPY deployment/tempera-gateway-controller ./deployment/tempera-gateway-controller
COPY console ./console
COPY packages/tempera-agent ./packages/tempera-agent
COPY RELEASE console/packaged-release.txt
USER 10001
CMD ["python","-m","uvicorn","console.backend.app:app","--host","0.0.0.0","--port","8000"]
