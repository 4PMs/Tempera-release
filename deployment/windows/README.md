# Tempera Windows Docker release

Docker Desktop with the Linux engine is the only runtime dependency. After extracting the package:

1. Double-click `start.bat`.
2. Wait for Docker to report both services healthy; the browser opens Console automatically.
3. Register an approved target and enter the LLM provider settings in Console.

`stop.bat` stops the services. `diagnose.bat` prints Docker, Compose, service, and recent log status.

Only Console is published to the host (`http://127.0.0.1:8080` by default). The Gateway Controller and evidence volume stay inside Compose. Customer API keys are entered after startup and are not included in the package. No Python, Node.js, uv, Proxmox, SSH, or Target VM is required.
