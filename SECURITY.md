# Security Policy

## Never Commit Secrets

Do **not** open issues or pull requests containing:
- `.env` files
- `APIFY_TOKEN`, `OPENAI_API_KEY`, `FINNHUB_API_KEY`, `FMP_API_KEY`
- `~/.apify/auth.json`
- Runtime SQLite databases (`data/*.db*`)

## Reporting a Vulnerability

If you discover a security vulnerability (such as XSS in the frontend, path traversal, or unintended credential exposure), please report it privately to the repository maintainer via GitHub Security Advisories instead of posting sensitive details in a public issue.
