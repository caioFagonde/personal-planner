# Infrastructure

Docker Compose services are optional capabilities:

- `local-ai`: llama.cpp OpenAI-compatible server. Place an explicitly selected GGUF file under `models/` and set `LLAMA_MODEL_FILE`.
- `sync`: Syncthing transport for the configured vault.

Ascend must start and retain local task/note/study functionality when neither profile is running.
