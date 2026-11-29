FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /opt/tempera
COPY console/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd -u 10001 -M tempera && install -d -o tempera -g tempera /state /keys && install -d /input/agent /input/gateway
COPY console ./console
COPY runtime ./runtime
COPY RELEASE console/packaged-release.txt
USER 10001
CMD ["python","-m","uvicorn","console.backend.app:app","--host","0.0.0.0","--port","8000"]
