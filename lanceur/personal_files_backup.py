"""Bridge between the encrypted server backup and Kiara personal files.

Lot 1 (``personal_files.py`` / ``personal_file_http.py``) owns the on-disk
layout, the quarantine and the trash/versions rules. This module never rebuilds
that layout: it only transports a snapshot and delegates every mutation to the
service that owns it.

Integration contract expected from the service
----------------------------------------------

The service is discovered as ``controller.personal_files`` (falling back to
``controller.remote.personal_files``). It must expose the following methods.
All content is exchanged as plain JSON-compatible dictionaries so the existing
portable archive can encrypt, hash and restore it.

``backup_snapshot(owner_ids)``
    Capture, under the service's own lock, the authentic state of every owner
    in ``owner_ids`` (access identities, archived ones included) and return the
    envelope described below. The lock must be a leaf: it must not acquire the
    controller, WireGuard, remote, accounts or Workspace locks. An owner with no
    file still appears with zero counts. The snapshot must never contain an
    upload still in the temporary area, a blocked/quarantined file, or a
    symbolic link/junction/reparse point. Ignored items are reported in the
    top-level ``excluded`` counters.

``restore_validate(envelope, owner_ids)``
    Read-only check of the envelope against the restored access registry. Raise
    ``ValueError`` when an owner is unknown or the bundle is unusable. Never
    mutate storage.

``restore_prepare(envelope, owner_ids)``
    Called while the server is in maintenance. Verify the same checks, stage
    every byte of the bundle outside the live tree and return an opaque,
    JSON-compatible plan. The service keeps a durable journal and the prior
    state needed to cancel the operation, because a process crash may happen
    between prepare, apply and cancel.

``restore_apply(plan)``
    Publish the prepared content atomically for each owner. Existing rights and
    revocations are untouched: only content and its versions/trash are restored.
    A partial failure must leave the durable journal behind.

``restore_cancel(plan)``
    Discard a prepared plan, or restore the prior state if apply started and
    failed. It is called after any later failure of the global restoration, so
    personal files follow the same return point as the rest of the data.

``restore_commit(plan)``
    Finalize a successful global restoration. Called only after the global
    journal records ``completed``; if it is interrupted, ``restore_recover``
    finishes it at the next start.

``restore_recover()``
    Replay or cancel an interrupted personal-files restoration at startup. This
    module calls it from the backup manager initialisation, after the global
    recovery, once the service exists.

Lot 1 provides these methods in ``personal_files_store_backup.StoreBackup``.
When the discovered service is a plain ``PersonalFiles`` instance, this module
adapts it with ``StoreBackup``. No on-disk layout is guessed here.

Branch to verify with lot 1: ``PersonalFiles.default_acl`` is called on a
staged directory that already contains files. ``icacls /inheritance:r /T`` then
leaves those files with an empty DACL. The adapter passes a no-op ACL in that
case because every staged file already inherits the private ACL applied to the
staging root before it was written. Remove this adapter once lot 1 applies the
ACL before writing the staged files.

Envelope format (``FORMAT = 1``)
-------------------------------

``{"format": 1,
   "owners": {"<access id>": {"identity": "<access id>",
                              "fingerprint": "<sha256 of the owner state>",
                              "revision": <int>,
                              "bytes": <int>,
                              "counts": {"active": n, "versions": n, "trash": n}}},
   "bundle": <service-owned JSON object>,
   "excluded": {"temporary": n, "blocked": n, "links": n}}``

The global archive manifest already hashes this whole document, and the Fernet
layer authenticates it. ``MAX_PERSONAL_BYTES`` bounds the declared personal
content so its base64 representation cannot break the existing global archive
limit. Returns after a partial global restore are handled by ``restore_cancel``
and, on a hard crash, by the service journal.

"""
from __future__ import annotations

import json
import re

FORMAT = 1
MAX_OWNERS = 10000
# Base64 grows content by one third; keeping personal data below this bound
# leaves room for the rest of the document inside backups.MAX_ARCHIVE.
MAX_PERSONAL_BYTES = 256 * 1024 * 1024
IDENTITY = re.compile(r'^[0-9a-f]{16}$')
HEX64 = re.compile(r'^[0-9a-f]{64}$')
REQUIRED_METHODS = ('backup_snapshot', 'restore_validate', 'restore_prepare',
                    'restore_apply', 'restore_cancel', 'restore_commit')


def _integer(value, name, *, maximum=None):
    if type(value) is not int or value < 0 or (maximum is not None and value > maximum):
        raise ValueError('Instantané des fichiers personnels invalide (' + name + ').')
    return value


def validate_snapshot(payload, owners=None):
    """Validate the envelope without touching storage or the service.

    ``owners`` is the set of identities present in the access registry that
    will own the restored data. When supplied, personal content for any other
    identity is refused instead of being silently reattached or dropped.
    """
    if not isinstance(payload, dict) or set(payload) != {'format', 'owners', 'bundle', 'excluded'}:
        raise ValueError('Instantané des fichiers personnels invalide.')
    if type(payload['format']) is not int or payload['format'] != FORMAT:
        raise ValueError('Version des fichiers personnels non prise en charge.')
    table = payload['owners']
    if not isinstance(table, dict) or len(table) > MAX_OWNERS:
        raise ValueError('Instantané des fichiers personnels invalide (propriétaires).')
    total = 0
    for identity, metadata in table.items():
        if not isinstance(identity, str) or not IDENTITY.fullmatch(identity):
            raise ValueError('Identifiant de dossier personnel invalide.')
        if not isinstance(metadata, dict) or set(metadata) != {'identity', 'fingerprint', 'revision', 'bytes', 'counts'}:
            raise ValueError('Instantané des fichiers personnels invalide (métadonnées).')
        if metadata['identity'] != identity:
            raise ValueError('Rattachement des fichiers personnels incohérent.')
        fingerprint = metadata['fingerprint']
        if not isinstance(fingerprint, str) or not HEX64.fullmatch(fingerprint):
            raise ValueError('Empreinte des fichiers personnels invalide.')
        _integer(metadata['revision'], 'révision')
        total += _integer(metadata['bytes'], 'taille')
        counts = metadata['counts']
        if not isinstance(counts, dict) or set(counts) != {'active', 'versions', 'trash'}:
            raise ValueError('Décompte des fichiers personnels invalide.')
        for name in counts:
            _integer(counts[name], 'décompte ' + name)
    if total > MAX_PERSONAL_BYTES:
        raise ValueError('Fichiers personnels trop volumineux pour la sauvegarde.')
    if not isinstance(payload['bundle'], dict):
        raise ValueError('Contenu des fichiers personnels invalide.')
    excluded = payload['excluded']
    if not isinstance(excluded, dict) or set(excluded) != {'temporary', 'blocked', 'links'}:
        raise ValueError('Exclusions des fichiers personnels invalides.')
    for name in excluded:
        _integer(excluded[name], 'exclusion ' + name)
    try:
        json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)
    except (TypeError, ValueError):
        raise ValueError('Contenu des fichiers personnels non sérialisable.') from None
    if owners is not None:
        known = set(owners)
        if not set(table) <= known:
            raise ValueError('Fichiers personnels rattachés à un accès absent de la sauvegarde.')
    return payload


def snapshot_counts(payload):
    """Public, path-free counters used by the backup summary."""
    owners = payload['owners']
    return {'personal_owners': len(owners),
            'personal_files': sum(meta['counts']['active'] for meta in owners.values()),
            'personal_versions': sum(meta['counts']['versions'] for meta in owners.values()),
            'personal_trash': sum(meta['counts']['trash'] for meta in owners.values()),
            'personal_bytes': sum(meta['bytes'] for meta in owners.values())}


class _StoreService:
    """Expose only what ``StoreBackup`` consumes, with a safe ACL callback.

    ``PersonalFiles`` applies its default ACL to a directory that already holds
    files during restoration; the current ``icacls /T`` invocation leaves those
    files with an empty DACL. Staged files inherit the private ACL of the
    staging root, which is created before any file is written, so skipping the
    second application keeps them private and readable.
    """

    def __init__(self, base):
        self._base = base
        self.home = base.home
        self.lock = base.lock
        acl = getattr(base, 'acl', None)
        self.acl = acl if callable(acl) else (lambda path: None)

    def __getattr__(self, name):
        return getattr(self._base, name)


class PersonalFilesBackup:
    """Thin adapter over the lot 1 service; never manipulates its layout."""

    def __init__(self, controller):
        self.controller = controller
        self._base = None
        self._wrapper = None

    def service(self):
        """Return the contract owner, adapting a plain ``PersonalFiles`` once."""
        remote = getattr(self.controller, 'remote', None)
        holders = (self.controller, remote)
        candidate = next((getattr(holder, 'personal_files_backup', None)
                          for holder in holders
                          if getattr(holder, 'personal_files_backup', None) is not None), None)
        if candidate is None:
            candidate = next((getattr(holder, 'personal_files', None)
                              for holder in holders
                              if getattr(holder, 'personal_files', None) is not None), None)
        if candidate is None:
            self._base = self._wrapper = None
            return None
        try:
            from personal_files import PersonalFiles
        except ImportError:
            PersonalFiles = ()
        # PersonalFiles delegates to StoreBackup but applies its buggy default
        # ACL after writing the staged files; route it through the safe proxy.
        if not isinstance(candidate, PersonalFiles) and all(
                callable(getattr(candidate, name, None)) for name in REQUIRED_METHODS):
            self._base = candidate
            self._wrapper = None
            return candidate
        if not (hasattr(candidate, 'home') and hasattr(candidate, 'lock')):
            return candidate
        if self._wrapper is not None and self._base is candidate:
            return self._wrapper
        try:
            from personal_files_store_backup import StoreBackup
        except ImportError:
            return candidate
        self._base = candidate
        self._wrapper = StoreBackup(_StoreService(candidate))
        return self._wrapper

    def contract(self):
        """Report the branch that lot 1 must provide, without guessing it."""
        service = self.service()
        if service is None:
            return None, 'not_installed', tuple(REQUIRED_METHODS)
        missing = tuple(name for name in REQUIRED_METHODS
                        if not callable(getattr(service, name, None)))
        return service, 'linked' if not missing else 'interface_incomplete', missing

    def diagnostics(self):
        """Public, path-free state for the administrative backup status."""
        _, state, missing = self.contract()
        return {'state': state, 'required_methods': list(REQUIRED_METHODS),
                'missing_methods': list(missing),
                'branch': 'controller.personal_files, sinon controller.remote.personal_files'}

    def _require(self):
        service, state, missing = self.contract()
        if state == 'not_installed':
            raise ValueError('Service des fichiers personnels indisponible : brancher '
                             'controller.personal_files avec les méthodes : '
                             + ', '.join(REQUIRED_METHODS) + '.')
        if state != 'linked':
            raise ValueError('Service des fichiers personnels incomplet : '
                             + ', '.join(missing) + '.')
        return service

    def capture(self, owners):
        """Return a validated snapshot, or ``None`` when the contract is absent.

        The backup status exposes the reason, so a missing lot 1 integration is
        visible instead of silently pretending the files were archived.
        """
        service, state, _ = self.contract()
        if state != 'linked':
            return None
        service = self._require()
        requested = sorted(set(owners))
        payload = service.backup_snapshot(list(requested))
        result = validate_snapshot(payload, requested)
        if set(result['owners']) != set(requested):
            raise ValueError('Instantané des fichiers personnels incomplet pour un propriétaire.')
        return result

    def validate(self, payload, owners):
        return validate_snapshot(payload, owners)

    def prepare(self, payload, owners):
        service = self._require()
        owners = sorted(set(owners))
        validate_snapshot(payload, owners)
        service.restore_validate(payload, owners)
        plan = service.restore_prepare(payload, owners)
        if plan is None:
            raise ValueError('Préparation des fichiers personnels impossible.')
        return plan

    def apply(self, plan):
        if plan is None:
            return None
        return self._require().restore_apply(plan)

    def cancel(self, plan):
        if plan is None:
            return None
        return self._require().restore_cancel(plan)

    def commit(self, plan):
        if plan is None:
            return None
        return self._require().restore_commit(plan)

    def recover_pending(self):
        """Optional hook for callers that can run it once the service exists."""
        service = self.service()
        callback = getattr(service, 'restore_recover', None) if service is not None else None
        if not callable(callback):
            return False
        callback()
        return True
