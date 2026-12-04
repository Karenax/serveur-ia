"""Install public local models; no meeting audio is sent to a remote service."""
import argparse
import hashlib
import json
import shutil
import urllib.request
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
LOCK = Path(__file__).with_name("meeting-audio-models.json")


def verify_file(path, expected):
    if not path.is_file() or path.stat().st_size != expected["bytes"]:
        raise ValueError(f"Taille du fichier différente du verrou audio : {path}")
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != expected["sha256"]:
            raise ValueError(f"Empreinte différente du verrou audio : {path}")


def install_models(root, model, lock):
    whisper = lock["whisper"][model]
    directory = f"whisper-{model}"
    base_url = f"https://huggingface.co/{whisper['repo']}/resolve/{whisper['revision']}/"
    files = {f"{directory}/{name}": {**expected, "url": base_url + name}
             for name, expected in whisper["files"].items()}
    files.update(lock["diarization"])

    missing = {}
    for name, expected in files.items():
        target = root / name
        if target.exists():
            verify_file(target, expected)
        else:
            missing[name] = expected

    root.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".meeting-audio-", dir=root) as temporary:
        staging = Path(temporary)
        for name, expected in missing.items():
            path = staging / name
            path.parent.mkdir(parents=True, exist_ok=True)
            with urllib.request.urlopen(expected["url"], timeout=60) as source, path.open("xb") as output:
                shutil.copyfileobj(source, output, length=1024 * 1024)
            verify_file(path, expected)

        for name, expected in missing.items():
            target = root / name
            if target.exists():
                verify_file(target, expected)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                (staging / name).replace(target)

        config = {"whisper": str(root / directory), "segmentation": str(root / "segmentation.onnx"),
                  "embedding": str(root / "speaker-embedding.onnx"), "model": model,
                  "sha256": {name: expected["sha256"] for name, expected in lock["diarization"].items()}}
        prepared = staging / "models.json"
        prepared.write_text(json.dumps(config, indent=2), encoding="utf-8")
        prepared.replace(root / "models.json")


def main():
    lock = json.loads(LOCK.read_text(encoding="utf-8"))
    parser = argparse.ArgumentParser()
    parser.add_argument("--directory", type=Path, default=ROOT / ".models" / "audio")
    parser.add_argument("--model", choices=lock["whisper"], default="small")
    args = parser.parse_args()
    root = args.directory.resolve()
    install_models(root, args.model, lock)
    print("Modèles audio prêts : " + str(root), flush=True)


if __name__ == "__main__":
    main()
