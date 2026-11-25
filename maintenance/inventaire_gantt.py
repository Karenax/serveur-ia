"""Inventory GanttProject `.gan` copies without modifying them (GAN-I04, I05).

Read-only: the tool opens each file with the production reader, prints one JSON line
per file and a summary, and never writes beside the source. Use `--json` to keep a
report next to the evidence collected for a pilot.

    python maintenance/inventaire_gantt.py "D:/copies/*.gan"
    python maintenance/inventaire_gantt.py --json toolchain/inventaire.json <chemins...>
"""
import argparse
import glob
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'agent'))

from backend.app.services.gantt.gan import import_service  # noqa: E402


def releve(chemin):
    """Ligne d'inventaire pour un fichier, sans rien écrire."""
    chemin = Path(chemin)
    contenu = chemin.read_bytes()
    document = import_service.lire_document_importe(chemin)
    graves = [constat for constat in document.constats
              if constat.severite != 'information']
    return {
        'chemin': str(chemin),
        'octets': len(contenu),
        'sha256': hashlib.sha256(contenu).hexdigest(),
        'famille': document.profil.famille,
        'profil': document.version_profil or document.profil.nom or '',
        'identifiant': document.empreinte,
        'cardinalites': dict(document.cardinalites),
        'constats': len(document.constats),
        'constats_a_traiter': [
            {'regle': constat.regle, 'emplacement': constat.emplacement,
             'message': constat.message} for constat in graves],
    }


def resume(releves):
    """Totaux et avertissements d'un inventaire."""
    total = {}
    for ligne in releves:
        for nom, valeur in ligne['cardinalites'].items():
            total[nom] = total.get(nom, 0) + int(valeur)
    profils = sorted({ligne['profil'] for ligne in releves})
    return {
        'fichiers': len(releves),
        'octets': sum(ligne['octets'] for ligne in releves),
        'profils': profils,
        'totaux': dict(sorted(total.items())),
        'fichiers_avec_constat_a_traiter': sum(
            1 for ligne in releves if ligne['constats_a_traiter']),
    }


def chemin_ou_motif(valeur):
    """Accepter un fichier, un motif `*.gan` ou un motif récursif `**/*.gan`."""
    chemin = Path(valeur)
    if chemin.is_file():
        return [chemin]
    return sorted(Path(chemin) for chemin in glob.glob(valeur, recursive=True)
                  if Path(chemin).is_file())


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('chemins', nargs='+', help='fichiers .gan ou motifs')
    parser.add_argument('--json', type=Path, help='écrit le rapport à cet emplacement')
    args = parser.parse_args(argv)

    fichiers = [fichier for valeur in args.chemins for fichier in chemin_ou_motif(valeur)]
    if not fichiers:
        print('Aucun fichier .gan trouvé pour les chemins indiqués.', file=sys.stderr)
        return 2
    releves = []
    for fichier in fichiers:
        try:
            ligne = releve(fichier)
        except (OSError, ValueError) as erreur:
            print(json.dumps({'chemin': str(fichier), 'refus': str(erreur)},
                             ensure_ascii=False))
            continue
        releves.append(ligne)
        print(json.dumps({'chemin': ligne['chemin'], 'octets': ligne['octets'],
                          'profil': ligne['profil'],
                          'taches': ligne['cardinalites'].get('taches', 0),
                          'constats_a_traiter': len(ligne['constats_a_traiter'])},
                         ensure_ascii=False))
    rapport = {'format': 1, 'resume': resume(releves), 'fichiers': releves}
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(rapport, ensure_ascii=False, indent=2) + '\n',
                             encoding='utf-8')
        print('Rapport :', args.json)
    print(json.dumps(rapport['resume'], ensure_ascii=False))
    return 0 if releves else 1


if __name__ == '__main__':
    raise SystemExit(main())
