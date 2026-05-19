#!/usr/bin/env python3
"""Create an admin user for testing."""

import asyncio
import sys
from pathlib import Path

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from app.core.database import AsyncSessionLocal
from app.core.security import get_password_hash
from app.models.user import User, UserTier


async def create_admin(email: str, password: str, name: str = "Admin"):
    """Create an admin/test user."""
    print(f"Creating user: {email}")

    async with AsyncSessionLocal() as session:
        # Check if user exists
        from sqlalchemy import select
        result = await session.execute(select(User).where(User.email == email))
        existing = result.scalar_one_or_none()

        if existing:
            print(f"User {email} already exists!")
            return

        user = User(
            email=email,
            name=name,
            password_hash=get_password_hash(password),
            tier=UserTier.PREMIUM.value,  # Give admin premium access
            auth_provider="email",
        )

        session.add(user)
        await session.commit()
        await session.refresh(user)

        print(f"Created user: {user.email} (ID: {user.id})")
        return user


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("Usage: python create_admin.py <email> <password> [name]")
        sys.exit(1)

    email = sys.argv[1]
    password = sys.argv[2]
    name = sys.argv[3] if len(sys.argv) > 3 else "Admin"

    asyncio.run(create_admin(email, password, name))
