"""Vérifie les liens Markdown locaux du dépôt sans produire de rapport sur disque."""

import posixpath
import re
import subprocess
from functools import lru_cache
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[1]
STATION = re.compile(r"^(?:/?[A-Za-z]:[\\/]|\\\\[^\\/])")


@lru_cache(None)
def lines(name, root=ROOT):
    return (root / name).read_text(encoding="utf-8-sig").splitlines()


@lru_cache(None)
def anchors(name, root=ROOT):
    result = set()
    for line in lines(name, root):
        if not re.match(r"^#{1,6} ", line):
            continue
        title = line.strip("# ").lower()
        base = re.sub(r"[^\w -]", "", title).replace(" ", "-")
        key = base
        index = 0
        while key in result:
            index += 1
            key = f"{base}-{index}"
        result.add(key)
    return result


def classify(link):
    """Classe une cible Markdown : lien interne, URL externe ou chemin de poste."""
    angled = link.startswith("<") and link.endswith(">")
    target = link[1:-1] if angled else link
    if angled and STATION.match(target):
        return "poste", target
    if target.startswith("/") or re.match(r"^[\w+.-]+:", target):
        return "externe", target
    return "interne", target


def valid(name, link, paths, root=ROOT):
    path, _, fragment = unquote(link).partition("#")
    target = posixpath.normpath(posixpath.join(posixpath.dirname(name), path)) if path else name
    if target not in paths or not (root / target).exists():
        return False
    if not fragment:
        return True
    span = re.fullmatch(r"L(\d+)(?:-L?(\d+))?", fragment)
    if span:
        start, end = span.groups()
        return 1 <= int(start) <= int(end or start) <= len(lines(target, root))
    return not target.endswith(".md") or fragment in anchors(target, root)


def main(root=ROOT):
    raw = subprocess.check_output(["git", "ls-files", "-z"], cwd=root)
    files = set(raw.decode().rstrip("\0").split("\0"))
    paths = files | {p.as_posix() for f in files for p in Path(f).parents}
    docs = sorted(f for f in files if f.endswith(".md"))
    errors = checked = poste = 0
    for name in docs:
        for number, line in enumerate(lines(name, root), 1):
            for link in re.findall(r"\]\(([^)]+)\)", line):
                kind, target = classify(link)
                if kind == "externe":
                    continue
                if kind == "poste":
                    poste += 1
                    continue
                checked += 1
                if valid(name, target, paths, root):
                    continue
                errors += 1
                print(f"{name}:{number} -> {target}")
    print(
        f"{len(docs)} documents, {checked} liens internes inspectés, {errors} erreurs, "
        f"{poste} chemins de poste entre chevrons non vérifiés."
    )
    return int(bool(errors))


if __name__ == "__main__":
    raise SystemExit(main())
