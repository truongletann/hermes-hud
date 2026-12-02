"""Pixel conversions for the upstream LCD serializers using Pillow and stdlib."""
from array import array
import sys
from typing import Literal

from PIL import Image


def image_to_RGB565(image: Image.Image, endianness: Literal["big", "little"]) -> bytes:
    pixels = image.convert("RGB").tobytes()
    packed = array("H", (
        ((red & 0xF8) << 8) | ((green & 0xFC) << 3) | (blue >> 3)
        for red, green, blue in zip(pixels[0::3], pixels[1::3], pixels[2::3])
    ))
    if endianness != sys.byteorder:
        packed.byteswap()
    return packed.tobytes()


def image_to_BGR(image: Image.Image) -> tuple[bytes, int]:
    return image.convert("RGB").tobytes("raw", "BGR"), 3


def image_to_BGRA(image: Image.Image) -> tuple[bytes, int]:
    return image.convert("RGBA").tobytes("raw", "BGRA"), 4
