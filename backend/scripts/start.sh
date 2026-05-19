#!/bin/bash
# Production startup script for PlantGenie Backend

set -e

echo "Starting PlantGenie Backend..."

# Wait for database to be ready
echo "Waiting for database..."
python -c "
import asyncio
import sys
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from app.config import settings

async def wait_for_db():
    engine = create_async_engine(settings.DATABASE_URL)
    for i in range(30):
        try:
            async with engine.connect() as conn:
                await conn.execute(text('SELECT 1'))
            print('Database is ready!')
            await engine.dispose()
            return True
        except Exception as e:
            print(f'Waiting for database... ({i+1}/30)')
            await asyncio.sleep(2)
    print('Database connection failed!')
    await engine.dispose()
    sys.exit(1)

asyncio.run(wait_for_db())
"

# Wait for Redis to be ready
echo "Waiting for Redis..."
python -c "
import asyncio
import sys
from redis.asyncio import from_url
from app.config import settings

async def wait_for_redis():
    redis = from_url(settings.REDIS_URL)
    for i in range(30):
        try:
            await redis.ping()
            print('Redis is ready!')
            await redis.close()
            return True
        except Exception as e:
            print(f'Waiting for Redis... ({i+1}/30)')
            await asyncio.sleep(2)
    print('Redis connection failed!')
    await redis.close()
    sys.exit(1)

asyncio.run(wait_for_redis())
"

# Run database migrations
echo "Running database migrations..."
alembic upgrade head

# Start the application
echo "Starting uvicorn server..."
exec uvicorn app.main:app \
    --host 0.0.0.0 \
    --port ${PORT:-8000} \
    --workers ${WORKERS:-1} \
    --loop uvloop \
    --http httptools \
    --log-level ${LOG_LEVEL:-info}
