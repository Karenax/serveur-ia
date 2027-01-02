"""Vérifie un dossier browser/ préparé par client-tauri/Prepare-Browser.ps1.

Usage :
    python client-tauri/test_browser_package.py --package D:/temp/browser-4.0.77

Vérification indépendante, en lecture seule : inventaire SHA-256 complet,
aucun fichier étranger, versions Node/playwright-core/Chromium et licences.
"""

import argparse
import hashlib
import json
import sys
from pathlib import Path

INVENTORY = "inventaire-browser.json"
REQUIRED = (
    "kiara_browser.cjs",
    "node/node.exe",
    "node/LICENSE",
    "node_modules/playwright-core/package.json",
    "node_modules/playwright-core/LICENSE",
    "node_modules/playwright-core/NOTICE",
    "chromium/chrome.exe",
)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def collect(directory: Path) -> dict:
    return {
        path.relative_to(directory).as_posix(): path
        for path in sorted(directory.rglob("*"))
        if path.is_file()
    }


def verify(package: Path) -> list[str]:
    errors = []
    inventory_path = package / INVENTORY
    if not inventory_path.is_file():
        return [f"{INVENTORY} absent de {package}"]
    inventory = json.loads(inventory_path.read_text(encoding="utf-8"))
    if inventory.get("format") != 1 or inventory.get("prepared_by") != "client-tauri/Prepare-Browser.ps1":
        errors.append("inventaire non produit par Prepare-Browser.ps1")
    if inventory.get("package") != "browser":
        errors.append("paquet attendu : browser")

    listed = inventory.get("files") or []
    if not isinstance(listed, list) or len(listed) < len(REQUIRED):
        return errors + ["liste de fichiers incomplète"]

    present = collect(package)
    declared = set()
    for entry in listed:
        relative = entry.get("path")
        if not relative or relative in declared:
            errors.append(f"entrée invalide ou dupliquée : {relative}")
            continue
        declared.add(relative)
        path = package / relative
        if not path.is_file():
            errors.append(f"fichier déclaré absent : {relative}")
            continue
        if path.stat().st_size != entry.get("bytes"):
            errors.append(f"taille inattendue : {relative}")
            continue
        if sha256(path) != entry.get("sha256"):
            errors.append(f"empreinte inattendue : {relative}")

    for relative in sorted(set(present) - declared - {INVENTORY}):
        errors.append(f"fichier non inventorié : {relative}")
    for relative in REQUIRED:
        if not (package / relative).is_file():
            errors.append(f"fichier obligatoire absent : {relative}")

    for licence in ("node/LICENSE", "node_modules/playwright-core/LICENSE", "node_modules/playwright-core/NOTICE"):
        if (package / licence).is_file() and not (package / licence).stat().st_size:
            errors.append(f"licence vide : {licence}")

    package_json = inventory.get("playwright_core") or {}
    installed = package / "node_modules/playwright-core/package.json"
    if installed.is_file():
        metadata = json.loads(installed.read_text(encoding="utf-8"))
        if metadata.get("version") != package_json.get("version"):
            errors.append("version playwright-core incohérente avec l'inventaire")
        if metadata.get("license") != "Apache-2.0" or package_json.get("license") != "Apache-2.0":
            errors.append("licence playwright-core inattendue")

    chromium = inventory.get("chromium") or {}
    browsers = package / "node_modules/playwright-core/browsers.json"
    if browsers.is_file() and chromium.get("version"):
        entry = next(
            (item for item in json.loads(browsers.read_text(encoding="utf-8"))["browsers"] if item.get("name") == "chromium"),
            None,
        )
        if not entry:
            errors.append("entrée chromium absente de browsers.json")
        elif entry.get("revision") != chromium.get("revision") or entry.get("browserVersion") != chromium.get("version"):
            errors.append("version Chromium incohérente avec browsers.json")
        if (package / "chromium" / f"{chromium['version']}.manifest").is_file() is False:
            errors.append("manifeste de version Chromium absent")
    if chromium.get("license_sha256"):
        if not (package / "chromium-LICENSE.txt").is_file():
            errors.append("licence Chromium déclarée mais absente")

    script = inventory.get("browser_script") or {}
    if script.get("name") != "kiara_browser.cjs" or script.get("sha256") != sha256(package / "kiara_browser.cjs"):
        errors.append("kiara_browser.cjs incohérent avec l'inventaire")

    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--package", required=True, type=Path)
    arguments = parser.parse_args(argv)
    package = arguments.package.resolve()
    if not package.is_dir():
        print(f"Paquet navigateur introuvable : {package}")
        return 2
    try:
        errors = verify(package)
    except (OSError, ValueError, KeyError) as error:
        print(f"Paquet navigateur illisible : {error}")
        return 2
    for error in errors:
        print(error)
    if errors:
        return 1
    print(f"Paquet navigateur conforme : {package}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
