import os
import asyncio
from app.core.config import settings
from litellm import completion

async def check_api():
    print(f"Primary Model: {settings.AI_PRIMARY_MODEL}")
    print(f"Fallback Model: {settings.AI_FALLBACK_MODEL}")
    print(f"OpenAI Key: {settings.OPENAI_API_KEY[:10]}...{settings.OPENAI_API_KEY[-10:] if len(settings.OPENAI_API_KEY) > 10 else ''}")
    print(f"Gemini Key: {settings.GEMINI_API_KEY}")
    
    # Configure environment
    os.environ["OPENAI_API_KEY"] = settings.OPENAI_API_KEY
    if settings.GEMINI_API_KEY:
        os.environ["GEMINI_API_KEY"] = settings.GEMINI_API_KEY
        
    try:
        print("\nCalling primary model (GPT-4o) with simple text prompt...")
        response = completion(
            model=settings.AI_PRIMARY_MODEL,
            messages=[{"role": "user", "content": "Hello"}],
            timeout=10
        )
        print("Success!")
        print(response)
    except Exception as e:
        print("Failed to call primary model:")
        print(e)
        
    try:
        print("\nCalling fallback model (Gemini 1.5 Pro) with simple text prompt...")
        response = completion(
            model=settings.AI_FALLBACK_MODEL,
            messages=[{"role": "user", "content": "Hello"}],
            timeout=10
        )
        print("Success!")
        print(response)
    except Exception as e:
        print("Failed to call fallback model:")
        print(e)

if __name__ == "__main__":
    asyncio.run(check_api())
