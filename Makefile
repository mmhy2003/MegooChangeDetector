.DEFAULT_GOAL := help
.PHONY: help setup up down logs dev test lint migrate migration reset-password proxy-address try-ai backup restore

DEV := docker compose -f compose.yaml -f compose.dev.yaml
CHECK := docker compose --progress quiet -p megoo-lint -f compose.test.yaml run --rm --build --no-deps -T

help: ## Show this list
	@awk -F ':.*## ' '/^[a-z-]+:.*## / {printf "  make %-16s %s\n", $$1, $$2}' $(MAKEFILE_LIST)

setup: ## Create .env, or fill in what's missing
	@scripts/setup.sh

up: ## Build and start the app
	@scripts/up.sh

down: ## Stop the app. Your data is kept
	docker compose down

logs: ## Follow what the app is doing
	docker compose logs -f --tail 100

dev: ## Work on the app, with live reload, on http://localhost:8080
	$(DEV) up --build

test: ## Run all tests
	@scripts/test.sh

lint: ## Run all code checks
	$(CHECK) backend-tests sh -c "ruff check --no-cache . && ruff format --no-cache --check ."
	@docker compose --progress quiet -p megoo-lint -f compose.test.yaml down
	$(CHECK) frontend-tests pnpm lint
	docker build -q -t megoo-e2e-lint e2e
	docker run --rm megoo-e2e-lint npx tsc --noEmit

migrate: ## Apply database migrations (this also happens on start)
	docker compose exec api alembic upgrade head

migration: ## Create a migration from changed models: make migration name="add tags"
	@test -n "$(name)" || { echo 'Give it a name: make migration name="add tags"'; exit 1; }
	$(DEV) run --rm --build -u $$(id -u):$$(id -g) api sh -c 'alembic upgrade head && alembic revision --autogenerate -m "$$0"' "$(name)"

backup: ## Save the database and the pictures to a file in backups/
	@scripts/backup.sh

restore: ## Bring a backup back: make restore file=backups/megoo-….tar
	@yes="$(yes)" scripts/restore.sh "$(file)"

try-ai: ## Ask your default AI model 26 examples, and see how good it is. Costs a few cents if it's hosted
	docker compose exec checker python -m app.ai.examples

proxy-address: ## Show TRUSTED_PROXIES for another proxy on this computer
	@docker network inspect megoo-change-detector_edge --format '{{range .IPAM.Config}}{{.Gateway}}/32{{end}}'

reset-password: ## Choose a new password for the account
	docker compose exec api python -m app.cli reset-password
