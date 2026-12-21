PYTHON ?= python
.PHONY: setup up down restart migrate seed dbt test lint format logs
setup:
	$(PYTHON) scripts/setup.py
up: setup
	docker compose up -d --build --wait
down:
	docker compose down
restart:
	docker compose restart api
migrate seed: setup
	docker compose run --rm --build init
dbt: setup
	docker compose run --rm --build dbt
test: up
	docker compose run --rm --build --no-deps test
lint:
	docker compose run --rm --build --no-deps test ruff check --no-cache .
format:
	cd apps/backend && uv run --locked ruff format .
logs:
	docker compose logs -f api init
