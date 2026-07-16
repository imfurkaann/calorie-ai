import os
import asyncio
import io
from PIL import Image
from app.core.config import settings
from app.services.image.processor import image_processor
from app.services.ai.vision_service import vision_service

async def test_vision_call(mode, format_name, size=(400, 400)):
    print(f"\n===========================================")
    print(f"Testing image mode={mode}, format={format_name}")
    print(f"===========================================")
    
    # Create image
    if mode == "P":
        img = Image.new("P", size)
        palette = []
        for i in range(256):
            palette.extend((i, (256-i)//2, i*3//4))
        img.putpalette(palette)
        pixels = [y % 256 for y in range(size[1]) for x in range(size[0])]
        img.putdata(pixels)
    elif mode == "RGBA":
        img = Image.new("RGBA", size, color=(100, 200, 50, 150))
        pixels = [(x % 256, y % 256, (x+y) % 256, 150) for y in range(size[1]) for x in range(size[0])]
        img.putdata(pixels)
    else:
        # Create an image that looks like a plate of food (simple colored circles) so the model recognizes it
        img = Image.new("RGB", size, color=(240, 240, 240))
        from PIL import ImageDraw
        draw = ImageDraw.Draw(img)
        # Draw a plate
        draw.ellipse([50, 50, 350, 350], fill=(220, 220, 220), outline=(200, 200, 200), width=3)
        # Draw some food (orange circle, green circle, red circle)
        draw.ellipse([100, 100, 200, 200], fill=(255, 100, 0)) # Carrot/Orange
        draw.ellipse([200, 150, 300, 250], fill=(0, 200, 100)) # Broccoli/Green
        draw.ellipse([150, 200, 250, 300], fill=(255, 0, 50)) # Tomato/Red
        
    buffer = io.BytesIO()
    img.save(buffer, format=format_name)
    raw_bytes = buffer.getvalue()
    
    # 1. Preprocess
    try:
        processed_bytes, mime_type, original_size = image_processor.validate_and_preprocess(raw_bytes)
        print(f"Preprocessing succeeded. Size={len(processed_bytes)}, mime={mime_type}")
    except Exception as e:
        print(f"Preprocessing FAILED: {e}")
        return

    # 2. Analyze
    try:
        analysis, usage = await vision_service.analyze_image(
            image_bytes=processed_bytes,
            image_mime_type=mime_type,
            image_size_bytes=original_size,
            language="tr"
        )
        print("Analysis succeeded!")
        print(f"Model used: {usage.get('model_used')}")
        print(f"Is food image: {analysis.is_food_image}")
        print(f"Detected foods: {[food.food_name for food in analysis.detected_foods]}")
    except Exception as e:
        print("Analysis FAILED:")
        print(e)

async def main():
    # Setup keys
    os.environ["OPENAI_API_KEY"] = settings.OPENAI_API_KEY
    if settings.GEMINI_API_KEY:
        os.environ["GEMINI_API_KEY"] = settings.GEMINI_API_KEY
        
    await test_vision_call("RGB", "JPEG")
    await test_vision_call("RGBA", "PNG")
    await test_vision_call("P", "PNG")
    await test_vision_call("RGB", "WEBP")

if __name__ == "__main__":
    asyncio.run(main())
