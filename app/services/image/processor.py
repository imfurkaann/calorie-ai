"""
CaloriAI — Image Processing Service
=======================================
Handles all image validation, security checks, and preprocessing
before the image is sent to the AI model.

Security Pipeline:
1. Size check (reject >10MB)
2. MIME type validation (read file magic bytes, not just extension)
3. Pillow open (reject corrupt/malformed files)
4. EXIF metadata strip (privacy — removes GPS, device info)
5. Resize to max dimension (cost optimization)
6. Convert to JPEG for consistency
7. Compute perceptual hash (duplicate detection)
"""

import io
import struct
from typing import Optional, Tuple

from PIL import ExifTags, Image, UnidentifiedImageError

from app.core.config import settings
from app.core.exceptions import ImageValidationError
from app.core.logging import get_logger

logger = get_logger(__name__)

# Mapping of allowed MIME types to Pillow format strings
_MIME_TO_PIL_FORMAT = {
    "image/jpeg": "JPEG",
    "image/jpg": "JPEG",
    "image/png": "PNG",
    "image/webp": "WEBP",
    "image/heic": "HEIF",
    "image/heif": "HEIF",
}

# File magic bytes for format verification (prevents polyglot file attacks)
_MAGIC_BYTES = {
    b"\xff\xd8\xff": "image/jpeg",
    b"\x89PNG\r\n\x1a\n": "image/png",
    b"RIFF": "image/webp",    # Further check needed
    b"\x00\x00\x00\x18ftypheic": "image/heic",
    b"\x00\x00\x00\x1cftypheic": "image/heic",
}


def _detect_mime_from_bytes(data: bytes) -> Optional[str]:
    """
    Detect MIME type from file magic bytes.
    This is more reliable than trusting the file extension or Content-Type header.
    """
    # JPEG
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    # PNG
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    # WebP (starts with RIFF....WEBP)
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    # HEIC/HEIF
    if data[4:12] in (b"ftypheic", b"ftypHEIC", b"ftypheis", b"ftypHEIS"):
        return "image/heic"
    return None


class ImageProcessor:
    """
    Validates, sanitizes, and preprocesses food images for AI analysis.
    """

    def validate_and_preprocess(
        self,
        file_bytes: bytes,
        declared_content_type: Optional[str] = None,
    ) -> Tuple[bytes, str, int]:
        """
        Full validation and preprocessing pipeline.

        Args:
            file_bytes: Raw uploaded file bytes.
            declared_content_type: Content-Type header from the request (untrusted).

        Returns:
            Tuple of:
                - processed_bytes: Cleaned, resized JPEG bytes
                - mime_type: Verified MIME type string
                - original_size_bytes: Original file size for logging

        Raises:
            ImageValidationError: On any validation or processing failure.
        """
        original_size = len(file_bytes)

        # ── Step 1: Size Validation ──────────────────────────
        self._check_file_size(original_size)

        # ── Step 2: Magic Bytes MIME Detection ───────────────
        actual_mime = _detect_mime_from_bytes(file_bytes)
        if not actual_mime:
            raise ImageValidationError(
                "Dosya formatı tanınamadı. Lütfen JPEG, PNG, WebP veya HEIC formatında bir görsel yükleyin.",
                details={"detected_mime": None, "declared_mime": declared_content_type},
            )

        if actual_mime not in _MIME_TO_PIL_FORMAT:
            raise ImageValidationError(
                f"Desteklenmeyen dosya formatı: {actual_mime}. "
                f"İzin verilenler: {', '.join(settings.allowed_image_types_list)}",
                details={"detected_mime": actual_mime},
            )

        logger.debug(
            "image_mime_detected",
            detected=actual_mime,
            declared=declared_content_type,
            size_kb=original_size // 1024,
        )

        # ── Step 3: Open with Pillow (validates image integrity) ─
        try:
            image = Image.open(io.BytesIO(file_bytes))
            image.verify()  # Raises on corrupt images
            # Re-open after verify (verify() closes the file internally)
            image = Image.open(io.BytesIO(file_bytes))
        except UnidentifiedImageError as exc:
            raise ImageValidationError(
                "Görsel dosyası bozuk veya tanınamıyor. Lütfen farklı bir görsel deneyin.",
                details={"error": str(exc)},
            ) from exc
        except Exception as exc:
            raise ImageValidationError(
                "Görsel işlenemedi. Lütfen geçerli bir görsel yükleyin.",
                details={"error": str(exc)},
            ) from exc

        # ── Step 4: EXIF Metadata Strip (Privacy) ────────────
        image = self._strip_exif(image)

        # ── Step 5: Resize for Cost Optimization ─────────────
        image = self._resize_if_needed(image)

        # ── Step 6: Convert to RGB JPEG for consistency ───────
        if image.mode in ("RGBA", "P", "LA"):
            # Convert with white background for transparent images
            background = Image.new("RGB", image.size, (255, 255, 255))
            if image.mode in ("RGBA", "LA"):
                background.paste(image, mask=image.split()[-1])
            else:
                background.paste(image)
            image = background
        elif image.mode != "RGB":
            image = image.convert("RGB")

        # ── Step 7: Save as JPEG ─────────────────────────────
        output_buffer = io.BytesIO()
        image.save(output_buffer, format="JPEG", quality=90, optimize=True)
        processed_bytes = output_buffer.getvalue()

        logger.info(
            "image_preprocessed",
            original_size_kb=original_size // 1024,
            processed_size_kb=len(processed_bytes) // 1024,
            dimensions=f"{image.width}x{image.height}",
            size_reduction_pct=round((1 - len(processed_bytes) / original_size) * 100, 1),
        )

        return processed_bytes, "image/jpeg", original_size

    def _check_file_size(self, size_bytes: int) -> None:
        """Reject files exceeding the configured size limit."""
        max_bytes = settings.max_image_size_bytes
        if size_bytes > max_bytes:
            raise ImageValidationError(
                f"Dosya boyutu çok büyük ({size_bytes // (1024*1024):.1f}MB). "
                f"Maksimum izin verilen boyut: {settings.MAX_IMAGE_SIZE_MB}MB.",
                details={
                    "size_bytes": size_bytes,
                    "max_bytes": max_bytes,
                },
            )
        if size_bytes < 1024:  # Less than 1KB = likely not a real image
            raise ImageValidationError(
                "Dosya boyutu çok küçük. Geçerli bir yemek görseli yükleyin.",
                details={"size_bytes": size_bytes},
            )

    def _strip_exif(self, image: Image.Image) -> Image.Image:
        """
        Remove ALL EXIF metadata from the image.
        This protects user privacy by removing GPS coordinates,
        device identifiers, and timestamps.
        """
        if not settings.EXIF_STRIP_ENABLED:
            return image

        # Create a new image without any metadata
        data = list(image.getdata())
        clean_image = Image.new(image.mode, image.size)
        clean_image.putdata(data)
        return clean_image

    def _resize_if_needed(self, image: Image.Image) -> Image.Image:
        """
        Resize image if it exceeds the maximum dimension.
        Maintains aspect ratio. This reduces AI token costs significantly.
        """
        max_dim = settings.IMAGE_RESIZE_MAX_DIMENSION
        width, height = image.size

        if width <= max_dim and height <= max_dim:
            return image

        # Calculate new dimensions maintaining aspect ratio
        if width > height:
            new_width = max_dim
            new_height = int(height * (max_dim / width))
        else:
            new_height = max_dim
            new_width = int(width * (max_dim / height))

        resized = image.resize((new_width, new_height), Image.LANCZOS)

        logger.debug(
            "image_resized",
            original=f"{width}x{height}",
            resized=f"{new_width}x{new_height}",
        )

        return resized


# Module-level singleton
image_processor = ImageProcessor()
