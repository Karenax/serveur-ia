"""Export one exact draft from an explicitly named Windows profile and data root."""
import argparse
import os
from pathlib import Path
import sys
import tempfile

from kiara_shared.windows_dpapi import protect, read_profile
from windows_meeting_text import MeetingTextDrafts


def write_exclusive(path, raw):
    if path.suffix.casefold() != '.json':
        raise ValueError('Un fichier JSON est requis.')
    if path.exists():
        raise FileExistsError('La destination existe déjà.')
    descriptor, temporary = tempfile.mkstemp(prefix='.kiara-meeting-', suffix='.pending', dir=path.parent)
    try:
        with os.fdopen(descriptor, 'wb') as stream:
            if stream.write(raw) != len(raw):
                raise OSError('Export incomplet.')
            stream.flush()
            os.fsync(stream.fileno())
        # Windows rename refuses an existing target, including a concurrent writer.
        os.rename(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description='Récupérer hors réseau un brouillon Réunions de ce compte Windows.')
    parser.add_argument('--profil', type=Path, required=True, help='Fichier de profil DPAPI exact.')
    parser.add_argument('--donnees', type=Path, required=True, help='Dossier exact des données du relais de ce profil.')
    parser.add_argument('--operateur', required=True, help='Identifiant attendu de l’opérateur Kiara.')
    parser.add_argument('--seance', required=True, help='UUID de la séance.')
    parser.add_argument('--type', choices=('note', 'markdown'), required=True, help='Type unique de brouillon à extraire.')
    parser.add_argument('--destination', type=Path, required=True, help='Chemin d’un nouveau fichier JSON.')
    args = parser.parse_args(argv)
    if sys.platform != 'win32':
        parser.error('La récupération DPAPI est disponible sous Windows.')
    if not all(path.is_absolute() for path in (args.profil, args.donnees, args.destination)):
        parser.error('Indiquez les trois chemins absolus.')
    try:
        if not args.profil.is_file() or not args.donnees.is_dir() or not args.destination.parent.is_dir():
            raise ValueError('Vérifiez les emplacements choisis.')
        store = MeetingTextDrafts(args.donnees, read_profile(args.profil), protect)
        record = store.read_for_recovery(args.operateur, args.seance, 'meeting-' + args.type)
        if record is None:
            parser.error('Aucun brouillon de ce type dans la séance et le profil indiqués.')
        write_exclusive(args.destination, record[1])
    except FileExistsError:
        parser.error('Choisissez un nouveau fichier de destination. Le fichier existant est conservé.')
    except (OSError, ValueError, TypeError, KeyError, RecursionError):
        parser.error('La récupération a échoué. Vérifiez le profil, l’opérateur et la séance. Les sources sont conservées.')
    print('Brouillon exporté.')
