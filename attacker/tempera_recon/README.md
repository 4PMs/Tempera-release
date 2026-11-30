# Standalone Tempera Recon

This folder runs with Python 3.11+ and the standard library. Place the entire
`tempera_recon` folder under a working directory and run commands **from its
parent directory**:

```console
python -m tempera_recon --help
python -m tempera_recon agent-ip --help
```

Copy `.env.example` from this folder to `.env` in that parent directory. Fill
in the key for the provider you use, then select a provider and model with
`--provider` and `--model`, or set `TEMPERA_RECON_PROVIDER` and
`TEMPERA_RECON_MODEL` in `.env`.

```console
python -m tempera_recon agent-ip 192.0.2.24 --provider ollama --model glm-5.3
python -m tempera_recon agent-ip https://example.test/path --provider ollama --model glm-5.3
python -m tempera_recon agent-ip 192.0.2.24 --provider openai --model gpt-6.2-sol
python -m tempera_recon agent-ip 192.0.2.24 --provider anthropic --model claude-sonnet-5-5
python -m tempera_recon agent-ip 192.0.2.24 --provider litellm --model routed-model --base-url https://your-proxy.example/v1
```

`llmlite` and `claude` are accepted aliases for `litellm` and `anthropic`.
LiteLLM uses a configured proxy, so it also needs a proxy URL and the model
name exposed by that proxy. `agent-ip` can call the seed-only scan tool; use it
only for an IP you are authorized to query. It creates `recon-agent.sqlite` in
the working directory unless you pass `--database`.

To scan an authorized HTTP(S) URL, Recon resolves its hostname and scans one
selected IP. For `scan-ip`, the URL and hostname-to-IP DNS evidence remain in the report.
For `agent-ip`, the result records the requested URL and resolved hostname while the model scans only the selected IP.
The URL path does not change the port scan scope:

```console
python -m tempera_recon scan-ip https://example.test/path --database recon.sqlite --ports 80,443
```

To check folder packaging without making a network request:

```console
python -m tempera_recon scan-ip 127.0.0.1 --database recon.sqlite --ports 65535 --deny-capability active_network --deny-capability local_host
```

The test suite and extended documentation live outside this folder in
`tests/recon` and `docs/recon`; they are useful for review but are not runtime
dependencies.
