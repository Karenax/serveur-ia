"""A profile-owned plain-text document. No model-controlled paths or commands."""
import hashlib
import os
from pathlib import Path
import stat

from kiara_shared.history_store import atomic


class SharedNote:
    def __init__(self, path, lock):
        self.path = Path(path)
        self.lock = lock

    def _read(self):
        try:
            info = self.path.lstat()
        except FileNotFoundError:
            return ""
        if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
                or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
            raise ValueError("Le fichier de notes a été déplacé ou remplacé.")
        with self.path.open("rb") as stream:
            if not os.path.samestat(info, os.fstat(stream.fileno())):
                raise ValueError("Le fichier de notes a changé. Relisez-le.")
            raw = stream.read(1024 * 1024 + 1)
        if len(raw) > 1024 * 1024:
            raise ValueError("Le fichier de notes dépasse 1 Mo.")
        return raw.decode("utf-8")

    def read(self):
        with self.lock:
            text = self._read()
            return {"texte": text, "revision": self.revision(text)}

    @staticmethod
    def revision(text):
        return hashlib.sha256(text.encode("utf-8")).hexdigest()

    def replace(self, expected, text):
        with self.lock:
            if self.revision(self._read()) != expected:
                raise ValueError("La note a changé depuis sa lecture. Relisez-la avant de proposer une modification.")
            atomic(self.path, text.encode("utf-8"))
            return {"enregistre": True, "revision": self.revision(text)}
