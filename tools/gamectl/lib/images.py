"""Encode the only persisted screenshot, keeping native dimensions for input."""
from io import BytesIO

from PIL import Image

from .common import GamectlError


def compress_screenshot(data, short_edge=360):
    try:
        with Image.open(BytesIO(data)) as source:
            image = source.convert("RGB")
            width, height = image.size
            source_short_edge = min(width, height)
            scale = 1 if source_short_edge < 760 else min(1, short_edge / source_short_edge)
            size = (max(1, round(width * scale)), max(1, round(height * scale)))
            if size != image.size:
                image = image.resize(size, Image.Resampling.LANCZOS)
            output = BytesIO()
            image.save(output, "JPEG", quality=90, subsampling=0, optimize=True)
            return output.getvalue(), *image.size
    except (OSError, ValueError, Image.DecompressionBombError) as exc:
        raise GamectlError("INVALID_SCREENSHOT", f"截图解码或压缩失败: {exc}") from exc
