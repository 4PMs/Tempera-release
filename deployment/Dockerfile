FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /opt/tempera
COPY apps/console/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd -u 10001 -M tempera && install -d -o tempera -g tempera /state /keys && install -d /input/agent /input/gateway
COPY apps/console ./apps/console
COPY services ./services
COPY packages ./packages
COPY runtime ./runtime
COPY research/benchmarks/juice_shop_catalog.json ./research/benchmarks/juice_shop_catalog.json
COPY RELEASE apps/console/packaged-release.txt
USER 10001
CMD ["python","-m","uvicorn","apps.console.app:app","--host","0.0.0.0","--port","8000"]
