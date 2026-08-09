SHELL := /bin/bash
UV ?= uv

.PHONY: bootstrap check format test run-api run-tui seed-demo compose-up compose-down build-apk install-cli clean

bootstrap:
	command -v $(UV) >/dev/null || { echo "Install uv: https://docs.astral.sh/uv/"; exit 1; }
	$(UV) sync --all-extras
	$(UV) run ascend init

check:
	$(UV) run ruff format --check .
	$(UV) run ruff check .
	$(UV) run mypy src

format:
	$(UV) run ruff format .
	$(UV) run ruff check --fix .

test:
	$(UV) run pytest

run-api:
	$(UV) run ascend api

run-tui:
	$(UV) run ascend tui

seed-demo:
	$(UV) run ascend seed-demo

build-apk:
	./scripts/build_signed_apk.sh

install-cli:
	./scripts/install_cli.sh

compose-up:
	docker compose --profile local-ai --profile sync up -d

compose-down:
	docker compose --profile local-ai --profile sync down

clean:
	rm -rf .ascend .pytest_cache .mypy_cache .ruff_cache
