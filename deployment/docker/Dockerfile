FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/opt/tempera/gateway
WORKDIR /opt/tempera
COPY console/requirements.txt .
COPY attacker/tempera_agent/requirements.txt attacker-requirements.txt
RUN pip install --no-cache-dir -r requirements.txt -r attacker-requirements.txt && useradd -u 10001 -M tempera && install -d -o tempera -g tempera /state /keys /gateway-ipc /observations && install -d /input/agent /input/gateway
COPY gateway ./gateway
COPY console ./console
COPY attacker/tempera_agent ./attacker/tempera_agent
COPY RELEASE console/packaged-release.txt
USER 10001
CMD ["python","-m","uvicorn","console.backend.app:app","--host","0.0.0.0","--port","8000"]
