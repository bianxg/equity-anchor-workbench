# Contributing

Thank you for your interest in contributing to Equity Anchor Workbench!

## Development Workflow

1. Create a Python 3.12+ virtual environment and install dev dependencies:
   ```bash
   uv venv --python 3.12 .venv
   uv pip install --python .venv/bin/python -e ".[dev]"
   ```
2. Make focused, minimal changes following the conventions in `AGENTS.md`:
   - Attach explicit `Provenance` to new valuation anchors or metrics.
   - Keep zero-CDN dependencies (`frontend/vendor/echarts.min.js`).
   - Escape untrusted external strings (`esc(...)`) before inserting into `innerHTML`.
   - Never fabricate missing financial values; surface explicit `N/A` and warnings.
3. Run verification before opening a PR:
   ```bash
   .venv/bin/pytest -v tests/
   node --check frontend/app.js
   ```
4. Never commit `.env`, API tokens, `~/.apify/auth.json`, or `data/*.db*`. Tests must always use `tmp_path`.
