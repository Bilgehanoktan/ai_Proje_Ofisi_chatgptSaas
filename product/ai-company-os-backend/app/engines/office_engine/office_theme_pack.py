"""RES-03 compliant SHA-256 pinned data-only theme pack schema and validator.

Governance invariants enforced:
- RES-02: Office Atrium always has a safe built-in fallback catalog even if
  custom theme packs fail validation or are unavailable.
- RES-03: Theme/layout packs are strictly data-only (zero executable code,
  zero scriptable assets, strict extension allowlist, bounded sizes, no
  path traversal, no symlinks/hardlinks, pinned SHA-256 integrity).
- Zero network egress: validation is 100% offline/local (`external_egress=False`,
  `spend_allowed=False`).
"""

from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import io
import json
import posixpath
import re
import tarfile
from typing import Any, Final, Mapping, Sequence
from urllib.parse import urlparse

SCHEMA_VERSION: Final[str] = "1.0"
POLICY_TAG: Final[str] = "RES-03_DATA_ONLY_THEME_PACK"

# Strict upper bounds to prevent archive bombs and oversized payloads.
MAX_ARCHIVE_BYTES: Final[int] = 10 * 1024 * 1024  # 10 MiB compressed
MAX_UNCOMPRESSED_BYTES: Final[int] = 25 * 1024 * 1024  # 25 MiB total extracted
MAX_MEMBER_BYTES: Final[int] = 5 * 1024 * 1024  # 5 MiB per file
MAX_MEMBER_COUNT: Final[int] = 256
MAX_COMPRESSION_RATIO: Final[float] = 20.0

_SLUG_RE: Final[re.Pattern[str]] = re.compile(r"^[a-z0-9][a-z0-9_-]{1,63}$")
_SHA256_RE: Final[re.Pattern[str]] = re.compile(r"^[0-9a-f]{64}$")
_HEX_COLOR_RE: Final[re.Pattern[str]] = re.compile(r"^#[0-9a-fA-F]{6}$")

# Strictly data-only static asset extensions (SVG intentionally excluded due to
# embedded <script> / event-handler XSS vectors).
ALLOWED_ASSET_EXTENSIONS: Final[frozenset[str]] = frozenset(
    {
        ".json",
        ".png",
        ".webp",
        ".jpg",
        ".jpeg",
        ".glb",
        ".ktx2",
        ".txt",
        ".md",
        ".license",
    }
)

FORBIDDEN_EXTENSIONS: Final[frozenset[str]] = frozenset(
    {
        ".js",
        ".mjs",
        ".cjs",
        ".ts",
        ".tsx",
        ".jsx",
        ".html",
        ".htm",
        ".svg",
        ".py",
        ".sh",
        ".bash",
        ".ps1",
        ".bat",
        ".cmd",
        ".exe",
        ".dll",
        ".so",
        ".dylib",
        ".wasm",
        ".php",
        ".rb",
        ".pl",
    }
)

ALLOWED_LICENSES: Final[frozenset[str]] = frozenset(
    {
        "CC0-1.0",
        "MIT",
        "Apache-2.0",
        "CC-BY-4.0",
    }
)

ALLOWED_LIGHTING_PRESETS: Final[frozenset[str]] = frozenset(
    {
        "daylight",
        "warm_studio",
        "night_ops",
        "focus_dim",
    }
)

ALLOWED_SOURCE_HOSTS: Final[frozenset[str]] = frozenset(
    {
        "github.com",
        "raw.githubusercontent.com",
        "objects.githubusercontent.com",
        "kenney.nl",
    }
)


class ThemePackValidationError(ValueError):
    """Fail-closed validation error carrying a structured RES-03 error code."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message


@dataclass(frozen=True)
class ThemePalette:
    background: str
    floor: str
    accent: str
    surface: str
    text: str


@dataclass(frozen=True)
class ThemeSceneLayout:
    grid_columns: int
    grid_rows: int
    lighting_preset: str
    max_desks: int
    ambient_props: tuple[str, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class ThemePackManifest:
    schema_version: str
    pack_id: str
    name: str
    version: str
    license: str
    author: str
    sha256: str
    size_bytes: int
    source_url: str | None
    palette: ThemePalette
    layout: ThemeSceneLayout
    render_mode: str = "3d_atrium"
    data_only: bool = True

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "pack_id": self.pack_id,
            "name": self.name,
            "version": self.version,
            "license": self.license,
            "author": self.author,
            "sha256": self.sha256,
            "size_bytes": self.size_bytes,
            "source_url": self.source_url,
            "render_mode": self.render_mode,
            "data_only": self.data_only,
            "palette": {
                "background": self.palette.background,
                "floor": self.palette.floor,
                "accent": self.palette.accent,
                "surface": self.palette.surface,
                "text": self.palette.text,
            },
            "layout": {
                "grid_columns": self.layout.grid_columns,
                "grid_rows": self.layout.grid_rows,
                "lighting_preset": self.layout.lighting_preset,
                "max_desks": self.layout.max_desks,
                "ambient_props": list(self.layout.ambient_props),
            },
        }


@dataclass(frozen=True)
class ArchiveVerificationReport:
    pack_id: str
    sha256: str
    compressed_bytes: int
    uncompressed_bytes: int
    member_count: int
    validated_files: tuple[str, ...]
    policy: str = POLICY_TAG
    external_egress: bool = False
    spend_allowed: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "pack_id": self.pack_id,
            "sha256": self.sha256,
            "compressed_bytes": self.compressed_bytes,
            "uncompressed_bytes": self.uncompressed_bytes,
            "member_count": self.member_count,
            "validated_files": list(self.validated_files),
            "policy": self.policy,
            "external_egress": self.external_egress,
            "spend_allowed": self.spend_allowed,
        }


def _require_str(mapping: Mapping[str, Any], key: str, *, max_len: int = 128) -> str:
    value = mapping.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ThemePackValidationError(
            "RES03_SCHEMA_INVALID", f"Field '{key}' must be a non-empty string."
        )
    cleaned = value.strip()
    if len(cleaned) > max_len:
        raise ThemePackValidationError(
            "RES03_SCHEMA_INVALID", f"Field '{key}' exceeds max length {max_len}."
        )
    return cleaned


def _require_int(
    mapping: Mapping[str, Any], key: str, *, min_value: int, max_value: int
) -> int:
    value = mapping.get(key)
    if isinstance(value, bool) or not isinstance(value, int):
        raise ThemePackValidationError(
            "RES03_SCHEMA_INVALID", f"Field '{key}' must be an integer."
        )
    if value < min_value or value > max_value:
        raise ThemePackValidationError(
            "RES03_SCHEMA_INVALID",
            f"Field '{key}' must be between {min_value} and {max_value}.",
        )
    return value


def _validate_hex_color(mapping: Mapping[str, Any], key: str) -> str:
    value = _require_str(mapping, key, max_len=7)
    if not _HEX_COLOR_RE.match(value):
        raise ThemePackValidationError(
            "RES03_INVALID_COLOR",
            f"Palette color '{key}' must be a 6-digit hex string (#RRGGBB).",
        )
    return value.lower()


def _validate_source_url(raw_url: Any) -> str | None:
    if raw_url is None:
        return None
    if not isinstance(raw_url, str) or not raw_url.strip():
        raise ThemePackValidationError(
            "RES03_INVALID_SOURCE_URL", "source_url must be null or a valid HTTPS URL."
        )
    cleaned = raw_url.strip()
    parsed = urlparse(cleaned)
    if parsed.scheme != "https":
        raise ThemePackValidationError(
            "RES03_INVALID_SOURCE_URL", "source_url must use https scheme."
        )
    host = (parsed.hostname or "").lower()
    if host not in ALLOWED_SOURCE_HOSTS:
        raise ThemePackValidationError(
            "RES03_UNTRUSTED_HOST",
            f"source_url host '{host}' is not in the RES-03 allowlist.",
        )
    return cleaned


def validate_theme_manifest(raw: Mapping[str, Any]) -> ThemePackManifest:
    """Validate a single theme pack manifest dictionary against RES-03 rules."""
    if not isinstance(raw, Mapping):
        raise ThemePackValidationError(
            "RES03_SCHEMA_INVALID", "Theme manifest must be a JSON object."
        )

    schema_version = _require_str(raw, "schema_version", max_len=16)
    if schema_version != SCHEMA_VERSION:
        raise ThemePackValidationError(
            "RES03_UNSUPPORTED_SCHEMA",
            f"Unsupported schema_version '{schema_version}'; expected '{SCHEMA_VERSION}'.",
        )

    pack_id = _require_str(raw, "pack_id", max_len=64)
    if not _SLUG_RE.match(pack_id):
        raise ThemePackValidationError(
            "RES03_INVALID_PACK_ID",
            "pack_id must match ^[a-z0-9][a-z0-9_-]{1,63}$.",
        )

    name = _require_str(raw, "name", max_len=80)
    version = _require_str(raw, "version", max_len=32)
    author = _require_str(raw, "author", max_len=80)

    license_id = _require_str(raw, "license", max_len=32)
    if license_id not in ALLOWED_LICENSES:
        raise ThemePackValidationError(
            "RES03_UNTRUSTED_LICENSE",
            f"License '{license_id}' is not allowlisted ({sorted(ALLOWED_LICENSES)}).",
        )

    sha256 = _require_str(raw, "sha256", max_len=64)
    if not _SHA256_RE.match(sha256):
        raise ThemePackValidationError(
            "RES03_INVALID_SHA256",
            "sha256 must be a 64-character lowercase hexadecimal digest.",
        )

    size_bytes = _require_int(
        raw, "size_bytes", min_value=1, max_value=MAX_ARCHIVE_BYTES
    )
    source_url = _validate_source_url(raw.get("source_url"))

    data_only = raw.get("data_only", True)
    if data_only is not True:
        raise ThemePackValidationError(
            "RES03_CODE_EXECUTION_FORBIDDEN",
            "Theme packs must declare data_only=true.",
        )

    render_mode = _require_str(
        {"render_mode": raw.get("render_mode", "3d_atrium")},
        "render_mode",
        max_len=32,
    )
    if render_mode not in {"3d_atrium", "isometric_2d"}:
        raise ThemePackValidationError(
            "RES03_SCHEMA_INVALID",
            "render_mode must be '3d_atrium' or 'isometric_2d'.",
        )

    raw_palette = raw.get("palette")
    if not isinstance(raw_palette, Mapping):
        raise ThemePackValidationError(
            "RES03_SCHEMA_INVALID", "Field 'palette' must be an object."
        )
    palette = ThemePalette(
        background=_validate_hex_color(raw_palette, "background"),
        floor=_validate_hex_color(raw_palette, "floor"),
        accent=_validate_hex_color(raw_palette, "accent"),
        surface=_validate_hex_color(raw_palette, "surface"),
        text=_validate_hex_color(raw_palette, "text"),
    )

    raw_layout = raw.get("layout")
    if not isinstance(raw_layout, Mapping):
        raise ThemePackValidationError(
            "RES03_SCHEMA_INVALID", "Field 'layout' must be an object."
        )
    lighting_preset = _require_str(raw_layout, "lighting_preset", max_len=32)
    if lighting_preset not in ALLOWED_LIGHTING_PRESETS:
        raise ThemePackValidationError(
            "RES03_SCHEMA_INVALID",
            f"lighting_preset '{lighting_preset}' is not supported.",
        )

    raw_props = raw_layout.get("ambient_props", [])
    if not isinstance(raw_props, list) or len(raw_props) > 32:
        raise ThemePackValidationError(
            "RES03_SCHEMA_INVALID",
            "layout.ambient_props must be a list of at most 32 prop slugs.",
        )
    props: list[str] = []
    for item in raw_props:
        if not isinstance(item, str) or not _SLUG_RE.match(item):
            raise ThemePackValidationError(
                "RES03_SCHEMA_INVALID",
                f"Invalid ambient prop slug '{item}'.",
            )
        props.append(item)

    layout = ThemeSceneLayout(
        grid_columns=_require_int(raw_layout, "grid_columns", min_value=4, max_value=64),
        grid_rows=_require_int(raw_layout, "grid_rows", min_value=4, max_value=64),
        lighting_preset=lighting_preset,
        max_desks=_require_int(raw_layout, "max_desks", min_value=1, max_value=128),
        ambient_props=tuple(props),
    )

    return ThemePackManifest(
        schema_version=schema_version,
        pack_id=pack_id,
        name=name,
        version=version,
        license=license_id,
        author=author,
        sha256=sha256,
        size_bytes=size_bytes,
        source_url=source_url,
        palette=palette,
        layout=layout,
        render_mode=render_mode,
        data_only=True,
    )


def _normalize_member_path(name: str) -> str:
    if "\x00" in name or "\\" in name:
        raise ThemePackValidationError(
            "RES03_PATH_TRAVERSAL",
            f"Archive member '{name}' contains forbidden path characters.",
        )
    if name.startswith("/"):
        raise ThemePackValidationError(
            "RES03_PATH_TRAVERSAL",
            f"Archive member '{name}' uses an absolute path.",
        )
    raw_parts = name.split("/")
    if ".." in raw_parts:
        raise ThemePackValidationError(
            "RES03_PATH_TRAVERSAL",
            f"Archive member '{name}' attempts directory traversal.",
        )
    cleaned = name
    while cleaned.startswith("./"):
        cleaned = cleaned[2:]
    if not cleaned or cleaned == ".":
        raise ThemePackValidationError(
            "RES03_PATH_TRAVERSAL",
            f"Archive member '{name}' uses an empty path.",
        )
    normalized = posixpath.normpath(cleaned)
    parts = normalized.split("/")
    if normalized.startswith("..") or ".." in parts or normalized.startswith("/"):
        raise ThemePackValidationError(
            "RES03_PATH_TRAVERSAL",
            f"Archive member '{name}' attempts directory traversal.",
        )
    return normalized


def _validate_extension(member_path: str) -> str:
    lower_name = member_path.lower()
    # Check double extensions like asset.png.js or scene.json.html
    segments = posixpath.basename(lower_name).split(".")
    if len(segments) < 2:
        raise ThemePackValidationError(
            "RES03_FORBIDDEN_EXTENSION",
            f"Archive member '{member_path}' must have an allowlisted file extension.",
        )
    for ext_part in segments[1:]:
        candidate = f".{ext_part}"
        if candidate in FORBIDDEN_EXTENSIONS:
            raise ThemePackValidationError(
                "RES03_FORBIDDEN_EXTENSION",
                f"Executable/scriptable extension '{candidate}' is forbidden in '{member_path}'.",
            )
    final_ext = f".{segments[-1]}"
    if final_ext not in ALLOWED_ASSET_EXTENSIONS:
        raise ThemePackValidationError(
            "RES03_FORBIDDEN_EXTENSION",
            f"Extension '{final_ext}' is not in RES-03 allowlist for '{member_path}'.",
        )
    return final_ext


def _validate_json_member(member_path: str, payload: bytes) -> None:
    try:
        parsed = json.loads(payload.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ThemePackValidationError(
            "RES03_INVALID_JSON_ASSET",
            f"JSON asset '{member_path}' failed to parse: {exc}",
        ) from exc
    if not isinstance(parsed, (dict, list)):
        raise ThemePackValidationError(
            "RES03_INVALID_JSON_ASSET",
            f"JSON asset '{member_path}' must be an object or array.",
        )


def verify_theme_archive_bytes(
    manifest: ThemePackManifest, archive_bytes: bytes
) -> ArchiveVerificationReport:
    """Verify a .tar.gz theme pack archive against its pinned manifest and RES-03.

    Does not write anything to disk and performs zero network calls.
    """
    compressed_size = len(archive_bytes)
    if compressed_size == 0 or compressed_size > MAX_ARCHIVE_BYTES:
        raise ThemePackValidationError(
            "RES03_SIZE_LIMIT_EXCEEDED",
            f"Archive size {compressed_size} bytes exceeds limit ({MAX_ARCHIVE_BYTES}).",
        )
    if compressed_size != manifest.size_bytes:
        raise ThemePackValidationError(
            "RES03_SIZE_MISMATCH",
            f"Archive size {compressed_size} does not match manifest size_bytes {manifest.size_bytes}.",
        )

    actual_sha256 = hashlib.sha256(archive_bytes).hexdigest()
    if actual_sha256 != manifest.sha256:
        raise ThemePackValidationError(
            "RES03_SHA256_MISMATCH",
            f"Archive SHA-256 {actual_sha256} does not match pinned {manifest.sha256}.",
        )

    validated_files: list[str] = []
    total_uncompressed = 0

    try:
        with tarfile.open(fileobj=io.BytesIO(archive_bytes), mode="r:gz") as tf:
            members = tf.getmembers()
            if len(members) == 0:
                raise ThemePackValidationError(
                    "RES03_EMPTY_ARCHIVE", "Theme archive contains no entries."
                )
            if len(members) > MAX_MEMBER_COUNT:
                raise ThemePackValidationError(
                    "RES03_MEMBER_LIMIT_EXCEEDED",
                    f"Archive contains {len(members)} entries; max allowed is {MAX_MEMBER_COUNT}.",
                )

            for member in members:
                if member.issym() or member.islnk():
                    raise ThemePackValidationError(
                        "RES03_SYMLINK_REJECTED",
                        f"Symlink/hardlink entry '{member.name}' is forbidden.",
                    )
                if member.isdir():
                    # Validate directory path safety too.
                    if member.name not in {".", "./"}:
                        _normalize_member_path(member.name.rstrip("/"))
                    continue
                if not member.isreg():
                    raise ThemePackValidationError(
                        "RES03_NON_REGULAR_FILE",
                        f"Special file entry '{member.name}' is forbidden.",
                    )

                normalized = _normalize_member_path(member.name)
                ext = _validate_extension(normalized)

                if member.size > MAX_MEMBER_BYTES:
                    raise ThemePackValidationError(
                        "RES03_MEMBER_SIZE_EXCEEDED",
                        f"Member '{normalized}' ({member.size} bytes) exceeds {MAX_MEMBER_BYTES}.",
                    )

                extracted = tf.extractfile(member)
                if extracted is None:
                    raise ThemePackValidationError(
                        "RES03_UNREADABLE_MEMBER",
                        f"Could not read member '{normalized}'.",
                    )
                content = extracted.read(MAX_MEMBER_BYTES + 1)
                if len(content) > MAX_MEMBER_BYTES:
                    raise ThemePackValidationError(
                        "RES03_MEMBER_SIZE_EXCEEDED",
                        f"Member '{normalized}' exceeded {MAX_MEMBER_BYTES} bytes on read.",
                    )

                total_uncompressed += len(content)
                if total_uncompressed > MAX_UNCOMPRESSED_BYTES:
                    raise ThemePackValidationError(
                        "RES03_ARCHIVE_BOMB",
                        f"Uncompressed size exceeded {MAX_UNCOMPRESSED_BYTES} bytes.",
                    )

                if ext == ".json":
                    _validate_json_member(normalized, content)

                validated_files.append(normalized)
    except tarfile.TarError as exc:
        raise ThemePackValidationError(
            "RES03_CORRUPT_ARCHIVE", f"Invalid .tar.gz archive: {exc}"
        ) from exc

    if not validated_files:
        raise ThemePackValidationError(
            "RES03_EMPTY_ARCHIVE", "Archive contained no regular asset files."
        )

    if compressed_size > 0 and (total_uncompressed / compressed_size) > MAX_COMPRESSION_RATIO:
        raise ThemePackValidationError(
            "RES03_ARCHIVE_BOMB",
            f"Compression ratio {(total_uncompressed / compressed_size):.1f}x exceeds {MAX_COMPRESSION_RATIO}x.",
        )

    return ArchiveVerificationReport(
        pack_id=manifest.pack_id,
        sha256=actual_sha256,
        compressed_bytes=compressed_size,
        uncompressed_bytes=total_uncompressed,
        member_count=len(validated_files),
        validated_files=tuple(sorted(validated_files)),
    )


def build_default_atrium_theme_catalog() -> list[dict[str, Any]]:
    """Return built-in RES-02/RES-03 safe Atrium theme descriptors (offline fallback).

    SHA-256 values here are deterministic digests of the built-in scene descriptors
    so the UI can switch palettes/layouts cleanly without external network calls.
    """
    specs: Sequence[dict[str, Any]] = (
        {
            "pack_id": "atrium-kenney-daylight",
            "name": "Atrium Daylight (Kenney CC0)",
            "version": "1.0.0",
            "license": "CC0-1.0",
            "author": "AI Company OS / Kenney CC0",
            "source_url": "https://kenney.nl/assets/furniture-kit",
            "palette": {
                "background": "#0f172a",
                "floor": "#e2e8f0",
                "accent": "#2563eb",
                "surface": "#ffffff",
                "text": "#0f172a",
            },
            "layout": {
                "grid_columns": 16,
                "grid_rows": 12,
                "lighting_preset": "daylight",
                "max_desks": 24,
                "ambient_props": ["plant_pot", "whiteboard", "coffee_bar"],
            },
        },
        {
            "pack_id": "atrium-night-ops",
            "name": "Atrium Night Ops (CC0)",
            "version": "1.0.0",
            "license": "CC0-1.0",
            "author": "AI Company OS / Kenney CC0",
            "source_url": "https://kenney.nl/assets/furniture-kit",
            "palette": {
                "background": "#090d16",
                "floor": "#1e293b",
                "accent": "#38bdf8",
                "surface": "#111827",
                "text": "#f8fafc",
            },
            "layout": {
                "grid_columns": 16,
                "grid_rows": 12,
                "lighting_preset": "night_ops",
                "max_desks": 24,
                "ambient_props": ["server_rack", "status_wall", "focus_booth"],
            },
        },
        {
            "pack_id": "atrium-warm-studio",
            "name": "Atrium Warm Studio (CC0)",
            "version": "1.0.0",
            "license": "CC0-1.0",
            "author": "AI Company OS / Kenney CC0",
            "source_url": "https://kenney.nl/assets/furniture-kit",
            "palette": {
                "background": "#1c1917",
                "floor": "#d6d3d1",
                "accent": "#ea580c",
                "surface": "#fafaf9",
                "text": "#1c1917",
            },
            "layout": {
                "grid_columns": 14,
                "grid_rows": 10,
                "lighting_preset": "warm_studio",
                "max_desks": 18,
                "ambient_props": ["bookshelf", "lounge_sofa", "plant_pot"],
            },
        },
    )

    validated_catalog: list[dict[str, Any]] = []
    for spec in specs:
        canonical = json.dumps(spec, sort_keys=True, separators=(",", ":")).encode("utf-8")
        manifest_payload = {
            **spec,
            "schema_version": SCHEMA_VERSION,
            "sha256": hashlib.sha256(canonical).hexdigest(),
            "size_bytes": len(canonical),
            "render_mode": "3d_atrium",
            "data_only": True,
        }
        validated = validate_theme_manifest(manifest_payload)
        validated_catalog.append(validated.to_dict())
    return validated_catalog
