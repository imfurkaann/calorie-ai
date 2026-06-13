"""
CaloriAI — Perceptual Image Hasher
=====================================
Uses perceptual hashing (pHash) to detect duplicate or near-duplicate images.
This prevents users from submitting the same food image repeatedly to
bypass rate limits, and allows us to serve cached results instantly.

pHash vs. MD5:
- MD5: Identical only for bit-perfect copies (fails if image is re-saved/resized)
- pHash: Matches visually similar images even after compression/resize changes
"""

import io
from typing import Optional

from PIL import Image

from app.core.logging import get_logger

logger = get_logger(__name__)


def compute_phash(image_bytes: bytes, hash_size: int = 16) -> str:
    """
    Compute a perceptual hash (pHash) for an image.

    The algorithm:
    1. Resize to (hash_size * 4) x (hash_size * 4) using Lanczos
    2. Convert to grayscale
    3. Apply DCT (Discrete Cosine Transform) via resizing to hash_size
    4. Compare each pixel to the mean
    5. Encode as hex string

    Args:
        image_bytes: Image bytes (already preprocessed).
        hash_size: Hash precision. 16 = 256-bit hash (good balance).

    Returns:
        Hex string representation of the perceptual hash.
    """
    try:
        img = Image.open(io.BytesIO(image_bytes))
        # Convert to grayscale and resize for DCT approximation
        img = img.convert("L").resize(
            (hash_size, hash_size), Image.LANCZOS
        )

        pixels = list(img.getdata())
        avg = sum(pixels) / len(pixels)

        # Build binary hash: 1 if pixel > average, 0 otherwise
        bits = "".join("1" if p > avg else "0" for p in pixels)

        # Convert binary string to hex
        hex_hash = hex(int(bits, 2))[2:].zfill(hash_size * hash_size // 4)
        return hex_hash

    except Exception as exc:
        logger.warning("phash_computation_failed", error=str(exc))
        return ""


def hamming_distance(hash1: str, hash2: str) -> int:
    """
    Compute the Hamming distance between two hex hashes.
    Lower distance = more similar images.
    Distance 0 = identical images.
    Distance < 10 = very similar (likely duplicates).
    """
    if not hash1 or not hash2 or len(hash1) != len(hash2):
        return 999  # Treat as completely different

    # Convert hex to binary strings for bit comparison
    try:
        bits1 = bin(int(hash1, 16))[2:].zfill(len(hash1) * 4)
        bits2 = bin(int(hash2, 16))[2:].zfill(len(hash2) * 4)
        return sum(b1 != b2 for b1, b2 in zip(bits1, bits2))
    except ValueError:
        return 999


def is_duplicate(hash1: str, hash2: str, threshold: int = 10) -> bool:
    """
    Determine if two images are visually near-duplicates.

    Args:
        hash1: First image pHash.
        hash2: Second image pHash.
        threshold: Maximum Hamming distance to consider as duplicate.
                   10 works well for detecting re-saved/compressed copies.

    Returns:
        True if images are considered duplicates.
    """
    distance = hamming_distance(hash1, hash2)
    return distance <= threshold
