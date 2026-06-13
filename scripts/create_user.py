#!/usr/bin/env python3
"""
CaloriAI — Create Test User Script
====================================
Generates a new user with a PRO plan, initializes the database tables if they do not exist,
and outputs a raw API key to be used in the Frontend Test Panel.

Usage: python scripts/create_user.py
"""

import asyncio
import os
import sys

# Add project root to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


async def main():
    print("\n" + "="*60)
    print("  [CaloriAI] User & API Key Generator")
    print("="*60 + "\n")

    if not os.path.exists(".env"):
        print("X .env file not found! Please create it first.")
        return

    try:
        from app.db.base import init_db, AsyncSessionFactory
        from app.db.models import User, UserPlan
        from app.core.security import generate_api_key, hash_secret
    except Exception as e:
        print(f"X Error loading application modules: {e}")
        return

    # Try to initialize the database tables if they do not exist
    print("... Ensuring database tables are created...")
    try:
        await init_db()
        print("[OK] Database tables checked/initialized.")
    except Exception as e:
        print(f"Database initialization warning: {e}")
        print("   (Proceeding anyway, assuming tables already exist.)")

    # Generate API key
    api_key = generate_api_key()
    api_key_hash = hash_secret(api_key)
    
    # Prefix is extracted from the generated key
    prefix = api_key[:12]

    # Create the user
    try:
        async with AsyncSessionFactory() as session:
            user = User(
                api_key_hash=api_key_hash,
                api_key_prefix=prefix,
                plan=UserPlan.PRO,
                daily_limit=500,
                is_active=True
            )
            session.add(user)
            await session.commit()
            
        print("\n" + "="*60)
        print("TEST USER CREATED SUCCESSFULLY!")
        print("="*60)
        print(f"X-API-Key:  {api_key}")
        print(f"Prefix:     {prefix}")
        print(f"Plan:       PRO")
        print(f"Limit:      500 requests/day")
        print("="*60)
        print("Copy the X-API-Key above and paste it into the header field in your frontend!")
        print("="*60 + "\n")
    except Exception as e:
        print(f"X Failed to create user in database: {e}")


if __name__ == "__main__":
    asyncio.run(main())
