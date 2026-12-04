"""Install the locked Windows HIP SDK into the builder's virtual environment."""

import hashlib
from importlib.metadata import PackageNotFoundError, version
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_VERSION = "10.2.0a20260930"
DEFAULT_INDEX = "https://nightly.repo.amd.com/rocm/whl-next"
COMMON_PACKAGES = ("rocm", "rocm-sdk-core", "rocm-sdk-devel", "rocm-sdk-libraries")
DEVICE_PREFIX = "rocm-sdk-device-"


def bundled_profile(lock, architectures):
    devices = {DEVICE_PREFIX + arch for arch in architectures}
    selected = []
    packages = set()
    for line in lock.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        name, separator, source = line.partition(" @ ")
        if not separator:
            raise ValueError(f"Unexpected entry in {lock.name}: {line}")
        package = name.split("[", 1)[0]
        if package.startswith(DEVICE_PREFIX) and package not in devices:
            continue
        if package == "rocm":
            extras = ["libraries", "devel", *(f"device-{arch}" for arch in architectures)]
            name = f"rocm[{','.join(extras)}]"
        selected.append(name + separator + source)
        packages.add(package)
    required = set(COMMON_PACKAGES) | devices
    if missing := sorted(required - packages):
        raise ValueError(f"Unsupported ROCm profile ({', '.join(missing)}). Set STRATA_ROCM_LOCK.")
    return "".join(line + "\n" for line in selected).encode("utf-8")


def sdk_installed(sdk, desired_version, packages):
    try:
        if not all(version(package) == desired_version for package in packages):
            return False
    except PackageNotFoundError:
        return False
    if not sdk.is_file():
        return False
    root = subprocess.run([str(sdk), "path", "--root"], capture_output=True, text=True)
    return (root.returncode == 0
            and (Path(root.stdout.strip()) / "lib" / "llvm" / "bin" / "clang++.exe").is_file())


def prepare():
    if os.name != "nt" or sys.prefix == sys.base_prefix:
        raise ValueError("Run this Windows HIP setup inside its dedicated virtual environment.")
    architectures = sorted(set(os.environ.get("STRATA_HIP_ARCHS", "").lower().split(";")))
    if not all(re.fullmatch(r"gfx[0-9a-f]+", arch) for arch in architectures):
        raise ValueError("STRATA_HIP_ARCHS must list semicolon-separated AMD architecture names.")
    desired_version = os.environ.get("STRATA_ROCM_VERSION", DEFAULT_VERSION)
    index = os.environ.get("STRATA_ROCM_INDEX", DEFAULT_INDEX).rstrip("/")
    override = os.environ.get("STRATA_ROCM_LOCK")
    if override:
        lock = Path(override).resolve(strict=True)
        payload = lock.read_bytes()
    elif desired_version == DEFAULT_VERSION and index == DEFAULT_INDEX:
        lock = None
        payload = bundled_profile(ROOT / "strata-rocm-windows.lock", architectures)
    else:
        raise ValueError("Set STRATA_ROCM_LOCK to a reviewed lock for a custom ROCm index or version.")

    env_root = Path(sys.prefix)
    backend = ROOT / "strata-rocm-build.lock"
    expected = {
        "version": desired_version,
        "index": index,
        "architectures": architectures,
        "requirements_sha256": hashlib.sha256(payload).hexdigest(),
        "backend_sha256": hashlib.sha256(backend.read_bytes()).hexdigest(),
    }
    stamp = env_root / "strata-rocm.json"
    try:
        installed = json.loads(stamp.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        installed = None
    sdk = env_root / "Scripts" / "rocm-sdk.exe"
    packages = (*COMMON_PACKAGES, *(DEVICE_PREFIX + arch for arch in architectures))
    if installed == expected and sdk_installed(sdk, desired_version, packages):
        return

    print(f"Installing pinned ROCm {desired_version} for {', '.join(architectures)}")
    pip = [sys.executable, "-I", "-m", "pip", "install", "--disable-pip-version-check", "--require-hashes"]
    subprocess.run([*pip, "--only-binary=:all:", "-r", str(backend)], check=True)
    with tempfile.TemporaryDirectory(prefix="strata-rocm-", dir=env_root) as temporary:
        if lock is None:
            lock = Path(temporary) / "rocm.lock"
            lock.write_bytes(payload)
        subprocess.run([*pip, "--force-reinstall", "--no-index", "--no-build-isolation",
                        "-r", str(lock)], check=True)
        subprocess.run([str(sdk), "init"], check=True)
        if not sdk_installed(sdk, desired_version, packages):
            raise ValueError("The installed ROCm SDK does not match the requested version and architectures.")
        staged_stamp = Path(temporary) / "strata-rocm.json"
        staged_stamp.write_text(json.dumps(expected, indent=2) + "\n", encoding="utf-8")
        staged_stamp.replace(stamp)


if __name__ == "__main__":
    try:
        prepare()
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        raise SystemExit(f"ROCm setup failed: {error}") from None
