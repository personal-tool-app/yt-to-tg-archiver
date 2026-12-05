.PHONY: dev test lint fmt build up down restart logs ps update-ytdlp hash-password verify-telegram backup

dev:
	uvicorn app.main:app --host 127.0.0.1 --port 8080 --workers 1

test:
	pytest -q

lint:
	ruff check . && ruff format --check .

fmt:
	ruff check --fix . && ruff format .

build:
	docker compose build

up:
	docker compose up -d

down:
	docker compose down

restart:
	docker compose restart archiver

logs:
	docker compose logs -f --tail=100

ps:
	docker compose ps

update-ytdlp:
	docker compose build --no-cache --pull archiver && docker compose up -d archiver

hash-password:
	docker compose run --rm --entrypoint python archiver -m app.cli hash-password

verify-telegram:
	docker compose run --rm --entrypoint python archiver -m app.cli verify-telegram

backup:
	docker compose exec -T archiver python -m app.cli backup-db
