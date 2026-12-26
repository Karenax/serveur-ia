"""Recompress a Tauri NSIS installer without rebuilding or changing its inputs."""
import argparse
from pathlib import Path
import subprocess
import tempfile


def compact(template, compiler, installer):
    source = template.read_text("utf-8-sig")
    compressor = 'SetCompressor /SOLID "lzma"'
    output = '!define OUTFILE "nsis-output.exe"'
    if source.count(compressor) != 1 or source.count(output) != 1:
        raise ValueError("Le modèle NSIS embarqué a changé.")
    # Directive placement matters: NSIS ignores a dictionary change after its first plugin.
    source = source.replace(compressor, compressor + "\n  SetCompressorDictSize 128")
    with tempfile.TemporaryDirectory(prefix="kiara-compact-", dir=installer.parent) as folder:
        result = Path(folder) / installer.name
        quoted = str(result).replace("$", "$$")
        source = source.replace(output, f'!define OUTFILE "{quoted}"')
        # Relative NSIS includes resolve against the script's own directory.
        with tempfile.NamedTemporaryFile(prefix="kiara-compact-", suffix=".nsi", dir=template.parent,
                                         delete=False, mode="w", encoding="utf-8-sig") as file:
            file.write(source)
            script = Path(file.name)
        try:
            subprocess.run([str(compiler), "/V2", "/INPUTCHARSET", "UTF8", script.name], cwd=template.parent, check=True)
        finally:
            script.unlink(missing_ok=True)
        if result.stat().st_size > 256 * 1024**2:
            raise ValueError("Le programme d’installation dépasse le plafond du canal Windows.")
        result.replace(installer)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for argument in ("template", "compiler", "installer"):
        parser.add_argument(argument, type=Path)
    args = parser.parse_args()
    compact(*(path.resolve(strict=True) for path in (args.template, args.compiler, args.installer)))
