.PHONY: up down logs test lint eval bench migrate

up:
	docker compose up --build -d

down:
	docker compose down

logs:
	docker compose logs -f

migrate:
	uv run --directory backend alembic upgrade head
	uv run --directory backend python -m docflow.db.init_checkpoints

lint:
	uv run --directory backend ruff check src tests
	uv run --directory backend ruff format --check src tests
	uv run --directory backend mypy src tests
	npm --prefix frontend run lint
	npm --prefix frontend run typecheck

test:
	uv run --directory backend pytest
	npm --prefix frontend test

eval:
	uv run --directory backend python ../evals/generate_dataset.py
	uv run --directory backend python ../evals/run_eval.py

bench:
	uv run --directory backend python ../bench/run_all.py
