# Security policy

Please report suspected vulnerabilities privately. Use **Security → Report a vulnerability** on the GitHub repository when available. If private reporting is disabled, ask the owner for a private contact channel without posting sensitive details. Do not attach credentials, private documents, database dumps, real prompts or unredacted traces to public issues.

Include the affected revision, component or route, operating environment, expected behavior, observed impact and a minimal reproduction using synthetic data. Identify any sensitive material separately. Coordinate disclosure with maintainers after a fix has been tested.

## Deployment and data handling

- Treat the [API](app.py) as a trusted local service. Bind to loopback or a private network. Require authenticated access, authorization for changes and TLS before sharing. CORS and [rate limiting](src/api/security.py) do not authenticate callers.
- Start from [.env.example](.env.example). Keep credentials in a secret store or an ignored local environment file. Never put secrets in frontend variables, screenshots, fixtures, logs or build arguments. Use scoped keys per environment, set provider budgets and revoke unused keys.
- Use `ENABLE_MOCK_LLM=true` and `DDGS_ENABLED=false` with synthetic data for tests and screenshots. Review provider data policies before sending documents, queries or sales evidence to external services.
- Restrict access to `data/`, `logs/` and backups. Treat reports, prompts, telemetry, embeddings and uploaded files as sensitive. Validate uploads before publication. Inspect the [known limitations](docs/KNOWN_LIMITATIONS.md).
- If exposure is suspected, revoke and rotate the credential immediately. Review usage logs, notify affected owners privately and assess published Git history, forks, caches, artifacts and backups. Removing a file from the next commit leaves earlier revisions intact.
