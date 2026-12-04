# Developer entry points. `make run` is the one command that builds and runs the demo.

IMAGE ?= yubi-ive:local

.DEFAULT_GOAL := help
.PHONY: help run run-export test test-fast test-slow lint typecheck check

help: ## Show available targets
	@grep -E '^[a-zA-Z_-]+:.*## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*## "}; {printf "  %-12s %s\n", $$1, $$2}'

run: ## Build the container and run the end-to-end demo
	docker build -t $(IMAGE) .
	docker run --rm $(IMAGE)

run-export: ## Same as run, writing outputs to ./out on the host
	mkdir -p out
	docker build -t $(IMAGE) .
	docker run --rm --user $$(id -u):$$(id -g) -v "$$(pwd)/out:/app/out" $(IMAGE)

test: ## Run the test suite (fast and slow)
	uv run pytest -q

test-fast: ## Run the tests not marked slow
	uv run pytest -q -m "not slow"

test-slow: ## Run the slow integration tests
	uv run pytest -q -m slow

lint: ## Lint and check formatting
	uv run ruff check .
	uv run ruff format --check .

typecheck: ## Type-check src
	uv run mypy src

check: lint typecheck test ## Run lint, typecheck and tests
