"""Secure image validation and accuracy-preserving preprocessing."""

import io
from typing import Optional, Tuple

from PIL import Image, ImageOps, UnidentifiedImageError

from app.core.config import settings
from app.core.exceptions import ImageValidationError
from app.core.logging import get_logger

logger = get_logger(__name__)

try:
    from pillow_heif import register_heif_opener

    register_heif_opener()
    _HEIF_AVAILABLE = True
except ImportError:
    _HEIF_AVAILABLE = False

Image.MAX_IMAGE_PIXELS = settings.IMAGE_MAX_PIXELS

_ALLOWED_MIME_TO_SETTING = {
    "image/jpeg": {"jpeg", "jpg"},
    "image/png": {"png"},
    "image/webp": {"webp"},
    "image/heic": {"heic", "heif"},
}
_HEIF_BRANDS = {b"heic", b"heix", b"hevc", b"hevx", b"mif1", b"msf1"}


def _detect_mime_from_bytes(data: bytes) -> Optional[str]:
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if len(data) >= 12 and data[4:8] == b"ftyp" and data[8:12].lower() in _HEIF_BRANDS:
        return "image/heic"
    return None


class ImageProcessor:
    """Validate, orient, sanitize and resize an uploaded image."""

    def validate_and_preprocess(
        self,
        file_bytes: bytes,
        declared_content_type: Optional[str] = None,
    ) -> Tuple[bytes, str, int]:
        original_size = len(file_bytes)
        self._check_file_size(original_size)
        actual_mime = _detect_mime_from_bytes(file_bytes)
        if not actual_mime:
            raise ImageValidationError(
                "Dosya formatı tanınamadı. JPEG, PNG, WebP veya HEIC/HEIF görseli yükleyin.",
                details={"declared_mime": declared_content_type},
            )
        allowed = set(settings.allowed_image_types_list)
        if not (_ALLOWED_MIME_TO_SETTING[actual_mime] & allowed):
            raise ImageValidationError(
                f"Desteklenmeyen dosya formatı: {actual_mime}.",
                details={"detected_mime": actual_mime},
            )
        if actual_mime == "image/heic" and not _HEIF_AVAILABLE:
            raise ImageValidationError(
                "HEIC/HEIF desteği sunucuda etkin değil. Lütfen JPEG veya PNG yükleyin.",
                details={"missing_dependency": "pillow-heif"},
            )

        try:
            with Image.open(io.BytesIO(file_bytes)) as probe:
                width, height = probe.size
                self._check_dimensions(width, height)
                probe.verify()
            image = Image.open(io.BytesIO(file_bytes))
            # Correct phone-camera rotation before metadata is removed.
            image = ImageOps.exif_transpose(image)
            image.load()
        except Image.DecompressionBombError as exc:
            raise ImageValidationError(
                "Görselin piksel boyutu güvenli sınırı aşıyor.",
                details={"max_pixels": settings.IMAGE_MAX_PIXELS},
            ) from exc
        except UnidentifiedImageError as exc:
            raise ImageValidationError("Görsel bozuk veya tanınamıyor.") from exc
        except ImageValidationError:
            raise
        except Exception as exc:
            raise ImageValidationError(
                "Görsel işlenemedi. Geçerli bir görsel yükleyin.",
                details={"error_type": type(exc).__name__},
            ) from exc

        image = self._strip_exif(image)
        image = self._resize_if_needed(image)
        image = self._to_rgb(image)

        output = io.BytesIO()
        image.save(output, format="JPEG", quality=88, optimize=True, progressive=True)
        processed = output.getvalue()
        logger.info(
            "image_preprocessed",
            original_size_kb=original_size // 1024,
            processed_size_kb=len(processed) // 1024,
            dimensions=f"{image.width}x{image.height}",
            detected_mime=actual_mime,
        )
        return processed, "image/jpeg", original_size

    @staticmethod
    def _check_file_size(size_bytes: int) -> None:
        if size_bytes <= 0:
            raise ImageValidationError("Boş görsel dosyası alındı.")
        if size_bytes < 64:
            raise ImageValidationError("Görsel dosyası işlenemeyecek kadar küçük.")
        if size_bytes > settings.max_image_size_bytes:
            raise ImageValidationError(
                f"Dosya boyutu çok büyük. En fazla {settings.MAX_IMAGE_SIZE_MB}MB yüklenebilir.",
                details={"size_bytes": size_bytes, "max_bytes": settings.max_image_size_bytes},
            )

    @staticmethod
    def _check_dimensions(width: int, height: int) -> None:
        pixels = width * height
        if width <= 0 or height <= 0 or pixels > settings.IMAGE_MAX_PIXELS:
            raise ImageValidationError(
                "Görsel boyutları güvenli sınırı aşıyor.",
                details={"width": width, "height": height, "max_pixels": settings.IMAGE_MAX_PIXELS},
            )

    @staticmethod
    def _strip_exif(image: Image.Image) -> Image.Image:
        if not settings.EXIF_STRIP_ENABLED:
            return image
        clean = image.copy()
        clean.info.clear()
        return clean

    @staticmethod
    def _resize_if_needed(image: Image.Image) -> Image.Image:
        max_dim = settings.IMAGE_RESIZE_MAX_DIMENSION
        if max(image.size) <= max_dim:
            return image
        resized = image.copy()
        resized.thumbnail((max_dim, max_dim), Image.Resampling.LANCZOS)
        return resized

    @staticmethod
    def _to_rgb(image: Image.Image) -> Image.Image:
        if image.mode in {"RGBA", "LA"}:
            background = Image.new("RGB", image.size, "white")
            background.paste(image, mask=image.getchannel("A"))
            return background
        if image.mode == "P" and "transparency" in image.info:
            rgba = image.convert("RGBA")
            background = Image.new("RGB", image.size, "white")
            background.paste(rgba, mask=rgba.getchannel("A"))
            return background
        return image.convert("RGB") if image.mode != "RGB" else image


image_processor = ImageProcessor()
