"""Persistent Visk avatar asset manager anchored strictly to per-workspace dirs in GHB_ASSETS_DIR."""

from __future__ import annotations

import base64
import hashlib
import io
from pathlib import Path

from PIL import Image, ImageDraw

from core.db import resolve_assets_dir

MAX_AVATAR_BYTES = 2 * 1024 * 1024  # 2 MB safe cap
ALLOWED_AVATAR_FORMATS = {"PNG", "JPEG", "WEBP"}


def _workspace_subdir_name(workspace_id: str) -> str:
    """Collision-free deterministic subdirectory name for a single workspace_id."""
    digest = hashlib.sha256((workspace_id or "default").strip().encode("utf-8")).hexdigest()[:16]
    return f"ws_{digest}"


def _workspace_assets_dir(workspace_id: str) -> Path:
    ws_dir = (resolve_assets_dir().resolve() / _workspace_subdir_name(workspace_id)).resolve()
    ws_dir.mkdir(parents=True, exist_ok=True)
    return ws_dir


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


def resolve_visk_avatar_file(stored_ref: str | None = None, *, workspace_id: str = "default") -> Path:
    """Resolve stored avatar strictly inside the active workspace's own asset subdirectory."""
    if stored_ref:
        assets_root = resolve_assets_dir().resolve()
        ws_dir = (assets_root / _workspace_subdir_name(workspace_id)).resolve()
        safe_name = Path(stored_ref).name
        # Only permit loading from this workspace's isolated directory (never another tenant's file)
        candidate = (ws_dir / safe_name).resolve()
        if candidate.parent == ws_dir and candidate.is_file():
            return candidate
    return ensure_default_visk_avatar()


def save_validated_visk_avatar(
    file_bytes: bytes,
    filename: str,
    workspace_id: str,
) -> tuple[str | None, str | None]:
    """Validate uploaded avatar and write a 128x128 PNG into the workspace's isolated asset dir."""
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

    ws_sub = _workspace_subdir_name(workspace_id)
    out_dir = _workspace_assets_dir(workspace_id)
    out_filename = "visk.png"
    out_path = out_dir / out_filename
    img.save(out_path, format="PNG")
    # Return relative workspace-scoped reference so DB stays portable across Railway redeploys
    return f"{ws_sub}/{out_filename}", None


def load_visk_avatar_data_uri(stored_ref: str | None = None, *, workspace_id: str = "default") -> str:
    """Return a base64 data URI read strictly from the active workspace's asset dir (or fallback emblem)."""
    target = resolve_visk_avatar_file(stored_ref, workspace_id=workspace_id)
    raw = target.read_bytes()
    b64 = base64.b64encode(raw).decode("ascii")
    return f"data:image/png;base64,{b64}"
