PY ?= python

.PHONY: test lint seed run web live

test:
	$(PY) -m pytest

lint:
	$(PY) -m ruff check .

seed:
	$(PY) scripts/seed_demo.py

run:
	$(PY) -m analyst.api.main

web:
	cd web && npm install && npm run build

live:
	$(PY) -m pytest -m live
