import io
from PIL import Image

def test_exif_strip():
    # 1. Create a dummy image with EXIF data
    img = Image.new("RGB", (100, 100), color=(255, 0, 0))
    exif = img.getexif()
    exif[0x0112] = 1 # Orientation
    exif[0x010e] = "Test Image Description"
    
    # Save with EXIF
    buf_with_exif = io.BytesIO()
    img.save(buf_with_exif, format="JPEG", exif=exif)
    bytes_with_exif = buf_with_exif.getvalue()
    print(f"Saved with EXIF: size={len(bytes_with_exif)}")
    
    # Read back and verify EXIF is present
    img_read = Image.open(io.BytesIO(bytes_with_exif))
    has_exif_init = len(img_read.getexif()) > 0
    print(f"Has EXIF after load: {has_exif_init}")
    
    # 2. Save WITHOUT passing exif parameter
    buf_no_exif = io.BytesIO()
    img_read.save(buf_no_exif, format="JPEG")
    bytes_no_exif = buf_no_exif.getvalue()
    
    # Read back and verify EXIF is stripped
    img_no_exif_read = Image.open(io.BytesIO(bytes_no_exif))
    has_exif_after_save = len(img_no_exif_read.getexif()) > 0
    print(f"Has EXIF after save without exif param: {has_exif_after_save}")
    
    # 3. Convert to RGB and save
    buf_conv = io.BytesIO()
    img_read.convert("RGB").save(buf_conv, format="JPEG")
    bytes_conv = buf_conv.getvalue()
    
    img_conv_read = Image.open(io.BytesIO(bytes_conv))
    has_exif_after_conv = len(img_conv_read.getexif()) > 0
    print(f"Has EXIF after convert to RGB and save: {has_exif_after_conv}")

if __name__ == "__main__":
    test_exif_strip()
