#!/bin/bash
# Development startup script for PlantGenie Backend

set -e

echo "Starting PlantGenie Backend (Development Mode)..."

# Check if virtual environment exists
if [ ! -d "venv" ]; then
    echo "Creating virtual environment..."
    python -m venv venv
fi

# Activate virtual environment
source venv/bin/activate

# Install dependencies
echo "Installing dependencies..."
pip install -r requirements.txt

# Create .env file if it doesn't exist
if [ ! -f ".env" ]; then
    echo "Creating .env file from .env.example..."
    cp .env.example .env
    echo "Please update .env with your configuration!"
fi

# Wait for services (if using docker-compose for MySQL/Redis)
if [ "$WAIT_FOR_SERVICES" = "true" ]; then
    echo "Waiting for database..."
    sleep 5
fi

# Run database migrations
echo "Running database migrations..."
alembic upgrade head

# Optionally seed the database
if [ "$SEED_DATABASE" = "true" ]; then
    echo "Seeding database with plants..."
    python scripts/seed_plants.py
fi

# Start the application with hot reload
echo "Starting uvicorn server with hot reload..."
uvicorn app.main:app \
    --host 0.0.0.0 \
    --port ${PORT:-8000} \
    --reload \
    --reload-dir app \
    --log-level debug
