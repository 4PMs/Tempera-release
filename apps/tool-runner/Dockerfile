# Tempera Tool Runner: the only image in this stack that holds the host Docker
# socket. Kept minimal and separate from the Console/Agent image on purpose —
# see main.py's module docstring for why.
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /opt/tool-runner
COPY apps/tool-runner/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY apps/tool-runner/main.py .
# Runs as root: talking to /var/run/docker.sock needs it in the typical Docker
# Desktop/Engine setup (the socket's host-side owner/group rarely matches a
# container-local unprivileged uid). That is exactly why this image is kept to
# one file and one capability, is never the one handling LLM-shaped input, and
# gets no published port — see main.py's module docstring.
CMD ["python", "-m", "uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8789"]
