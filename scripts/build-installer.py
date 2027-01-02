"""Bind the BusyBox installer to the exact data-only IPKs tested for a release."""
import argparse
from email.parser import BytesHeaderParser
import hashlib
import io
from pathlib import Path
import re
import tarfile


def inspect_ipk(path):
    with tarfile.open(path, "r:gz") as outer:
        control = outer.extractfile("./control.tar.gz").read()
    with tarfile.open(fileobj=io.BytesIO(control), mode="r:gz") as archive:
        meta = BytesHeaderParser().parsebytes(archive.extractfile("./control").read())
    version = meta["Version"]
    deps = tuple(dep.strip() for dep in meta["Depends"].split(","))
    if (meta["Package"] != "ps5-manage-full" or meta["Architecture"] != "all"
            or not re.fullmatch(r"\d+\.\d+\.\d+-r\d+", version)
            or not all(re.fullmatch(r"[a-z0-9.+-]+", dep) for dep in deps)
            or "python3-cryptography" not in deps):
        raise ValueError("Unexpected IPK control metadata")
    return version, deps, int(meta["Installed-Size"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--tag", help="Beta tag. Omit for a local-only installer.")
    parser.add_argument("packages", nargs="+", type=Path)
    args = parser.parse_args()
    version, deps, size = inspect_ipk(args.packages[0])
    basename = f"ps5-manage-full_{version}_all.ipk"
    archs = ("arm64", "x86_64")
    if args.tag:
        release = re.escape(version.split("-")[0])
        if not re.fullmatch(rf"v{release}-beta\.\d+", args.tag):
            parser.error("The tag must match the IPK version")
        paths = sorted(args.packages, key=lambda path: path.name)
        if [p.name for p in paths] != [f"{a}-{basename}" for a in archs]:
            parser.error("Expected exactly the ARM64 and x86_64 release IPKs")
        if inspect_ipk(paths[1]) != (version, deps, size):
            parser.error("Inconsistent metadata across build runners")
    else:
        if len(args.packages) != 1 or args.packages[0].name != basename:
            parser.error("Local builds require one unprefixed IPK")
        paths = args.packages * 2
    template = Path(__file__).with_name("install.sh.in").read_text(encoding="utf-8")
    values = dict(TAG=args.tag or "", VERSION=version, DEPS=" ".join(deps),
                  ROOT_KIB=str((size + 1023) // 1024), TMP_KIB=str(max(p.stat().st_size for p in paths) // 1024 + 1))
    for arch, path in zip(archs, paths):
        values[arch.upper()] = hashlib.sha256(path.read_bytes()).hexdigest()
    script = re.sub(r"@([A-Z0-9_]+)@", lambda m: values[m[1]], template)
    args.output.write_text(script, encoding="utf-8")
    args.output.chmod(0o755)


if __name__ == "__main__":
    main()
