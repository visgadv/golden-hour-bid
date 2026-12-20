"""Persistent Visk avatar asset manager anchored strictly to GHB_ASSETS_DIR (/data/ghb_assets)."""

from __future__ import annotations

import base64
import io
import re
from pathlib import Path

from PIL import Image, ImageDraw

from core.db import resolve_assets_dir

MAX_AVATAR_BYTES = 2 * 1024 * 1024  # 2 MB safe cap
ALLOWED_AVATAR_FORMATS = {"PNG", "JPEG", "WEBP"}


def ensure_default_visk_avatar() -> Path:
    """Create a crisp fallback PNG emblem inside GHB_ASSETS_DIR if not yet present."""
    default_path = resolve_assets_dir() / "visk_default.png"
    if default_path.exists():
        return default_path

    img = Image.new("RGBA", (128, 128), (15, 23, 42, 255))
    draw = ImageDraw.Draw(img)
    draw.ellipse((6, 6, 122, 122), fill=(26, 36, 58, 255), outline=(251, 191, 36, 230), width=5)
    gold = (251, 191, 36, 255)
    soft_gold = (253, 230, 138, 255)
    draw.ellipse((42, 62, 86, 98), fill=gold)
    draw.ellipse((28, 42, 46, 62), fill=soft_gold)
    draw.ellipse((48, 30, 64, 52), fill=soft_gold)
    draw.ellipse((66, 30, 82, 52), fill=soft_gold)
    draw.ellipse((84, 42, 102, 62), fill=soft_gold)

    img.save(default_path, format="PNG")
    return default_path


def resolve_visk_avatar_file(stored_ref: str | None = None) -> Path:
    """Resolve stored avatar filename strictly inside resolve_assets_dir() (prevents path traversal & survives redeploys)."""
    assets_root = resolve_assets_dir().resolve()
    if stored_ref:
        # Anchor by basename so even legacy absolute paths or container rebuilds resolve inside GHB_ASSETS_DIR
        safe_name = Path(stored_ref).name
        candidate = (assets_root / safe_name).resolve()
        if candidate.parent == assets_root and candidate.is_file():
            return candidate
    return ensure_default_visk_avatar()


def save_validated_visk_avatar(
    file_bytes: bytes,
    filename: str,
    workspace_id: str,
) -> tuple[str | None, str | None]:
    """Validate uploaded avatar and write a 128x128 PNG into GHB_ASSETS_DIR; returns basename to persist in SQLite."""
    if len(file_bytes) > MAX_AVATAR_BYTES:
        return None, f"Avatar file is too large ({len(file_bytes) / (1024 * 1024):.2f} MB). Maximum allowed size is 2.0 MB."

    ext = Path(filename).suffix.lower()
    if ext not in {".png", ".jpg", ".jpeg", ".webp"}:
        return None, f"Unsupported image extension '{ext}'. Use PNG, JPG, or WEBP."

    try:
        probe = Image.open(io.BytesIO(file_bytes))
        fmt = (probe.format or "").upper()
        probe.verify()
        if fmt not in ALLOWED_AVATAR_FORMATS:
            return None, f"Image format '{fmt}' is not allowed. Upload a valid PNG, JPEG, or WEBP image."
        img = Image.open(io.BytesIO(file_bytes)).convert("RGBA")
    except Exception:
        return None, "Uploaded file could not be verified as a valid image."

    side = min(img.width, img.height)
    left = (img.width - side) // 2
    top = (img.height - side) // 2
    img = img.crop((left, top, left + side, top + side)).resize((128, 128), Image.Resampling.LANCZOS)

    safe_ws = re.sub(r"[^a-zA-Z0-9_-]", "_", workspace_id or "default")[:32]
    out_filename = f"visk_{safe_ws}.png"
    out_path = resolve_assets_dir() / out_filename
    img.save(out_path, format="PNG")
    # Return basename only so DB stays portable across Railway redeploys / volume mounts
    return out_filename, None


def load_visk_avatar_data_uri(stored_ref: str | None = None) -> str:
    """Return a base64 data URI read from GHB_ASSETS_DIR (or fallback emblem)."""
    target = resolve_visk_avatar_file(stored_ref)
    raw = target.read_bytes()
    b64 = base64.b64encode(raw).decode("ascii")
    return f"data:image/png;base64,{b64}"
