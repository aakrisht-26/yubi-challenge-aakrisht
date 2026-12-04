# Developer entry points. `make run` is the one command that builds and runs the demo.

IMAGE ?= yubi-ive:local

.DEFAULT_GOAL := help
.PHONY: help run run-export evaluate test test-fast test-slow lint typecheck check

help: ## Show available targets
	@grep -E '^[a-zA-Z_-]+:.*## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*## "}; {printf "  %-12s %s\n", $$1, $$2}'

run: ## Build the container and run the end-to-end demo
	docker build -t $(IMAGE) .
	docker run --rm $(IMAGE)

run-export: ## Same as run, writing outputs to ./out on the host
	mkdir -p out
	docker build -t $(IMAGE) .
	docker run --rm --user $$(id -u):$$(id -g) -v "$$(pwd)/out:/app/out" $(IMAGE)

evaluate: ## Value your data in the container: make evaluate DATA=/path/to/data ASOF=YYYY-MM-DD
	mkdir -p out
	docker build -t $(IMAGE) .
	docker run --rm --user $$(id -u):$$(id -g) -v "$(DATA):/data:ro" -v "$$(pwd)/out:/app/out" $(IMAGE) value --data /data --asof $(ASOF) --out /app/out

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
