# Security and privacy

- Bind the API to loopback by default.
- Authentication is mandatory before LAN exposure.
- Never log note bodies, OAuth tokens, API keys, or private filenames at INFO level.
- Store Google refresh tokens in an OS keyring or encrypted secret store.
- Restrict configured roots and reject traversal and symlink escapes.
- Treat imported documents and model output as untrusted input.
- Run external processes without a shell unless unavoidable.
- Docker volumes must be explicit and documented.
- Provide export and deletion behavior before cloud write sync is enabled.
