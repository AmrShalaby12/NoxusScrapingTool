.DEFAULT_GOAL := help

.PHONY: help up down build test lint seed logs

help:
	@echo "make up | down | build | test | lint | seed | logs"

up:
	docker compose --env-file .env up --build

down:
	docker compose --env-file .env down --remove-orphans

build:
	docker compose --env-file .env build

test:
	docker compose --env-file .env run --rm api pytest && docker compose --env-file .env run --rm web npm run test

lint:
	docker compose --env-file .env run --rm api sh -c "ruff check . && mypy core config" && docker compose --env-file .env run --rm web npm run lint

seed:
	docker compose --env-file .env exec api python manage.py seed_demo

logs:
	docker compose --env-file .env logs -f

