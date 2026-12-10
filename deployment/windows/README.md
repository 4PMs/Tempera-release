# Tempera Windows Docker release

Docker Desktop with the Linux engine is the only runtime dependency. After extracting the package:

1. Run `TemperaSetup.exe` and follow the graphical installer.
2. Launch Tempera from the desktop or Start menu shortcut; no terminal is required.
3. Register an approved target and enter the LLM provider settings in Console.

`start.bat` remains available for diagnosis and unattended support cases.

The installer includes the prebuilt Kali lab and starts it automatically. If another local service already uses port 8080,
the installer selects the next available local port. The Tool Runner token is generated per start and is never shown in the Console.

`stop.bat` stops the services. `diagnose.bat` prints Docker, Compose, service, and recent log status.

For the approved Android training lab, double-click `start-mobile-lab.bat`. On its first run it downloads the Android SDK command-line tools, API 30 emulator image, and the OWASP MASTG UnCrackable L1 training APK, then starts the emulator and writes a local-only ADB enrollment. The raw ADB serial remains in `mobile-enrollments.json` on the host and is never sent to Console.

Only Console is published to the host (`http://127.0.0.1:8080` by default). The Gateway Controller and evidence volume stay inside Compose. Customer API keys are entered after startup and are not included in the package. No Python, Node.js, uv, Proxmox, SSH, or Target VM is required.
