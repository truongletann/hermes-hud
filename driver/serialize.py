# SPDX-License-Identifier: GPL-3.0-or-later
from typing import Iterator

from .pixels import image_to_RGB565, image_to_BGR, image_to_BGRA
from PIL import Image


def chunked(data: bytes, chunk_size: int) -> Iterator[bytes]:
    for i in range(0, len(data), chunk_size):
        yield data[i: i + chunk_size]


# FIXME: to optimize like other functions above
def image_to_compressed_BGRA(image: Image.Image) -> (bytes, int):
    compressed_bgra = bytearray()
    image_data = image.convert("RGBA").load()
    for h in range(image.height):
        for w in range(image.width):
            # r = pixel[0], g = pixel[1], b = pixel[2], a = pixel[3]
            pixel = image_data[w, h]
            a = pixel[3] >> 4
            compressed_bgra.append(pixel[2] & 0xFC | a >> 2)
            compressed_bgra.append(pixel[1] & 0xFC | a & 2)
            compressed_bgra.append(pixel[0])
    return bytes(compressed_bgra), 3
