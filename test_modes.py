import io
import traceback
from PIL import Image
from app.services.image.processor import image_processor

def test_image_mode(mode, size=(500, 500)):
    print(f"--- Testing mode: {mode} ---")
    try:
        # Create an image with the specified mode
        if mode == "WEBP":
            img = Image.new("RGB", size, color=(255, 100, 50))
            pixels = [(x % 256, y % 256, (x+y) % 256) for y in range(size[1]) for x in range(size[0])]
            img.putdata(pixels)
            buffer = io.BytesIO()
            img.save(buffer, format="WEBP")
        elif mode == "P":
            img = Image.new("P", size)
            palette = []
            for i in range(256):
                palette.extend((i, (256-i)//2, i*3//4))
            img.putpalette(palette)
            pixels = [y % 256 for y in range(size[1]) for x in range(size[0])]
            img.putdata(pixels)
            buffer = io.BytesIO()
            img.save(buffer, format="PNG")
        elif mode == "RGBA":
            img = Image.new("RGBA", size, color=(255, 100, 50, 150))
            pixels = [(x % 256, y % 256, (x+y) % 256, 150) for y in range(size[1]) for x in range(size[0])]
            img.putdata(pixels)
            buffer = io.BytesIO()
            img.save(buffer, format="PNG")
        else:
            img = Image.new(mode, size, color=(255, 100, 50))
            pixels = [(x % 256, y % 256, (x+y) % 256) for y in range(size[1]) for x in range(size[0])]
            img.putdata(pixels)
            buffer = io.BytesIO()
            img.save(buffer, format="JPEG")
        
        raw_bytes = buffer.getvalue()
        print(f"Original byte size: {len(raw_bytes)}")
        
        # Preprocess
        processed, mime_type, original_size = image_processor.validate_and_preprocess(raw_bytes)
        print(f"Preprocess successful: mime={mime_type}, size={len(processed)}")
        
        # Verify processed image can be opened and is RGB
        processed_img = Image.open(io.BytesIO(processed))
        print(f"Processed image mode: {processed_img.mode}")
    except Exception as e:
        print(f"FAILED for mode {mode}:")
        traceback.print_exc()

if __name__ == "__main__":
    test_image_mode("RGB")
    test_image_mode("RGBA")
    test_image_mode("P")
    test_image_mode("WEBP")
