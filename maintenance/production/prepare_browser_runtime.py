#!/usr/bin/env python3
"""Assemble l'archive navigateur légère browser-1260.tar.xz.

Le dossier browser/ est celui préparé par client-tauri/Prepare-Browser.ps1 :
il contient l'ancien Chromium complet (chromium/), son inventaire et les
fichiers communs (node, playwright-core, script du navigateur, licences).
La coquille vient du cache Playwright, dossier chrome-headless-shell-win64
de chromium_headless_shell-1260.

L'archive remplace l'ancien Chromium par la coquille, sous chromium/. Elle ne
contient que des fichiers, triés par nom relatif POSIX, avec des métadonnées
fixes (mtime 0, uid/gid 0, mode 0644) pour rester reproductible.

Exemple :
    python -I -B maintenance/production/prepare_browser_runtime.py \
        --source D:/temp/browser-4.0.81 \
        --shell "%LOCALAPPDATA%/ms-playwright/chromium_headless_shell-1260/chrome-headless-shell-win64" \
        --output D:/temp/browser-1260.tar.xz
"""

import argparse
import hashlib
import json
import os
import re
import stat
import sys
import tarfile
from pathlib import Path

VERSION = "1260"
INVENTORY = "inventaire-browser.json"
CHROMIUM_PREFIX = "chromium/"
SHELL_DIR_NAME = "chrome-headless-shell-win64"
SHELL_VERSION_DIR = f"chromium_headless_shell-{VERSION}"
SHELL_REQUIRED = (
    "chrome-headless-shell.exe",
    "LICENSE.headless_shell",
    "ABOUT",
    "icudtl.dat",
    "v8_context_snapshot.bin",
    "libEGL.dll",
    "libGLESv2.dll",
    "vk_swiftshader.dll",
    "vk_swiftshader_icd.json",
    "vulkan-1.dll",
    "D3DCompiler_47.dll",
    "dxcompiler.dll",
    "headless_command_resources.pak",
    "headless_lib_data.pak",
    "headless_lib_strings.pak",
)
SOURCE_REQUIRED = (
    "kiara_browser.cjs",
    "chromium-LICENSE.txt",
    "node/node.exe",
    "node/LICENSE",
    "node_modules/playwright-core/package.json",
    "node_modules/playwright-core/LICENSE",
    "node_modules/playwright-core/NOTICE",
)
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
BLOCK = 1024 * 1024


def fail(message):
    raise SystemExit(f"Erreur : {message}")


def sha256_file(path):
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(BLOCK), b""):
            digest.update(block)
    return digest.hexdigest()


def is_reparse(entry_stat):
    flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
    return bool(getattr(entry_stat, "st_file_attributes", 0) & flag)


def iter_regular_files(root, label):
    """Parcourt root et refuse tout élément indirect, spécial ou illisible."""
    stack = [root]
    while stack:
        directory = stack.pop()
        try:
            entries = sorted(os.scandir(directory), key=lambda entry: entry.name)
        except OSError as error:
            fail(f"Lecture impossible de {label} ({directory}) : {error}")
        for entry in entries:
            try:
                entry_stat = entry.stat(follow_symlinks=False)
            except OSError as error:
                fail(f"Lecture impossible de {label} ({entry.path}) : {error}")
            if entry.is_symlink() or is_reparse(entry_stat):
                fail(f"Lien indirect refusé dans {label} : {entry.path}")
            if stat.S_ISDIR(entry_stat.st_mode):
                stack.append(Path(entry.path))
            elif stat.S_ISREG(entry_stat.st_mode):
                yield Path(entry.path)
            else:
                fail(f"Élément spécial refusé dans {label} : {entry.path}")


def relative_posix(path, root):
    return path.relative_to(root).as_posix()


def load_inventory(source):
    path = source / INVENTORY
    if not path.is_file():
        fail(f"{INVENTORY} absent de {source} : dossier non préparé par Prepare-Browser.ps1.")
    try:
        inventory = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as error:
        fail(f"{INVENTORY} illisible : {error}")
    if not isinstance(inventory, dict):
        fail(f"{INVENTORY} invalide.")
    if inventory.get("format") != 1 or inventory.get("prepared_by") != (
            "client-tauri/Prepare-Browser.ps1") or inventory.get("package") != "browser":
        fail(f"{INVENTORY} non produit par Prepare-Browser.ps1 pour le paquet browser.")
    return inventory


def check_versions(inventory, shell):
    chromium = inventory.get("chromium")
    if not isinstance(chromium, dict):
        fail(f"Entrée chromium absente de {INVENTORY}.")
    if str(chromium.get("revision")) != VERSION:
        fail(f"Révision Chromium inattendue : {chromium.get('revision')} au lieu de {VERSION}.")
    if not str(chromium.get("version") or "").strip():
        fail("Version Chromium absente de l'inventaire.")
    if shell.name != SHELL_DIR_NAME:
        fail(f"Coquille attendue : dossier {SHELL_DIR_NAME}, reçu {shell.name}.")
    revision_root = shell
    while revision_root.name != SHELL_VERSION_DIR:
        if revision_root.parent == revision_root:
            fail(f"La coquille ne provient pas du dossier {SHELL_VERSION_DIR}.")
        revision_root = revision_root.parent
    if not (revision_root / "INSTALLATION_COMPLETE").is_file():
        fail(f"Installation incomplète du cache Playwright ({revision_root}).")


def source_files(source, inventory):
    declared = {}
    for entry in inventory.get("files") or []:
        if not isinstance(entry, dict):
            fail(f"Entrée de fichier invalide dans {INVENTORY}.")
        relative = entry.get("path")
        if not isinstance(relative, str) or not relative or "\\" in relative:
            fail(f"Chemin invalide dans {INVENTORY} : {relative!r}")
        if relative.startswith(CHROMIUM_PREFIX) or relative == INVENTORY:
            continue
        digest = str(entry.get("sha256") or "").lower()
        size = entry.get("bytes")
        if not SHA256_RE.match(digest) or not isinstance(size, int) or size < 0:
            fail(f"Empreinte invalide dans {INVENTORY} pour {relative}.")
        if relative in declared:
            fail(f"Fichier déclaré deux fois dans {INVENTORY} : {relative}")
        declared[relative] = (size, digest)

    actual = {}
    for path in iter_regular_files(source, "la source browser"):
        relative = relative_posix(path, source)
        if relative == INVENTORY or relative.startswith(CHROMIUM_PREFIX):
            continue
        actual[relative] = path

    foreign = sorted(set(actual) - set(declared))
    if foreign:
        fail(f"Fichiers hors inventaire : {', '.join(foreign[:5])}")
    missing = sorted(set(declared) - set(actual))
    if missing:
        fail(f"Fichiers déclarés absents : {', '.join(missing[:5])}")
    for relative in sorted(actual):
        path = actual[relative]
        size, digest = declared[relative]
        if path.stat().st_size != size:
            fail(f"Taille modifiée : {relative} ({path.stat().st_size} au lieu de {size}).")
        if sha256_file(path) != digest:
            fail(f"Empreinte modifiée : {relative} (inventaire non conforme).")

    absent = [relative for relative in SOURCE_REQUIRED if relative not in actual]
    if absent:
        fail(f"Fichiers attendus absents de la source : {', '.join(absent)}")
    return actual


def shell_files(shell):
    actual = {}
    for path in iter_regular_files(shell, "la coquille"):
        actual[relative_posix(path, shell)] = path
    absent = [relative for relative in SHELL_REQUIRED if relative not in actual]
    if absent:
        fail(f"Fichiers attendus absents de la coquille : {', '.join(absent)}")
    if not (shell / "chrome-headless-shell.exe").stat().st_size:
        fail("chrome-headless-shell.exe est vide.")
    locales = [name for name in actual if name.startswith("locales/") and name.endswith(".pak")]
    if not locales:
        fail("Aucun fichier de langue (.pak) dans la coquille.")
    return actual


def build_plan(source_paths, shell_paths):
    plan = dict(source_paths)
    for relative, path in shell_paths.items():
        archived = CHROMIUM_PREFIX + relative
        if archived in plan:
            fail(f"Deux sources produisent le même fichier livré : {archived}")
        plan[archived] = path
    return [(relative, plan[relative]) for relative in sorted(plan)]


def write_archive(output, plan):
    if output.exists():
        fail(f"L'archive existe déjà : {output} (la retirer pour la reconstruire).")
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_name(output.name + ".part")
    if temporary.exists():
        fail(f"Fichier temporaire résiduel : {temporary}")
    try:
        with tarfile.open(temporary, mode="w:xz", preset=3) as archive:
            for relative, path in plan:
                info = tarfile.TarInfo(relative)
                info.size = path.stat().st_size
                info.mtime = 0
                info.mode = 0o644
                info.uid = 0
                info.gid = 0
                info.uname = ""
                info.gname = ""
                info.type = tarfile.REGTYPE
                with path.open("rb") as handle:
                    archive.addfile(info, handle)
        os.replace(temporary, output)
    except BaseException:
        if temporary.exists():
            temporary.unlink()
        raise


def main(argv=None):
    parser = argparse.ArgumentParser(
        description=f"Construit l'archive navigateur légère browser-{VERSION}.tar.xz.")
    parser.add_argument("--source", required=True, type=Path,
                        help="Dossier browser préparé par Prepare-Browser.ps1.")
    parser.add_argument("--shell", required=True, type=Path,
                        help=f"Dossier {SHELL_DIR_NAME} de {SHELL_VERSION_DIR}.")
    parser.add_argument("--output", required=True, type=Path,
                        help=f"Archive à produire (browser-{VERSION}.tar.xz).")
    options = parser.parse_args(argv)

    source = options.source.resolve()
    shell = options.shell.resolve()
    output = options.output.resolve()
    for label, root in (("source", source), ("coquille", shell)):
        if not root.is_dir():
            fail(f"Dossier {label} absent : {root}")
    for label, root in (("la source", source), ("la coquille", shell)):
        if output == root or root in output.parents:
            fail(f"L'archive ne doit pas être écrite dans {label}.")

    inventory = load_inventory(source)
    check_versions(inventory, shell)
    source_paths = source_files(source, inventory)
    shell_paths = shell_files(shell)
    plan = build_plan(source_paths, shell_paths)
    write_archive(output, plan)

    print(f"Archive navigateur préparée : {output}")
    print(f"Révision Chromium {VERSION} ({inventory['chromium'].get('version')}), "
          f"{len(source_paths)} fichiers communs + {len(shell_paths)} fichiers de coquille.")
    print(f"Taille : {output.stat().st_size} octets")
    print(f"SHA-256 : {sha256_file(output)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
