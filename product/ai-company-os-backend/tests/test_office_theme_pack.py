"""Unit tests for RES-03 compliant SHA-256 pinned data-only theme packs."""

from __future__ import annotations

import hashlib
import io
import json
import tarfile
import unittest

try:
    from app.engines.office_engine.office_theme_pack import (
        MAX_COMPRESSION_RATIO,
        ThemePackValidationError,
        build_default_atrium_theme_catalog,
        validate_theme_manifest,
        verify_theme_archive_bytes,
    )
except ImportError:
    from office_theme_pack import (
        MAX_COMPRESSION_RATIO,
        ThemePackValidationError,
        build_default_atrium_theme_catalog,
        validate_theme_manifest,
        verify_theme_archive_bytes,
    )


def _make_tar_gz(
    entries: list[tuple[str, bytes]],
    *,
    symlink: tuple[str, str] | None = None,
) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        for name, data in entries:
            info = tarfile.TarInfo(name=name)
            info.size = len(data)
            tf.addfile(info, io.BytesIO(data))
        if symlink is not None:
            link_name, target = symlink
            sinfo = tarfile.TarInfo(name=link_name)
            sinfo.type = tarfile.SYMTYPE
            sinfo.linkname = target
            tf.addfile(sinfo)
    return buf.getvalue()


def _base_manifest(archive_bytes: bytes) -> dict:
    return {
        "schema_version": "1.0",
        "pack_id": "kenney-office-mini",
        "name": "Kenney Mini Office",
        "version": "1.0.0",
        "license": "CC0-1.0",
        "author": "Kenney",
        "sha256": hashlib.sha256(archive_bytes).hexdigest(),
        "size_bytes": len(archive_bytes),
        "source_url": "https://kenney.nl/assets/furniture-kit",
        "render_mode": "3d_atrium",
        "data_only": True,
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
            "ambient_props": ["plant_pot", "whiteboard"],
        },
    }


class OfficeThemePackTests(unittest.TestCase):
    def test_valid_kenney_cc0_tar_gz_passes_res03(self) -> None:
        archive = _make_tar_gz(
            [
                ("scene.json", json.dumps({"desks": 8, "theme": "daylight"}).encode("utf-8")),
                ("textures/floor.png", b"\x89PNG\r\n\x1a\n" + b"\x00" * 64),
                ("LICENSE.txt", b"CC0 1.0 Universal"),
            ]
        )
        manifest = validate_theme_manifest(_base_manifest(archive))
        report = verify_theme_archive_bytes(manifest, archive)

        self.assertEqual(report.pack_id, "kenney-office-mini")
        self.assertEqual(report.member_count, 3)
        self.assertFalse(report.external_egress)
        self.assertFalse(report.spend_allowed)
        self.assertEqual(
            report.validated_files,
            ("LICENSE.txt", "scene.json", "textures/floor.png"),
        )

    def test_sha256_mismatch_fails_closed(self) -> None:
        archive = _make_tar_gz([("scene.json", b'{"ok": true}')])
        raw = _base_manifest(archive)
        raw["sha256"] = "0" * 64
        manifest = validate_theme_manifest(raw)

        with self.assertRaises(ThemePackValidationError) as ctx:
            verify_theme_archive_bytes(manifest, archive)
        self.assertEqual(ctx.exception.code, "RES03_SHA256_MISMATCH")

    def test_forbidden_script_and_svg_extensions_blocked(self) -> None:
        for bad_name in ("inject.js", "textures/icon.svg", "payload.png.html"):
            archive = _make_tar_gz([(bad_name, b"alert(1)")])
            manifest = validate_theme_manifest(_base_manifest(archive))
            with self.assertRaises(ThemePackValidationError) as ctx:
                verify_theme_archive_bytes(manifest, archive)
            self.assertEqual(ctx.exception.code, "RES03_FORBIDDEN_EXTENSION")

    def test_path_traversal_and_symlinks_blocked(self) -> None:
        traversal_archive = _make_tar_gz([("../escape.json", b"{}")])
        manifest_t = validate_theme_manifest(_base_manifest(traversal_archive))
        with self.assertRaises(ThemePackValidationError) as ctx_t:
            verify_theme_archive_bytes(manifest_t, traversal_archive)
        self.assertEqual(ctx_t.exception.code, "RES03_PATH_TRAVERSAL")

        symlink_archive = _make_tar_gz(
            [("scene.json", b"{}")],
            symlink=("textures/evil.png", "/etc/passwd"),
        )
        manifest_s = validate_theme_manifest(_base_manifest(symlink_archive))
        with self.assertRaises(ThemePackValidationError) as ctx_s:
            verify_theme_archive_bytes(manifest_s, symlink_archive)
        self.assertEqual(ctx_s.exception.code, "RES03_SYMLINK_REJECTED")

    def test_manifest_rejects_untrusted_license_and_host(self) -> None:
        archive = _make_tar_gz([("scene.json", b"{}")])

        bad_license = _base_manifest(archive)
        bad_license["license"] = "PROPRIETARY"
        with self.assertRaises(ThemePackValidationError) as ctx_l:
            validate_theme_manifest(bad_license)
        self.assertEqual(ctx_l.exception.code, "RES03_UNTRUSTED_LICENSE")

        bad_host = _base_manifest(archive)
        bad_host["source_url"] = "https://evil.example.com/pack.tar.gz"
        with self.assertRaises(ThemePackValidationError) as ctx_h:
            validate_theme_manifest(bad_host)
        self.assertEqual(ctx_h.exception.code, "RES03_UNTRUSTED_HOST")

    def test_compression_ratio_bomb_blocked(self) -> None:
        # Highly compressible zero payload exceeds MAX_COMPRESSION_RATIO.
        bomb_payload = b"0" * 200_000
        archive = _make_tar_gz([("textures/big.txt", bomb_payload)])
        self.assertGreater(len(bomb_payload) / len(archive), MAX_COMPRESSION_RATIO)
        manifest = validate_theme_manifest(_base_manifest(archive))

        with self.assertRaises(ThemePackValidationError) as ctx:
            verify_theme_archive_bytes(manifest, archive)
        self.assertEqual(ctx.exception.code, "RES03_ARCHIVE_BOMB")

    def test_default_atrium_catalog_is_valid_offline_fallback(self) -> None:
        catalog = build_default_atrium_theme_catalog()
        self.assertEqual(len(catalog), 3)
        pack_ids = {item["pack_id"] for item in catalog}
        self.assertIn("atrium-kenney-daylight", pack_ids)
        self.assertIn("atrium-night-ops", pack_ids)
        self.assertIn("atrium-warm-studio", pack_ids)
        for item in catalog:
            manifest = validate_theme_manifest(item)
            self.assertTrue(manifest.data_only)


if __name__ == "__main__":
    unittest.main()
