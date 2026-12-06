.PHONY: dev lint typecheck test e2e migrate migration seed api-types api-types-check

dev:
	docker compose --profile app up --build

lint:
	cd Backend && uv run ruff check . && uv run ruff format --check . && uv run lint-imports
	cd Frontend && pnpm lint

typecheck:
	cd Backend && uv run mypy app
	cd Frontend && pnpm typecheck

test:
	cd Backend && uv run pytest
	cd Frontend && pnpm test

e2e:
	docker compose -f docker-compose.yml -f docker-compose.e2e.yml up -d
	cd Frontend && pnpm test:e2e

migrate:
	cd Backend && uv run alembic upgrade head

migration:
	cd Backend && uv run alembic revision --autogenerate -m "$(m)"

seed:
	cd Backend && uv run python -m app.scripts.seed

api-types:
	cd Frontend && pnpm api:types

api-types-check:
	cd Frontend && pnpm api:types:check
