"""Run the generated assistant offline against a disposable router and feed."""
import gzip
import hashlib
import io
import os
from pathlib import Path
import re
import subprocess
import sys
import tarfile
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
BUILDER = ROOT / "scripts/build-installer.py"
NAME = "ps5-manage-full_0.3.6-r1_all.ipk"
FALLBACK = "python3-cryptography_41.0.7-r1_aarch64_generic.ipk"


def archive(name, data):
    out = io.BytesIO()
    with tarfile.open(mode="w:gz", fileobj=out) as tar:
        item = tarfile.TarInfo("./" + name)
        item.size = len(data)
        tar.addfile(item, io.BytesIO(data))
    return out.getvalue()


OPKG = r"""
echo "opkg $*" >>calls
case "$1" in
    print-architecture)
        [ "$SCENARIO" != lock ] || { echo 'Could not lock opkg'; exit 1; }
        echo "arch $OPKG_ARCH 10" ;;
    compare-versions)
        # Single '>' is inclusive on opkg.
        [ "$3" = '>>' ] && [ "$2" = 0.3.7-r1 ] ;;
    list-installed)
        if [ -f installed ]; then echo 'ps5-manage-full - 0.3.6-r1'; exit 0; fi
        echo 'nftables-nojson - 1'
        echo 'python3 - 3.11'
        if [ -n "$OLD" ]; then
            echo "ps5-manage-full - $OLD"
            echo 'python3-cryptography - 41.0.7-r1'
        fi
        if [ -f partial ]; then echo 'partial-package - 1'; fi ;;
    update)
        if [ "$SCENARIO" = retry ] && [ ! -e retried ]; then
            touch retried
            echo ' * opkg_download: Failed to download redacted-secret, wget returned 4.'
            echo ' * opkg_install_cmd: Cannot install package x.'
            exit 1
        fi
        if [ "$SCENARIO" = index-error ]; then echo 'private-secret'; exit 1; fi
        echo 'Downloading https://downloads.openwrt.org/releases/24.10.8/packages/aarch64_generic/packages/Packages.sig'
        if [ "$SCENARIO" = unsigned ]; then echo 'Signature check failed.'; fi
        echo 'Signature check passed.' ;;
    list)
        if [ "$2" != python3-cryptography ] || [ "$SCENARIO" = normal ]; then
            echo "$2 - 1"
        fi ;;
    --noaction)
        test "$SCENARIO" != unsatisfied ;;
    --cache)
        if [ "$SCENARIO" = partial ]; then
            touch partial
            echo ' * pkg_run_script: failed postinst'
            echo ' * opkg_download: Failed to download private-secret, wget returned 4.'
            exit 1
        fi
        touch installed ;;
    *) exit 99 ;;
esac
"""


class Installer(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = root = Path(tmp.name)
        control = (b"Package: ps5-manage-full\nVersion: 0.3.6-r1\nArchitecture: all\n"
                   b"Depends: python3-cryptography, python3, nftables\nInstalled-Size: 1000\n")
        self.ipk = root / NAME
        self.ipk.write_bytes(archive("control.tar.gz", archive("control", control)))
        self.release = [root / (a + "-" + NAME) for a in ("arm64", "x86_64")]
        for path in self.release:
            path.write_bytes(self.ipk.read_bytes())
        self.script = root / "install.sh"
        self.build("--tag", "v0.3.6-beta.16", *self.release)
        self.firmware()
        (root / "keys").mkdir()
        (root / "keys/d310c6f2833e97f7").touch()
        (root / "opkg.conf").write_text("option check_signature\n")
        (root / "distfeeds.conf").write_text("src/gz openwrt_packages "
            "https://downloads.openwrt.org/releases/24.10.8/packages/aarch64_generic/packages\n")
        (root / "Packages.sig").write_text("fixture")
        data = b"x" * 917270
        (root / FALLBACK).write_bytes(data)
        digest = hashlib.sha256(data).hexdigest()
        self.index(digest)
        # Only this private test copy can use the test directories, fixtures
        # and command stubs. The release installer has no such switches.
        text = self.script.read_text()
        text = text.replace("PATH=/usr/sbin", 'PATH="$PWD/bin":/usr/sbin')
        text = text.replace("/tmp/ps5-install.", "./ps5-install.")
        text = text.replace("/etc/openwrt_release", "./release")
        text = text.replace("/etc/opkg.conf", "./opkg.conf").replace("/etc/opkg/", "./")
        text = re.sub(r"^FALLBACK_SHA=.*$", "FALLBACK_SHA=" + digest, text, flags=re.M)
        self.script.write_text(text)
        (root / "bin").mkdir()
        self.command("opkg", OPKG)
        self.command("id", "echo 0")
        self.command("uci", "echo en")
        self.command("date", 'echo "$NOW"')
        self.command("df", 'echo "disk 100000 0 $FREE 0% /"')
        self.command("sleep", ":")
        self.command("python3", 'test "$SCENARIO" != broken')
        self.command("usign", 'echo verify >> calls; test "$SCENARIO" != bad-signature')
        self.command("wget", r"""
            echo "wget $5" >>calls
            cp "./${5##*/}" "$4"
        """)
        self.command("sha256sum", f""""{sys.executable}" -I -B -c 'import hashlib,sys
print(hashlib.sha256(open(sys.argv[1],"rb").read()).hexdigest(),sys.argv[1])' "$1" """)

    def index(self, digest, arch="aarch64_generic"):
        raw = ("Package: python3-cryptography\nVersion: 41.0.7-r1\n"
               f"Architecture: {arch}\nFilename: {FALLBACK}\nSize: 917270\nSHA256sum: {digest}\n")
        (self.root / "Packages.gz").write_bytes(gzip.compress(raw.encode()))

    def build(self, *args, ok=True):
        p = subprocess.run([sys.executable, "-B", BUILDER, "--output", self.script, *args],
                           capture_output=True, text=True)
        self.assertEqual(p.returncode == 0, ok, p.stderr)

    def command(self, name, script):
        path = self.root / "bin" / name
        path.write_text("#!/bin/sh\nset -eu\n" + script + "\n")
        path.chmod(0o755)

    def firmware(self, arch="aarch64_generic", revision="r29233-443ec4032a"):
        (self.root / "release").write_text("DISTRIB_ID=OpenWrt\nDISTRIB_RELEASE=24.10.8\n"
            f"DISTRIB_ARCH={arch}\nDISTRIB_REVISION={revision}\n")

    def run_helper(self, *args, ok=True, scenario="", old="", arch="aarch64_generic",
                   now="1798850000", free="99999"):
        feeds = self.root / "distfeeds.conf"
        before = feeds.read_bytes()
        calls = self.root / "calls"
        calls.write_text("")
        p = subprocess.run(["sh", self.script, *args], input="", capture_output=True, text=True,
                           cwd=self.root, timeout=10, env=dict(os.environ, SCENARIO=scenario,
                           OPKG_ARCH=arch, OLD=old, NOW=now, FREE=free))
        log = calls.read_text()
        self.assertEqual(p.returncode == 0, ok, (p.stdout, p.stderr, log))
        self.assertEqual(feeds.read_bytes(), before)
        self.assertNotIn("secret", p.stdout + p.stderr)
        self.assertFalse(list(self.root.glob("ps5-install.*")))
        if not ok and scenario != "partial":
            self.assertNotIn("opkg --cache", log)
        return log, p.stdout + p.stderr

    def test_offline_and_cancel(self):
        for args in (("--check", "--ipk", NAME), ("--check", "--lang", "ja"), ()):
            log, _ = self.run_helper(*args, ok=bool(args))
            self.assertNotRegex(log, "update|wget|--cache")

    def test_direct(self):
        log, _ = self.run_helper("--yes", scenario="normal")
        self.assertIn("v0.3.6-beta.16/arm64-" + NAME, log)
        self.assertNotIn("Packages.gz", log)
        self.assertEqual(log.count("opkg --cache"), 1)

    def test_signed_fallback_and_retry(self):
        log, result = self.run_helper("--ipk", NAME, "--yes", scenario="retry")
        self.assertEqual(log.count("opkg update"), 2)
        self.assertIn("PS5_INSTALL_FALLBACK=python3-cryptography", result)
        self.assertLess(log.index("verify"), log.index(FALLBACK))
        self.assertIn(FALLBACK, log.split("opkg --cache")[1])

    def test_current_does_not_reinstall_or_downgrade(self):
        log, _ = self.run_helper("--yes", old="0.3.6-r1")
        self.assertNotRegex(log, "update|wget|--cache")
        self.run_helper("--yes", old="0.3.7-r1", ok=False)

    def test_local_upgrade(self):
        log, _ = self.run_helper("--yes", "--ipk", NAME, old="0.3.5-r1")
        self.assertNotRegex(log, "update|wget")
        self.assertIn("opkg --noaction", log)

    def test_hash_mismatch(self):
        self.ipk.write_bytes(b"invalid")
        log, _ = self.run_helper("--yes", "--ipk", NAME, ok=False)
        self.assertNotRegex(log, "update|wget")

    def test_reject_invalid_inputs(self):
        for mode in ("bad-signature", "index-error", "unsigned", "unsatisfied", "lock"):
            with self.subTest(mode=mode):
                log, _ = self.run_helper("--yes", "--ipk", NAME, ok=False, scenario=mode)
                if mode in ("index-error", "unsigned"):
                    self.assertNotIn("wget", log)
        self.run_helper("--yes", "--ipk", NAME, old="0.3.5-r1", scenario="broken", ok=False)
        self.run_helper("--yes", "--ipk", NAME, now="1806537600", ok=False)
        self.run_helper("--yes", "--ipk", NAME, free="1", ok=False)

    def test_unknown_architecture_and_firmware(self):
        self.run_helper("--yes", arch="x86_64", ok=False)
        self.firmware(revision="custom")
        self.run_helper("--yes", "--ipk", NAME, ok=False)
        self.firmware(arch="aarch64_cortex-a72")
        self.run_helper("--yes", "--ipk", NAME, arch="aarch64_cortex-a72", ok=False)

    def test_modified_dependency(self):
        (self.root / FALLBACK).write_bytes(b"z" * 917270)
        self.run_helper("--yes", "--ipk", NAME, ok=False)
        self.index("0" * 64)
        log, _ = self.run_helper("--yes", "--ipk", NAME, ok=False)
        self.assertNotIn(FALLBACK, log)

    def test_postinstall_error_is_not_retried(self):
        log, result = self.run_helper("--yes", "--ipk", NAME, ok=False, scenario="partial")
        self.assertEqual(log.count("opkg --cache"), 1)
        self.assertIn("partial-package", result)

    def test_builder_rejects_unmatched_inputs(self):
        self.build("--tag", "v0.3.5-beta.16", *self.release, ok=False)
        self.build("--tag", "v0.3.6-beta.16", self.release[0], ok=False)
        self.build(self.ipk)
        self.assertIn("TAG=''", self.script.read_text())


if __name__ == "__main__":
    unittest.main()
