"""Run the installed doctor's offline probe against disposable package metadata."""
import gzip
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest


class DoctorTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        script = Path("ps5-manage-full/files/ps5-manage-doctor").read_text()
        # Substitute only the test copy. The production probe has no configurable
        # executable, package paths, command strings or network targets.
        for original, fixture in (("/etc/openwrt_release", "release"),
                                  ("/usr/lib/opkg/status", "status"),
                                  ("/var/opkg-lists/openwrt_packages", "index"),
                                  ("/usr/bin/python3", "./python3")):
            script = script.replace(original, fixture)
        self.doctor = self.root / "doctor"
        self.doctor.write_text(script)
        self.py = self.root / "python3"
        self.py.write_text(f"""#!/bin/sh
test "$*" = '-I -B -' || exit 1
{{ echo 'import sys; sys.path.insert(0, ".")'; cat; }} | "{sys.executable}" -I -B -S -
""")
        self.py.chmod(0o755)
        self.release = self.root / "release"
        self.release.write_text("DISTRIB_ARCH='aarch64_cortex-a53'\n")
        self.status = self.root / "status"
        self.status.write_text("Package: python3-cryptography\nStatus: install user installed\n")
        self.index = self.root / "index"
        self.index.write_bytes(gzip.compress(b"Package: python3-cryptography\nVersion: 41.0.7-r1\n"))
        self.crypto = self.root / "cryptography"
        for module in ("__init__.py", "x509.py", "hazmat/primitives/ciphers/aead.py",
                       "hazmat/primitives/kdf/scrypt.py"):
            path = self.crypto / module
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("AESGCM = Scrypt = object\n")

    def check(self, **expected):
        reply = subprocess.run(["sh", "doctor", "--dependencies"], check=True, cwd=self.root,
                               capture_output=True, text=True, timeout=9)
        self.assertNotIn("secret", reply.stdout + reply.stderr)
        self.assertFalse(list(self.root.rglob("*.pyc")))
        data = json.loads(reply.stdout)
        self.assertEqual(set(data), {"architecture", "free_kib", "package", "index",
                                     "cryptography", "python", "code"})
        self.assertGreater(data["free_kib"], 0)
        for key, value in expected.items():
            self.assertEqual(data[key], value, key)

    def test_installed_and_feed_listing_are_independent(self):
        self.check(architecture="aarch64_cortex-a53", package="installed", index="listed",
                   cryptography="ok", python="ok", code="ok")
        self.index.write_text("Package: python3-cryptography-src\nVersion: 41.0.7-r1\n")
        self.check(package="installed", index="unlisted", code="D205")
        self.status.write_text("Package: python3-cryptography\nStatus: deinstall ok not-installed\n")
        self.check(package="missing", index="unlisted", code="D203")

    def test_unusable_modules(self):
        (self.crypto / "x509.py").write_text('raise ImportError("secret")')
        self.check(python="ok", cryptography="broken", code="D204")
        self.crypto.rename(self.root / "unavailable")
        self.check(package="installed", cryptography="missing", code="D204")
        self.py.write_text("#!/bin/sh\necho secret; exit 1\n")
        self.check(python="broken", cryptography="unknown", code="D202")
        self.py.unlink()
        self.check(python="missing", cryptography="unknown", code="D201")

    def test_cache_and_database_failures(self):
        self.index.write_bytes(self.index.read_bytes()[:-6])  # gzip with a missing trailer
        self.check(index="unknown", code="unknown")
        self.index.unlink()
        self.status.unlink()
        self.release.write_text("DISTRIB_ARCH='$(echo secret)'\n")
        self.check(architecture="unknown", package="unknown", index="unknown", code="unknown")


if __name__ == "__main__":
    unittest.main()
