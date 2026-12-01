# Standalone Docker quick start

Tempera Release runs as a Console container plus a container-local Gateway
Controller. It does not require a Target VM, Target Controller, Coordinator,
Model Relay, Proxmox, SSH, or a separate Gateway VM.

```powershell
Copy-Item .env.example .env
docker compose up -d --build
```

Open `http://127.0.0.1:8080`. Register the external target as an HTTP(S)
address, for example `192.168.10.25:8080`, then configure the provider endpoint
and API key in Product settings. Bare IP/host input is normalized to `http://`.

The Console publishes only its loopback port. The Gateway Controller and its
evidence volume remain internal to Compose; the Agent cannot write the Gateway
evidence volume. Register an approved external target in Console, then enter
the LLM provider settings there. No Python, Node.js, uv, or target VM is
required on the customer PC beyond Docker Desktop.

Run evidence keeps the attacker/agent declaration separate from independent
Gateway observations. A declared action alone never proves goal success; a
missing or failed independent observation remains inconclusive.

```powershell
docker compose logs -f console
```
