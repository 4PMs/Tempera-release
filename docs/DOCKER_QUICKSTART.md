# Standalone Docker quick start

Tempera Release runs as one Console container. It does not require a Target
VM, Target Controller, Coordinator, or Model Relay.

```powershell
Copy-Item .env.example .env
docker compose up -d --build
```

Open `http://localhost:8787`. Register the external target as an HTTP(S)
address, for example `192.168.10.25:8080`, then configure the provider endpoint
and API key in Product settings. Bare IP/host input is normalized to `http://`.

The standalone image starts in archive mode. Place completed exports under
`attacker/exports/<run-id>/` and `gateway/exports/<run-id>/` for import.
Batch submissions return HTTP 409.

Run evidence keeps the attacker/agent declaration separate from independent
observations. A declared action alone never proves goal success; without a
Gateway, browser, or target observation the result remains inconclusive.

```powershell
docker compose logs -f console
```
