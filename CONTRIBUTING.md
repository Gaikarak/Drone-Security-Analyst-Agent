# Contributing

```bash
pip install -r requirements-dev.txt ruff pre-commit
cd web && npm ci   # only for the UI
pre-commit install          # optional: runs the hooks on each commit
ruff check . && python -m pytest
```

- Work on a branch (this repository's default branch is `dev`) and open a pull request; CI must pass.
- A bug fix starts with a failing test that reproduces it.
- Commit messages are imperative and say why.
- Do not hand-edit `docs/proof/` outputs; regenerate them from a real run.
