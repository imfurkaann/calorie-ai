"""
CaloriAI — Image Processor Unit Tests
"""

import io
import pytest
from PIL import Image

from app.services.image.processor import ImageProcessor, _detect_mime_from_bytes
from app.core.exceptions import ImageValidationError
from app.core.config import settings


def create_test_jpeg(width=400, height=300) -> bytes:
    """Create a valid JPEG image large enough to pass the 1KB minimum check."""
    img = Image.new("RGB", (width, height), color=(255, 100, 50))
    # Add some variation so the file isn't trivially compressed to near-zero
    for x in range(0, width, 20):
        for y in range(0, height, 20):
            img.putpixel((x, y), (x % 256, y % 256, (x + y) % 256))
    buffer = io.BytesIO()
    img.save(buffer, format="JPEG", quality=85)
    return buffer.getvalue()


def create_test_png(width=400, height=300) -> bytes:
    """Create a valid PNG image large enough to pass the 1KB minimum check."""
    img = Image.new("RGBA", (width, height), color=(255, 100, 50, 200))
    for x in range(0, width, 20):
        for y in range(0, height, 20):
            img.putpixel((x, y), (x % 256, y % 256, (x + y) % 256, 200))
    buffer = io.BytesIO()
    img.save(buffer, format="PNG")
    return buffer.getvalue()


class TestMimeDetection:
    def test_detects_jpeg(self):
        jpeg_bytes = create_test_jpeg()
        assert _detect_mime_from_bytes(jpeg_bytes) == "image/jpeg"

    def test_detects_png(self):
        png_bytes = create_test_png()
        assert _detect_mime_from_bytes(png_bytes) == "image/png"

    def test_returns_none_for_invalid(self):
        assert _detect_mime_from_bytes(b"not an image") is None

    def test_returns_none_for_empty(self):
        assert _detect_mime_from_bytes(b"") is None


class TestImageProcessor:
    def setup_method(self):
        self.processor = ImageProcessor()

    def test_valid_jpeg_passes(self):
        jpeg_bytes = create_test_jpeg()
        processed, mime, original_size = self.processor.validate_and_preprocess(jpeg_bytes)
        assert mime == "image/jpeg"
        assert len(processed) > 0
        assert original_size == len(jpeg_bytes)

    def test_valid_png_converted_to_jpeg(self):
        png_bytes = create_test_png()
        processed, mime, _ = self.processor.validate_and_preprocess(png_bytes)
        assert mime == "image/jpeg"

    def test_too_small_file_rejected(self):
        with pytest.raises(ImageValidationError) as exc_info:
            self.processor.validate_and_preprocess(b"tiny")
        assert "küçük" in exc_info.value.message.lower() or "small" in exc_info.value.message.lower()

    def test_invalid_format_rejected(self):
        with pytest.raises(ImageValidationError):
            self.processor.validate_and_preprocess(b"x" * 2000)  # Random data

    def test_large_image_is_resized(self):
        """Images larger than max dimension should be resized."""
        large_img = Image.new("RGB", (2000, 2000), color=(100, 200, 150))
        buffer = io.BytesIO()
        large_img.save(buffer, format="JPEG")
        large_bytes = buffer.getvalue()

        processed, _, _ = self.processor.validate_and_preprocess(large_bytes)

        # Check output is smaller
        output_img = Image.open(io.BytesIO(processed))
        assert max(output_img.width, output_img.height) <= settings.IMAGE_RESIZE_MAX_DIMENSION

    def test_exif_is_stripped(self):
        """Processed images should have no EXIF metadata."""
        jpeg_bytes = create_test_jpeg()
        processed, _, _ = self.processor.validate_and_preprocess(jpeg_bytes)
        output_img = Image.open(io.BytesIO(processed))
        exif = output_img.getexif()
        assert len(exif) == 0
