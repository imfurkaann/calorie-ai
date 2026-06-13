#!/usr/bin/env python3
"""
CaloriAI — Quick Start Script
================================
Run this script to verify your setup and generate an API key for testing.

Usage: python scripts/quickstart.py
"""

import asyncio
import os
import sys

# Add project root to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


async def main():
    print("\n" + "="*60)
    print("  🥗 CaloriAI — Quick Start Setup")
    print("="*60 + "\n")

    # Check .env file
    if not os.path.exists(".env"):
        print("❌ .env file not found!")
        print("   Copy .env.example to .env and fill in your API keys.\n")
        print("   cp .env.example .env")
        return

    print("✅ .env file found")

    # Load settings
    try:
        from app.core.config import settings
        print(f"✅ Configuration loaded (env: {settings.APP_ENV})")
    except Exception as e:
        print(f"❌ Configuration error: {e}")
        return

    # Check required API keys
    if settings.OPENAI_API_KEY.startswith("sk-..."):
        print("⚠️  OPENAI_API_KEY not set — AI analysis will not work")
    else:
        print(f"✅ OpenAI API key configured ({settings.OPENAI_API_KEY[:12]}...)")

    if settings.USDA_API_KEY == "DEMO_KEY":
        print("⚠️  USDA_API_KEY using DEMO_KEY (limited rate). Get a free key at https://fdc.nal.usda.gov/")
    else:
        print(f"✅ USDA API key configured")

    # Generate a test API key
    from app.core.security import generate_api_key, hash_secret
    api_key = generate_api_key()
    api_key_hash = hash_secret(api_key)

    print("\n" + "-"*60)
    print("📋 Test API Key (use this in X-API-Key header):")
    print(f"\n   {api_key}\n")
    print("   ⚠️  This key is for reference only — store it in your DB.")
    print("-"*60)

    print("\n🚀 Next Steps:")
    print("   1. Start Docker services: docker-compose up -d")
    print("   2. Run migrations:        .venv\\Scripts\\alembic upgrade head")
    print("   3. Start API:             .venv\\Scripts\\uvicorn app.main:app --reload")
    print("   4. Start Celery worker:   .venv\\Scripts\\celery -A app.tasks.celery_app worker -l info")
    print("   5. Open API docs:         http://localhost:8000/docs")
    print("\n")


if __name__ == "__main__":
    asyncio.run(main())
