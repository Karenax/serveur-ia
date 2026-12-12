"""Resume project analyses from folders chosen in this Windows session."""
from __future__ import annotations

import ctypes
import hashlib
import json
import logging
import os
from pathlib import Path, PureWindowsPath
import re
import stat
import subprocess
import threading
from urllib.error import HTTPError, URLError
from uuid import UUID, uuid4

from kiara_shared.history_store import atomic

logger = logging.getLogger(__name__)
SUPPORTED = {'.pdf', '.docx', '.xlsx', '.xlsm', '.csv', '.txt', '.md'}
MAX_FILES = 500
MAX_ENTRIES = 5000
MAX_FILE_BYTES = 20 * 1024 * 1024
EXCEL = {'.xls', '.xlsx', '.xlsm'}
NEW_PROJECT = 'nouveau-projet'


def project_id(value):
    if not isinstance(value, str) or str(UUID(value)) != value:
        raise ValueError('Projet invalide.')
    return value


def _folder_reference(value):
    if not isinstance(value, str) or not value.strip() or len(value) > 1024:
        raise ValueError('Choisissez le dossier réseau du projet.')
    reference = PureWindowsPath(value.strip())
    if (str(reference).startswith(('\\\\?\\', '\\\\.\\')) or not reference.is_absolute()
            or not reference.name or '..' in reference.parts):
        raise ValueError('Choisissez un dossier à l’intérieur du lecteur ou du partage.')
    return reference


def new_project_folder(value):
    reference = _folder_reference(value)
    root = Path(reference).resolve(strict=True)
    with os.scandir(root):
        pass
    return str(reference), root


def project_workbooks(root):
    """Choose one file per business link, preferring the closest and newest file."""
    matches = {}

    def denied(error):
        if error.filename and Path(error.filename) == root:
            raise error

    examined = 0
    for directory, folders, names in os.walk(root, followlinks=False, onerror=denied):
        current = Path(directory)
        depth = len(current.relative_to(root).parts)
        folders[:] = sorted(name for name in folders if depth < 3 and not name.startswith(('.', '~'))
                            and not (current / name).is_junction())
        examined += len(names) + len(folders)
        if examined > MAX_ENTRIES:
            break
        for name in names:
            file = current / name
            if name.startswith(('.', '~')):
                continue
            suffix, stem = file.suffix.lower(), file.stem.lower()
            kind = next((value for value in ('tdao', 'tdsp') if suffix in EXCEL and value in stem), None)
            if kind is None and suffix in EXCEL | {'.pdf', '.docx'} and re.search(r'\b(?:offre|devis)\b', stem.replace('_', ' ')):
                kind = 'offer'
            try:
                if kind is None or file.resolve(strict=True) != file or not file.is_file():
                    continue
                relative = file.relative_to(root).as_posix()
                rank = (depth, -file.stat().st_mtime_ns, relative.casefold(), relative)
            except OSError:
                continue
            if kind not in matches or rank < matches[kind][0]:
                matches[kind] = (rank, file)
    return {kind: file for kind, (_, file) in matches.items()}


def _chunks(path, root):
    import msvcrt
    with path.open('rb') as stream:
        before = os.fstat(stream.fileno())
        if not stat.S_ISREG(before.st_mode) or not 0 < before.st_size <= MAX_FILE_BYTES:
            raise OSError('Fichier hors limites.')
        get_path = ctypes.WinDLL('kernel32', use_last_error=True).GetFinalPathNameByHandleW
        get_path.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_uint, ctypes.c_uint]
        get_path.restype = ctypes.c_uint
        buffer = ctypes.create_unicode_buffer(32768)
        size = get_path(msvcrt.get_osfhandle(stream.fileno()), buffer, len(buffer), 0)
        if not size or size >= len(buffer):
            raise OSError('Emplacement du fichier introuvable.')
        actual = buffer.value
        if actual.startswith('\\\\?\\UNC\\'):
            actual = '\\\\' + actual[8:]
        elif actual.startswith('\\\\?\\'):
            actual = actual[4:]
        if Path(actual) != path or not path.is_relative_to(root):
            raise OSError('Le fichier a changé d’emplacement.')
        remaining = before.st_size
        while remaining:
            chunk = stream.read(min(remaining, 1024 * 1024))
            if not chunk:
                raise OSError('Le fichier a changé pendant la lecture.')
            remaining -= len(chunk)
            yield chunk
        after = os.fstat(stream.fileno())
        if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
            raise OSError('Le fichier a changé pendant la lecture.')


def _inventory(root, fingerprints):
    if root.resolve(strict=True) != root or not root.is_dir():
        raise OSError('Le dossier sélectionné est inaccessible.')
    results = {}
    observed = {}
    examined, skipped = 0, 0

    def denied(error):
        nonlocal skipped
        if error.filename and Path(error.filename) == root:
            raise error
        skipped += 1

    for directory, folders, names in os.walk(root, followlinks=False, onerror=denied):
        current = Path(directory)
        if current.resolve(strict=True) != current:
            folders.clear()
            continue
        folders[:] = sorted(name for name in folders if not name.startswith(('.', '~'))
                            and not (current / name).is_junction())
        if len(current.relative_to(root).parts) >= 5:
            skipped += len(folders)
            folders.clear()
        examined += len(names) + len(folders)
        if examined > MAX_ENTRIES:
            skipped += 1
            break
        for name in sorted(names):
            path = current / name
            if name.startswith(('.', '~')) or path.suffix.casefold() not in SUPPORTED:
                continue
            if len(results) >= MAX_FILES:
                skipped += 1
                return results, skipped
            try:
                if path.resolve(strict=True) != path:
                    skipped += 1
                    continue
                entry = path.stat()
                signature = (entry.st_dev, entry.st_ino, entry.st_size, entry.st_mtime_ns)
                known = fingerprints.get(path)
                if known and known[0] == signature:
                    digest = known[1]
                else:
                    checksum = hashlib.sha256()
                    for chunk in _chunks(path, root):
                        checksum.update(chunk)
                    digest = checksum.hexdigest()
                observed[path] = (signature, digest)
                results.setdefault(digest, path)
            except OSError:
                skipped += 1
    fingerprints.clear()
    fingerprints.update(observed)
    return results, min(skipped, MAX_ENTRIES)


class ProjectWorkstation:
    def __init__(self, remote, settings, protect, desktop_exe=None):
        self.remote, self.settings, self.protect = remote, settings, protect
        self.desktop_exe = desktop_exe
        self.startup_error = False
        self.lock, self.stop, self.wake = threading.Lock(), threading.Event(), threading.Event()
        self.errors = {}
        self.enrolled = set()
        self.fingerprints = {}
        self.selection = None
        self.draft_folder = None
        self.import_settings = settings.with_suffix('.folder-imports.dpapi')
        self.import_results = {}
        try:
            self.folders = json.loads(protect(settings.read_bytes(), decrypt=True))
            if not isinstance(self.folders, dict):
                raise ValueError('Configuration invalide.')
        except FileNotFoundError:
            self.folders = {}
        except (ValueError, OSError):
            self.folders = {}
            logger.warning('La liste des dossiers d’analyse de ce poste doit être renseignée de nouveau.')
        try:
            self.imports = json.loads(protect(self.import_settings.read_bytes(), decrypt=True))
            if not isinstance(self.imports, dict):
                raise ValueError('Configuration invalide.')
        except (ValueError, OSError):
            self.imports = {}
        if self.folders or self.imports:
            self._startup(True)
        self.thread = threading.Thread(target=self._loop, name='kiara-project-workstation', daemon=True)
        self.thread.start()

    def status(self, project):
        with self.lock:
            folder = self.draft_folder if project == NEW_PROJECT else self.folders.get(project)
            return {'folder': folder, 'choosing': self.selection == project,
                    'error': self.errors.get(project), 'startup_error': self.startup_error}

    def _startup(self, enabled):
        if self.desktop_exe is None:
            return
        import winreg

        name = f'{self.desktop_exe.stem} - Analyse des projets'
        try:
            with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, r'Software\Microsoft\Windows\CurrentVersion\Run',
                                    0, winreg.KEY_SET_VALUE | winreg.KEY_QUERY_VALUE) as run:
                command = subprocess.list2cmdline([str(self.desktop_exe), '--hidden'])
                if enabled:
                    winreg.SetValueEx(run, name, 0, winreg.REG_SZ, command)
                else:
                    try:
                        if winreg.QueryValueEx(run, name)[0] == command:
                            winreg.DeleteValue(run, name)
                    except FileNotFoundError:
                        pass
            self.startup_error = False
        except OSError:
            self.startup_error = enabled

    def choose(self, project):
        with self.lock:
            if self.selection is not None:
                raise ValueError('Un sélecteur de dossier est déjà ouvert.')
            self.selection = project
            if project == NEW_PROJECT:
                self.draft_folder = None
            self.errors.pop(project, None)
            self.fingerprints.pop(project, None)
        threading.Thread(target=self._choose, args=(project,), daemon=True).start()

    def _choose(self, project):
        try:
            import tkinter as tk
            from tkinter import filedialog
        except ImportError:
            with self.lock:
                self.errors[project] = 'Le sélecteur Windows est indisponible. Saisissez le chemin du dossier.'
                self.selection = None
            return

        try:
            window = tk.Tk()
            try:
                window.withdraw()
                window.attributes('-topmost', True)
                picked = filedialog.askdirectory(parent=window, title='Dossier du projet à analyser depuis ce poste',
                                                 mustexist=True)
            finally:
                window.destroy()
            if picked:
                reference, folder = new_project_folder(picked)
                if project == NEW_PROJECT:
                    with self.lock:
                        self.draft_folder = reference
                else:
                    self._save(project, str(folder))
        except (OSError, ValueError, tk.TclError):
            with self.lock:
                self.errors[project] = 'Impossible d’enregistrer ce dossier. Vérifiez vos accès puis réessayez.'
        finally:
            with self.lock:
                self.selection = None

    def _save(self, project, folder):
        with self.lock:
            updated = self.folders.copy()
            if folder is None:
                updated.pop(project, None)
            else:
                updated[project] = folder
            atomic(self.settings, self.protect(json.dumps(updated, ensure_ascii=False)))
            self.folders = updated
            self.errors.pop(project, None)
            self._startup(bool(updated or self.imports))
        self.wake.set()

    def start_import(self, project, folder):
        project_id(project)
        reference = str(_folder_reference(folder))
        with self.lock:
            updated = {**self.imports, project: reference}
            self._save_imports(updated)
            self.import_results.pop(project, None)
        self.wake.set()

    def import_status(self, project):
        with self.lock:
            return self.import_results.get(project, {'status': 'pending' if project in self.imports else 'idle'})

    def _save_imports(self, updated):
        atomic(self.import_settings, self.protect(json.dumps(updated, ensure_ascii=False)))
        self.imports = updated
        self._startup(bool(self.folders or updated))

    def _import_folder(self, project, folder):
        url = f'/v1/business/api/v1/projects/{project_id(project)}/folder-analysis'
        if self._json(url)['folder'].casefold() != folder.casefold():
            return {'status': 'error', 'message': 'Le dossier du projet a changé.'}
        reference, root = new_project_folder(folder)
        boundary = uuid4().hex
        body = bytearray()

        def part(name, content, filename=None):
            disposition = f'Content-Disposition: form-data; name="{name}"'
            if filename:
                disposition += f'; filename="{filename}"\r\nContent-Type: application/octet-stream'
            body.extend(f'--{boundary}\r\n{disposition}\r\n\r\n'.encode())
            body.extend(content)
            body.extend(b'\r\n')

        part('folder_name', PureWindowsPath(reference).name.encode())
        part('folder_reference', reference.encode())
        warnings = []
        for kind, file in project_workbooks(root).items():
            filename = file.relative_to(root).as_posix()
            part(kind + '_path', filename.encode())
            if kind in ('tdao', 'tdsp') and file.suffix.lower() in {'.xlsx', '.xlsm'}:
                try:
                    part(kind, b''.join(_chunks(file, root)), filename)
                except OSError:
                    warnings.append(f'Le classeur {kind.upper()} est illisible. Son lien reste disponible.')
        body.extend(f'--{boundary}--\r\n'.encode())
        with self.remote.open(url, bytes(body), method='POST', content_length=len(body),
                              content_type=f'multipart/form-data; boundary={boundary}') as response:
            result = json.loads(response.read(65536))
        return {'status': 'done', 'links': result['links'], 'warnings': warnings + result['warnings'],
                'client_name': result.get('client_name', ''), 'offer_number': result.get('offer_number', '')}

    def _pending_import(self, project, folder):
        try:
            result = self._import_folder(project, folder)
        except HTTPError as error:
            with error:
                if error.code not in (400, 403, 404, 409, 422):
                    return
                result = {'status': 'error', 'message': 'Impossible d’enregistrer l’analyse. Vérifiez le dossier du projet.'}
        except (OSError, ValueError, TypeError, KeyError):
            with self.lock:
                self.import_results[project] = {
                    'status': 'pending', 'message': 'Dossier momentanément inaccessible. Kiara réessaiera depuis ce poste.',
                }
            return
        with self.lock:
            if self.imports.get(project) == folder:
                remaining = self.imports.copy()
                remaining.pop(project)
                self._save_imports(remaining)
                self.import_results[project] = result

    def forget(self, project):
        self._save(project, None)

    def close(self):
        self.stop.set()
        self.wake.set()

    def _json(self, url, payload=None):
        if payload is not None:
            data = json.dumps(payload).encode('utf-8')
            connection = self.remote.open(url, data, method='POST', content_length=len(data))
        else:
            connection = self.remote.open(url)
        with connection as response:
            raw = response.read(1024 * 1024 + 1)
        if len(raw) > 1024 * 1024:
            raise ValueError('Réponse trop longue.')
        result = json.loads(raw)
        if not isinstance(result, dict):
            raise ValueError('Réponse inattendue.')
        return result

    def _upload(self, url, path, root, digest):
        data = b''.join(_chunks(path, root))
        if hashlib.sha256(data).hexdigest() != digest:
            raise OSError('Le fichier a changé pendant le transfert.')
        boundary = uuid4().hex
        name = path.name
        header = (f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{name}"\r\n'
                  'Content-Type: application/octet-stream\r\n\r\n').encode()
        body = header + data + f'\r\n--{boundary}--\r\n'.encode()
        try:
            with self.remote.open(url, body, method='POST', content_type=f'multipart/form-data; boundary={boundary}',
                                  content_length=len(body)) as response:
                response.read()
        except HTTPError as error:
            # CDC retains the original when automatic text extraction fails.
            with error:
                if error.code != 400 or json.load(error).get('detail') != 'Document illisible : extraction impossible':
                    raise

    def _still_selected(self, project, folder):
        with self.lock:
            return not self.stop.is_set() and self.folders.get(project) == folder

    def _process(self, project, folder):
        project_id(project)
        url = f'/v1/business/api/v1/projects/{project}/milestones/workstation'
        if project not in self.enrolled:
            if self._json(url + '/enroll', {}).get('enrolled') is not True:
                return
            self.enrolled.add(project)
        generation = self._json(url).get('generation')
        if not generation:
            return
        if not isinstance(generation, str) or not re.fullmatch('[a-f0-9]{64}', generation):
            raise ValueError('Demande en attente invalide.')
        root = Path(folder)
        with self.lock:
            fingerprints = self.fingerprints.setdefault(project, {})
        files, skipped = _inventory(root, fingerprints)
        if not self._still_selected(project, folder):
            return
        payload = {'generation': generation, 'hashes': list(files), 'skipped': skipped}
        missing = self._json(url + '/inventory', payload)['missing']
        for digest in missing:
            if not self._still_selected(project, folder):
                return
            if digest not in files:
                raise ValueError('Inventaire de la demande invalide.')
            self._upload(url + f'/{generation}/upload', files[digest], root, digest)
        if self._still_selected(project, folder):
            self._json(url + '/complete', payload)

    def _loop(self):
        while not self.stop.is_set():
            with self.lock:
                folders = list(self.folders.items())
                imports = list(self.imports.items())
            for project, folder in imports:
                if self.stop.is_set():
                    return
                try:
                    self._pending_import(project, folder)
                except OSError:
                    logger.warning('Impossible d’enregistrer le suivi de l’analyse de création du projet.')
            for project, folder in folders:
                if self.stop.is_set():
                    return
                try:
                    self._process(project, folder)
                    with self.lock:
                        self.errors.pop(project, None)
                except HTTPError as error:
                    error.close()
                except URLError:
                    continue
                except (OSError, ValueError, TypeError, KeyError):
                    with self.lock:
                        self.errors[project] = 'Dossier momentanément inaccessible. Kiara réessaiera depuis ce poste.'
            self.wake.wait(30)
            self.wake.clear()
