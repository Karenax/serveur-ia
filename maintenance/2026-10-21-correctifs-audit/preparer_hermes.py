"""Préparer un runtime Hermes privé et ses dépendances publiques verrouillées."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "maintenance"))
from verrous_runtime import OUT, verified_lock

PROFILE = "hermes-fred"
SOURCE_COMMIT = "79651b71bd56efd76d06f3de1df64dde09b58ff3"
PATCH_SHA256 = "abc01d48c02bac63534e7413d2bda3d13f5b54c489133426be3d223042270671"


def clean_environment():
    allowed = {
        "SYSTEMROOT", "WINDIR", "COMSPEC", "PATH", "USERPROFILE", "LOCALAPPDATA",
        "APPDATA", "HOME", "HOMEDRIVE", "HOMEPATH", "TEMP", "TMP", "PROCESSOR_ARCHITECTURE",
        "NUMBER_OF_PROCESSORS", "PROGRAMFILES", "PROGRAMFILES(X86)", "HTTP_PROXY",
        "HTTPS_PROXY", "NO_PROXY", "UV_CACHE_DIR",
    }
    env = {key: value for key, value in os.environ.items() if key.upper() in allowed}
    env.update(UV_NO_PROGRESS="1", PYTHONDONTWRITEBYTECODE="1")
    return env


def run(command, **kwargs):
    return subprocess.run(command, check=True, timeout=600, **kwargs)


def inspect_runtime(python, source, expected, env):
    probe = """
from importlib.metadata import distributions
from importlib.util import find_spec
import json, re, sys
packages = {re.sub(r'[-_.]+', '-', item.metadata['Name'].lower()): item.version for item in distributions()}
editable = find_spec('hermes_cli')
print(json.dumps({'packages': packages, 'source': editable.origin if editable else None,
                  'python_version': sys.version.split()[0]}))
"""
    result = run([str(python), "-I", "-B", "-c", probe], env=env, capture_output=True, text=True)
    observed = json.loads(result.stdout)
    local_version = observed["packages"].pop("hermes-agent", None)
    if local_version != "0.0.0" or observed["packages"] != expected:
        raise ValueError("Les paquets installés diffèrent du verrou Hermes.")
    module = observed["source"]
    if not module or Path(module).resolve() != source / "hermes_cli/__init__.py":
        raise ValueError("Le module Hermes importé diffère du checkout préparé.")
    return observed


def prepare(destination, source_repository, base_python, uv, *, offline):
    manifest = json.loads((OUT / "manifest.json").read_text(encoding="utf-8-sig"))
    lock = verified_lock(PROFILE, manifest=manifest)
    expected = manifest["environments"][PROFILE]
    expected_packages = {re.sub(r"[-_.]+", "-", name.lower()): version
                         for name, version in expected["packages"].items()}
    if len(expected_packages) != len(expected["packages"]):
        raise ValueError("Le manifeste Hermes contient des noms de distribution dupliqués.")
    lock_bytes = lock.read_bytes()
    if hashlib.sha256(lock_bytes).hexdigest() != expected["sha256"]:
        raise ValueError("Le verrou Hermes a changé pendant le précontrôle.")
    patch = lock.with_name(f"{PROFILE}.patch")
    patch_bytes = patch.read_bytes().replace(b'\r\n', b'\n')
    if hashlib.sha256(patch_bytes).hexdigest() != PATCH_SHA256:
        raise ValueError("Le patch Hermes diffère de l’empreinte approuvée.")

    destination = destination.resolve()
    source_repository = source_repository.resolve(strict=True)
    base_python = base_python.resolve(strict=True)
    uv = Path(uv).resolve(strict=True)
    local = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData/Local"))
    private_runtime = ROOT / "toolchain/hermes-security-runtime"
    legacy_runtime = local / "Fred/runtime-security/hermes-20261021"
    protected = (source_repository, private_runtime / "source", private_runtime / "venv",
                 legacy_runtime, local / "hermes")
    if any(destination.is_relative_to(path.resolve()) for path in protected):
        raise ValueError("Choisir un nouveau dossier séparé des installations et du dépôt source Hermes.")
    if os.path.lexists(destination):
        raise ValueError(f"Le dossier candidat existe déjà ({destination}).")

    env = clean_environment()
    python_probe = "import sys, sysconfig; print(sys.implementation.name, *sys.version_info[:2], sysconfig.get_platform())"
    architecture = run([str(base_python), "-I", "-B", "-c", python_probe],
                       env=env, capture_output=True, text=True).stdout.strip()
    if architecture != "cpython 3 14 win-amd64":
        raise ValueError("Le verrou Hermes exige CPython 3.14 Windows 64 bits.")

    git = ["git", "--no-replace-objects", "-c", f"safe.directory={source_repository.as_posix()}",
           "-C", str(source_repository)]
    commit = subprocess.run([*git, "rev-parse", "--verify", f"{SOURCE_COMMIT}^{{commit}}"],
                            env=env, capture_output=True, text=True, timeout=30)
    if commit.returncode or commit.stdout.strip() != SOURCE_COMMIT:
        raise ValueError(f"Le dépôt fourni ne contient pas le commit Hermes attendu ({SOURCE_COMMIT}).")

    destination.mkdir(parents=True)
    source = destination / "source"
    source.mkdir()
    with tempfile.TemporaryFile(dir=destination) as archive:
        run([*git, "archive", "--format=zip", SOURCE_COMMIT], env=env, stdout=archive)
        archive.seek(0)
        with ZipFile(archive) as snapshot:
            extract_root = str(source)
            if os.name == "nt" and not extract_root.startswith("\\\\?\\"):
                extract_root = ("\\\\?\\UNC\\" + extract_root[2:] if extract_root.startswith("\\\\")
                                else "\\\\?\\" + extract_root)
            snapshot.extractall(extract_root)
    (destination / patch.name).write_bytes(patch_bytes)
    (destination / lock.name).write_bytes(lock_bytes)
    apply_patch = ["git", "-c", "core.autocrlf=false", "-C", str(source), "apply"]
    patch_env = dict(env, GIT_CEILING_DIRECTORIES=str(destination))
    run([*apply_patch, "--check", str(destination / patch.name)], env=patch_env)
    run([*apply_patch, str(destination / patch.name)], env=patch_env)

    venv = destination / "venv"
    python = venv / "Scripts/python.exe"
    command = [str(uv), "--no-config"]
    public_network = ["--offline"] if offline else []
    run([*command, "venv", "--offline", "--no-python-downloads", "--python", str(base_python),
         str(venv)], env=env, cwd=destination)
    run([*command, "pip", "sync", *public_network, "--default-index", "https://pypi.org/simple",
         "--require-hashes", "--no-build", "--link-mode", "hardlink", "--python", str(python),
         str(destination / lock.name)], env=env, cwd=destination)
    run([*command, "pip", "install", "--offline", "--no-deps", "--no-build-isolation",
         "--python", str(python), "--editable", str(source)], env=env, cwd=destination)
    run([*command, "pip", "check", "--offline", "--python", str(python)], env=env, cwd=destination)
    observed = inspect_runtime(python, source, expected_packages, env)

    receipt = {
        "format": 1, "validated": True, "source": str(source), "python": str(python),
        "source_commit": SOURCE_COMMIT, "patch_sha256": PATCH_SHA256,
        "runtime_lock": lock.relative_to(ROOT).as_posix(), "runtime_lock_sha256": expected["sha256"],
        "public_packages": len(observed["packages"]), "pyav": observed["packages"]["av"],
        "python_version": observed["python_version"],
    }
    receipt_path = destination / "candidate.json"
    with receipt_path.open("x", encoding="utf-8", newline="\n") as output:
        json.dump(receipt, output, ensure_ascii=False, indent=2)
        output.write("\n")
    return receipt_path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--destination", type=Path, required=True)
    parser.add_argument("--source-repository", type=Path, required=True)
    parser.add_argument("--base-python", type=Path, required=True)
    parser.add_argument("--uv", type=Path)
    parser.add_argument("--offline", action="store_true", help="Réutiliser exclusivement les archives du cache uv.")
    args = parser.parse_args()
    uv = args.uv or shutil.which("uv")
    if uv is None:
        parser.error("uv introuvable. Fournir son chemin avec --uv.")
    try:
        receipt = prepare(args.destination, args.source_repository, args.base_python, uv, offline=args.offline)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        parser.error(str(error))
    print(f"Candidat Hermes préparé dans {receipt}.")


if __name__ == "__main__":
    main()
