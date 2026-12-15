"""Vérifie les liens Markdown locaux du dépôt sans produire de rapport sur disque."""

import posixpath
import re
import subprocess
from functools import lru_cache
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[1]


@lru_cache(None)
def lines(name):
    return (ROOT / name).read_text(encoding="utf-8-sig").splitlines()


@lru_cache(None)
def anchors(name):
    result = set()
    for line in lines(name):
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


def valid(name, link, paths):
    path, _, fragment = unquote(link).partition("#")
    target = posixpath.normpath(posixpath.join(posixpath.dirname(name), path)) if path else name
    if target not in paths or not (ROOT / target).exists():
        return False
    if not fragment:
        return True
    span = re.fullmatch(r"L(\d+)(?:-L?(\d+))?", fragment)
    if span:
        start, end = span.groups()
        return 1 <= int(start) <= int(end or start) <= len(lines(target))
    return not target.endswith(".md") or fragment in anchors(target)


def main():
    raw = subprocess.check_output(["git", "ls-files", "-z"], cwd=ROOT)
    files = set(raw.decode().rstrip("\0").split("\0"))
    paths = files | {p.as_posix() for f in files for p in Path(f).parents}
    docs = sorted(f for f in files if f.endswith(".md"))
    errors = checked = 0
    for name in docs:
        for number, line in enumerate(lines(name), 1):
            for link in re.findall(r"\]\(([^)]+)\)", line):
                if link.startswith("/") or re.match(r"^[\w+.-]+:", link):
                    continue
                checked += 1
                if valid(name, link, paths):
                    continue
                errors += 1
                print(f"{name}:{number} -> {link}")
    print(f"{len(docs)} documents, {checked} liens locaux, {errors} erreurs.")
    return int(bool(errors))


if __name__ == "__main__":
    raise SystemExit(main())
