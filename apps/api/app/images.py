import io
from pathlib import Path

from PIL import Image, UnidentifiedImageError

MAX_BYTES = 5_000_000
MAX_EDGE = 8000
_FORMATS = {
    "JPEG": (".jpg", "image/jpeg"),
    "PNG": (".png", "image/png"),
    "WEBP": (".webp", "image/webp"),
}


def normalize_image(raw: bytes, *, max_bytes: int = MAX_BYTES) -> tuple[bytes, str, str]:
    if len(raw) > max_bytes:
        raise ValueError("la imagen supera 5 MB")
    try:
        probe = Image.open(io.BytesIO(raw))
        probe.verify()
        image = Image.open(io.BytesIO(raw))
        image.load()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise ValueError("el archivo no es una imagen válida") from exc
    if image.format not in _FORMATS:
        raise ValueError("solo se aceptan JPEG, PNG o WebP")
    if image.width > MAX_EDGE or image.height > MAX_EDGE:
        raise ValueError("la imagen es demasiado grande")
    suffix, mime = _FORMATS[image.format]
    if image.format == "JPEG" and image.mode != "RGB":
        image = image.convert("RGB")
    elif image.format == "PNG" and image.mode not in ("RGB", "RGBA"):
        image = image.convert("RGBA")
    elif image.format == "WEBP" and image.mode not in ("RGB", "RGBA"):
        image = image.convert("RGB")
    output = io.BytesIO()
    if image.format == "JPEG":
        image.save(output, format="JPEG", quality=85)
    elif image.format == "PNG":
        image.save(output, format="PNG")
    else:
        image.save(output, format="WEBP", quality=85)
    cleaned = output.getvalue()
    if len(cleaned) > max_bytes:
        raise ValueError("la imagen supera 5 MB")
    return cleaned, mime, suffix


def safe_storage_path(root: str, business_id: str, storage_key: str) -> Path:
    if not storage_key or "/" in storage_key or "\\" in storage_key or ".." in storage_key:
        raise ValueError("ruta inválida")
    if not business_id or "/" in business_id or "\\" in business_id or ".." in business_id:
        raise ValueError("ruta inválida")
    base = Path(root).resolve()
    target = (base / business_id / storage_key).resolve()
    if not target.is_relative_to(base):
        raise ValueError("ruta inválida")
    return target
