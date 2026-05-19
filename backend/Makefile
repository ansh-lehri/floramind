# PlantGenie Backend Makefile

.PHONY: help install dev test lint format migrate seed docker-up docker-down clean

help:
	@echo "PlantGenie Backend - Available commands:"
	@echo ""
	@echo "  make install     - Install dependencies"
	@echo "  make dev         - Start development server"
	@echo "  make test        - Run tests with coverage"
	@echo "  make lint        - Run linting checks"
	@echo "  make format      - Format code with black and isort"
	@echo "  make migrate     - Run database migrations"
	@echo "  make seed        - Seed database with plants"
	@echo "  make docker-up   - Start Docker containers"
	@echo "  make docker-down - Stop Docker containers"
	@echo "  make clean       - Clean up temporary files"

install:
	pip install -r requirements.txt

dev:
	./scripts/start-dev.sh

test:
	./scripts/run_tests.sh

lint:
	ruff check app tests
	mypy app --ignore-missing-imports

format:
	black app tests
	isort app tests
	ruff check --fix app tests

migrate:
	alembic upgrade head

migrate-new:
	@read -p "Migration message: " msg; \
	alembic revision --autogenerate -m "$$msg"

seed:
	python scripts/seed_plants.py

docker-up:
	docker-compose -f docker/docker-compose.yml up -d

docker-down:
	docker-compose -f docker/docker-compose.yml down

docker-logs:
	docker-compose -f docker/docker-compose.yml logs -f

docker-build:
	docker-compose -f docker/docker-compose.yml build

docker-prod-up:
	docker-compose -f docker/docker-compose.prod.yml up -d

docker-prod-down:
	docker-compose -f docker/docker-compose.prod.yml down

shell:
	python -c "from app.main import app; import code; code.interact(local={'app': app})"

clean:
	rm -rf __pycache__
	rm -rf app/__pycache__
	rm -rf tests/__pycache__
	rm -rf .pytest_cache
	rm -rf .coverage
	rm -rf coverage_report
	rm -rf test.db
	rm -rf .ruff_cache
	rm -rf .mypy_cache
	find . -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null || true
	find . -type f -name "*.pyc" -delete 2>/dev/null || true

# Database operations
db-reset:
	alembic downgrade base
	alembic upgrade head
	python scripts/seed_plants.py

# Create admin user
create-admin:
	python scripts/create_admin.py
