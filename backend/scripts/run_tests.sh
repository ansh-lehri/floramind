#!/bin/bash
# Test runner script for PlantGenie Backend

set -e

echo "Running PlantGenie Backend Tests..."

# Activate virtual environment if it exists
if [ -d "venv" ]; then
    source venv/bin/activate
fi

# Install test dependencies
pip install pytest pytest-asyncio pytest-cov httpx aiosqlite

# Set test environment
export APP_ENV=testing
export DATABASE_URL="sqlite+aiosqlite:///./test.db"
export REDIS_URL="redis://localhost:6379/1"
export JWT_SECRET="test-secret-key-for-testing-only"

# Run tests with coverage
echo "Running tests with coverage..."
pytest tests/ \
    -v \
    --cov=app \
    --cov-report=term-missing \
    --cov-report=html:coverage_report \
    --asyncio-mode=auto \
    "$@"

# Clean up test database
rm -f test.db

echo "Tests completed! Coverage report available at coverage_report/index.html"
