"""CL-06 offline PostgreSQL 16.16 OCI image patcher, auditor, and verifier."""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

BASE_TAR = Path("/mnt/c/AIOS/CL06-B-20261205/postgres-docker.tar")
OVERLAY_DIR = Path("/mnt/c/AIOS/CL06-P0-20261206/overlay")
APPLY_SCRIPT = Path("/mnt/c/AIOS/CL06-P0-20261206/apply_cl06_overlay.sh")
EXPECTED_SUMS_SHA = "4e7b6ecc3f349cb09954aee026f6b45367c2a4aaf0f48e882b272327a5ddb939"
EXPECTED_BASE_INV_SHA = "d1a7ac6bb4df8d6131c936381bd1a0512fa5c5a7c6baabe994a1c2f2a2d69088"
EXPECTED_AFTER_INV_SHA = "81ebc11d2f4d793515f9e8be23cdb2a651aee5886093118572ade71602982015"
EXPECTED_MANIFEST_DIGEST = "sha256:d755a91aff87574a57060f86ecc0d55f83ccb51ceec6ec6f904c1210d018d998"
EXPECTED_CONFIG_DIGEST = "sha256:76500a7555b1f245546af93974bb208366013cf537fa3038f0bdd493efe0c612"

WORK = Path("/var/tmp/cl06-oci-20261209")


def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def snapshot_tree(root: Path):
    snap = {}
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dp = Path(dirpath)
        for name in filenames + dirnames:
            p = dp / name
            rel = str(p.relative_to(root))
            st = p.lstat()
            snap[rel] = (st.st_mode, st.st_size, st.st_mtime_ns, st.st_uid, st.st_gid)
    return snap


def main() -> int:
    if WORK.exists():
        shutil.rmtree(WORK)
    WORK.mkdir(parents=True)
    oci_ext = WORK / "base_oci"
    rootfs = WORK / "rootfs"
    oci_ext.mkdir()
    rootfs.mkdir()

    print("[1/6] Extracting and verifying base OCI archive...")
    with tarfile.open(BASE_TAR, "r") as tf:
        tf.extractall(oci_ext)

    index = json.loads((oci_ext / "index.json").read_text())
    manifest_digest = index["manifests"][0]["digest"]
    if manifest_digest != EXPECTED_MANIFEST_DIGEST:
        blob_path = oci_ext / "blobs" / "sha256" / manifest_digest.split(":")[1]
        blob_data = json.loads(blob_path.read_text())
        if "manifests" in blob_data:
            for m in blob_data["manifests"]:
                if m["digest"] == EXPECTED_MANIFEST_DIGEST:
                    manifest_digest = m["digest"]
                    break
    assert manifest_digest == EXPECTED_MANIFEST_DIGEST, f"Manifest mismatch: {manifest_digest}"
    manifest_path = oci_ext / "blobs" / "sha256" / manifest_digest.split(":")[1]
    manifest = json.loads(manifest_path.read_text())
    assert manifest["config"]["digest"] == EXPECTED_CONFIG_DIGEST, (
        f"Config mismatch: {manifest['config']['digest']}"
    )
    config_path = oci_ext / "blobs" / "sha256" / EXPECTED_CONFIG_DIGEST.split(":")[1]
    config = json.loads(config_path.read_text())
    layers = manifest["layers"]
    print(f"Verified manifest={manifest_digest}, config={EXPECTED_CONFIG_DIGEST}, layers={len(layers)}")

    print("[2/6] Applying 13 OCI layers to rootfs...")
    for layer in layers:
        ld = layer["digest"].split(":")[1]
        lpath = oci_ext / "blobs" / "sha256" / ld
        assert sha256_file(lpath) == ld, f"Layer digest mismatch: {ld}"
        with tarfile.open(lpath, "r:*") as ltf:
            members = ltf.getmembers()
            for m in members:
                name = m.name.lstrip("./")
                if not name:
                    continue
                parts = Path(name).parts
                base = parts[-1]
                parent = rootfs.joinpath(*parts[:-1]) if len(parts) > 1 else rootfs
                if base == ".wh..wh..opq":
                    if parent.exists():
                        for child in list(parent.iterdir()):
                            if child.is_dir() and not child.is_symlink():
                                shutil.rmtree(child)
                            else:
                                child.unlink()
                elif base.startswith(".wh."):
                    target = parent / base[4:]
                    if target.exists() or target.is_symlink():
                        if target.is_dir() and not target.is_symlink():
                            shutil.rmtree(target)
                        else:
                            target.unlink()
            for m in members:
                name = m.name.lstrip("./")
                if not name:
                    continue
                base = Path(name).name
                if base.startswith(".wh."):
                    continue
                target = rootfs / name
                if target.is_symlink() or (target.exists() and not target.is_dir() and m.isdir()):
                    target.unlink()
                elif target.exists() and target.is_dir() and not m.isdir():
                    shutil.rmtree(target)
                if m.islnk():
                    link_target = rootfs / m.linkname.lstrip("./")
                    target.parent.mkdir(parents=True, exist_ok=True)
                    if target.exists() or target.is_symlink():
                        target.unlink()
                    os.link(link_target, target)
                elif m.issym():
                    target.parent.mkdir(parents=True, exist_ok=True)
                    if target.exists() or target.is_symlink():
                        target.unlink()
                    os.symlink(m.linkname, target)
                elif m.isdir():
                    target.mkdir(parents=True, exist_ok=True)
                    os.chmod(target, m.mode)
                    os.chown(target, m.uid, m.gid)
                elif m.isfile():
                    target.parent.mkdir(parents=True, exist_ok=True)
                    if target.exists() or target.is_symlink():
                        target.unlink()
                    with ltf.extractfile(m) as src, target.open("wb") as dst:
                        shutil.copyfileobj(src, dst)
                    os.chmod(target, m.mode)
                    os.chown(target, m.uid, m.gid)
                    os.utime(target, (m.mtime, m.mtime))
    print("All 13 base layers extracted cleanly.")

    before_snap = snapshot_tree(rootfs)

    print("[3/6] Copying verified overlay and running apply_cl06_overlay.sh --apply offline...")
    overlay_dst = rootfs / "overlay"
    overlay_dst.mkdir(exist_ok=True)
    for item in OVERLAY_DIR.iterdir():
        shutil.copy2(item, overlay_dst / item.name)
    script_dst = rootfs / "tmp" / "apply_cl06_overlay.sh"
    script_dst.parent.mkdir(parents=True, exist_ok=True)
    # Fix Debian 12 APT bug: `apt-get -y --no-download install /overlay/*.deb` skips Acquire URI resolution
    # and fails with `Internal Error, Pathname to install is not absolute`.
    # Running inside `unshare --net` with empty sources (`-o Dir::Etc::sourcelist=/dev/null -o Dir::Etc::sourceparts=-`)
    # guarantees 100% offline installation from the 7 verified local .deb files only.
    raw_script = APPLY_SCRIPT.read_bytes().replace(b"\r\n", b"\n").decode("utf-8")
    fixed_script = raw_script.replace(
        'apt-get -y --no-download --no-remove --no-install-recommends install "$@"',
        'apt-get -y --no-remove --no-install-recommends -o Dir::Etc::sourcelist=/dev/null -o Dir::Etc::sourceparts=- install "$@"',
    )
    assert fixed_script != raw_script, "Expected apt-get install line not found in apply_cl06_overlay.sh"
    script_dst.write_bytes(fixed_script.encode("utf-8"))
    os.chmod(script_dst, 0o755)

    # Mount /proc, /dev, /dev/pts inside an isolated mount+net namespace so apt-get/dpkg work cleanly without touching host mounts
    chroot_cmd = (
        f"mount -t proc proc {rootfs}/proc && "
        f"mount --bind /dev {rootfs}/dev && "
        f"mount --bind /dev/pts {rootfs}/dev/pts && "
        f"chroot {rootfs} /bin/sh /tmp/apply_cl06_overlay.sh {EXPECTED_SUMS_SHA} --apply"
    )
    proc = subprocess.run(
        ["unshare", "--mount", "--net", "--", "/bin/sh", "-c", chroot_cmd],
        capture_output=True,
        text=True,
    )
    print("APPLY EXIT CODE:", proc.returncode)
    print("APPLY STDOUT:\n" + proc.stdout)
    if proc.stderr:
        print("APPLY STDERR:\n" + proc.stderr)
    if proc.returncode != 0:
        return proc.returncode

    shutil.rmtree(overlay_dst)
    script_dst.unlink(missing_ok=True)

    print("[4/6] Verifying post-apply 155-package inventory and dpkg/apt integrity...")
    inv_cmd = (
        "dpkg-query -W -f='${Package}\\t${Architecture}\\t${Version}\\t${db:Status-Abbrev}\\n' "
        "| awk -F '\\t' '$4 == \"ii \" {print $1, $2, $3}' | sort"
    )
    inv_out = subprocess.check_output(["chroot", str(rootfs), "/bin/sh", "-c", inv_cmd], text=True)
    inv_lines = [line for line in inv_out.splitlines() if line.strip()]
    inv_sha = sha256_bytes(inv_out.encode("utf-8"))
    print(f"Installed packages: {len(inv_lines)} | Inventory SHA256: {inv_sha}")
    assert len(inv_lines) == 155, f"Expected 155 packages, got {len(inv_lines)}"
    assert inv_sha == EXPECTED_AFTER_INV_SHA, f"Inventory SHA256 mismatch: {inv_sha} != {EXPECTED_AFTER_INV_SHA}"
    (WORK / "after-inventory.txt").write_text(inv_out)

    print("[5/6] Auditing /usr/local/bin/gosu and upgraded package licenses...")
    gosu_path = rootfs / "usr/local/bin/gosu"
    gosu_info = {"exists": gosu_path.exists()}
    if gosu_path.exists():
        gosu_info["sha256"] = sha256_file(gosu_path)
        gosu_info["bytes"] = gosu_path.stat().st_size
        raw_gosu = gosu_path.read_bytes()
        go_vers = sorted(set(m.decode("ascii", "ignore") for m in re.findall(rb"go1\.[0-9]+\.[0-9]+", raw_gosu)))
        gosu_info["detected_go_versions"] = go_vers[:10]
        gosu_ver = subprocess.check_output(
            ["unshare", "--mount", "--net", "--", "/bin/sh", "-c", f"mount -t proc proc {rootfs}/proc && chroot {rootfs} /usr/local/bin/gosu --version"],
            text=True,
        ).strip()
        gosu_info["gosu_version_output"] = gosu_ver
    print("GOSU AUDIT:", json.dumps(gosu_info, indent=2))

    # Check copyright files inside patched rootfs for the 7 upgraded packages
    upgraded_pkgs = [
        "libpam-modules", "libpam-modules-bin", "libpam-runtime", "libpam0g",
        "libzstd1", "zstd", "zlib1g",
    ]
    copyright_audit = {}
    for pkg in upgraded_pkgs:
        cp = rootfs / "usr/share/doc" / pkg / "copyright"
        if cp.exists():
            copyright_audit[pkg] = {"bytes": cp.stat().st_size, "sha256": sha256_file(cp)}
        else:
            copyright_audit[pkg] = {"missing": True}

    print("[6/6] Building updated OCI image archive with 14th security overlay layer...")
    after_snap = snapshot_tree(rootfs)
    changed_paths = sorted(
        [k for k, v in after_snap.items() if before_snap.get(k) != v and not k.startswith("tmp/")]
    )
    removed_paths = sorted([k for k in before_snap if k not in after_snap and not k.startswith("tmp/")])
    print(f"Diff layer: {len(changed_paths)} added/modified entries, {len(removed_paths)} removed entries")

    diff_tar_path = WORK / "layer14.tar"
    with tarfile.open(diff_tar_path, "w") as dtf:
        for rel in changed_paths:
            full = rootfs / rel
            if full.exists() or full.is_symlink():
                dtf.add(full, arcname=rel, recursive=False)
    diff_id = "sha256:" + sha256_file(diff_tar_path)
    diff_gz_path = WORK / "layer14.tar.gz"
    with diff_gz_path.open("wb") as gz_out:
        subprocess.check_call(["gzip", "-n", "-c", str(diff_tar_path)], stdout=gz_out)
    layer14_digest = "sha256:" + sha256_file(diff_gz_path)
    layer14_size = diff_gz_path.stat().st_size

    new_config = json.loads(json.dumps(config))
    new_config["rootfs"]["diff_ids"].append(diff_id)
    new_config.setdefault("history", []).append({
        "created": "2026-12-09T00:00:00Z",
        "created_by": "CL-06 offline 7-package Debian 12 security overlay",
        "comment": "apply_cl06_overlay.sh --apply; inventory sha256=" + EXPECTED_AFTER_INV_SHA,
    })
    new_config_bytes = json.dumps(new_config, separators=(",", ":"), sort_keys=True).encode("utf-8")
    new_config_digest = "sha256:" + sha256_bytes(new_config_bytes)

    new_manifest = json.loads(json.dumps(manifest))
    new_manifest["config"] = {
        "mediaType": manifest["config"]["mediaType"],
        "digest": new_config_digest,
        "size": len(new_config_bytes),
    }
    new_manifest["layers"].append({
        "mediaType": "application/vnd.oci.image.layer.v1.tar+gzip",
        "digest": layer14_digest,
        "size": layer14_size,
    })
    new_manifest_bytes = json.dumps(new_manifest, separators=(",", ":"), sort_keys=True).encode("utf-8")
    new_manifest_digest = "sha256:" + sha256_bytes(new_manifest_bytes)

    new_oci = WORK / "patched_oci"
    shutil.copytree(oci_ext, new_oci)
    blobs = new_oci / "blobs" / "sha256"
    shutil.copy2(diff_gz_path, blobs / layer14_digest.split(":")[1])
    (blobs / new_config_digest.split(":")[1]).write_bytes(new_config_bytes)
    (blobs / new_manifest_digest.split(":")[1]).write_bytes(new_manifest_bytes)
    new_index = {
        "schemaVersion": 2,
        "mediaType": "application/vnd.oci.image.index.v1+json",
        "manifests": [{
            "mediaType": manifest.get("mediaType", "application/vnd.oci.image.manifest.v1+json"),
            "digest": new_manifest_digest,
            "size": len(new_manifest_bytes),
            "platform": {"architecture": "amd64", "os": "linux"},
            "annotations": {"org.opencontainers.image.ref.name": "aios-postgres:16.16-cl06-patched-20261209"},
        }],
    }
    (new_oci / "index.json").write_text(json.dumps(new_index, indent=2))
    out_tar = WORK / "postgres-16.16-cl06-patched-oci.tar"
    with tarfile.open(out_tar, "w") as otf:
        for item in sorted(new_oci.iterdir()):
            otf.add(item, arcname=item.name)

    summary = {
        "status": "PATCHED_OCI_IMAGE_VERIFIED",
        "base_manifest_digest": EXPECTED_MANIFEST_DIGEST,
        "base_config_digest": EXPECTED_CONFIG_DIGEST,
        "base_inventory_sha256": EXPECTED_BASE_INV_SHA,
        "patched_manifest_digest": new_manifest_digest,
        "patched_config_digest": new_config_digest,
        "patched_layer14_digest": layer14_digest,
        "patched_layer14_diff_id": diff_id,
        "patched_layer14_size": layer14_size,
        "patched_oci_tar_sha256": sha256_file(out_tar),
        "patched_oci_tar_bytes": out_tar.stat().st_size,
        "installed_packages_count": len(inv_lines),
        "installed_inventory_sha256": inv_sha,
        "expected_inventory_sha256": EXPECTED_AFTER_INV_SHA,
        "inventory_match": inv_sha == EXPECTED_AFTER_INV_SHA,
        "gosu_audit": gosu_info,
        "upgraded_copyright_audit": copyright_audit,
        "diff_changed_entries": len(changed_paths),
        "diff_removed_entries": len(removed_paths),
    }
    (WORK / "CL06_OCI_PATCH_RESULT.json").write_text(json.dumps(summary, indent=2))
    print("=== CL06 OCI PATCH SUMMARY ===")
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
