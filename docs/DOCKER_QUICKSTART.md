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

Runs do not require a saved scenario. Use the launch page's direct mode and
enter the target IP/address plus the inspection goal; the Console sends this
as an ad-hoc run.

Run evidence keeps the attacker/agent declaration separate from independent
observations. A declared action alone never proves goal success; without a
Gateway, browser, or target observation the result remains inconclusive.

```powershell
docker compose logs -f console
```
