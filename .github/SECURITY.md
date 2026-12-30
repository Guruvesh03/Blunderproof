# Security Policy

## Local-First Key Handling

Blunderproof is designed to run locally on your machine. Optional LLM API keys (`GROQ_API_KEY`, `CEREBRAS_API_KEY`, `GEMINI_API_KEY`, `OPENROUTER_API_KEY`) live only in your local `.env` file and are read exclusively by the Python backend. Keys are never sent to the frontend bundle or committed to Git.

Do not commit:
- `.env` or `.env.production`
- `backend/config/providers.toml`
- `data/*.db`
- engine binaries

Run `python scripts/check_secrets.py` before opening a pull request.

## Reporting a Vulnerability

If you find a security issue (for example, accidental secret exposure, CORS misconfiguration, or command injection in the UCI/PGN pipeline), please do **not** open a public issue with exploit details.

Instead, report it privately via GitHub Security Advisories for this repository (or contact the repository maintainer directly once contact details are published in `README.md`). Include reproduction steps and affected file paths.

## Supported Versions

Only the latest `v1.0.x` release and default branch are maintained. The experimental hosted deployment mode (`docs/DEPLOY.md`) is not deployed or audited for public multi-tenant use.
