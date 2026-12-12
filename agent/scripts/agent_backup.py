"""Back up Agent offline, or restore into a new directory without overwriting."""
import argparse
import json
import os
import socket
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def managed_root(option, erp_home):
    configured = json.loads(os.environ.get('AGENT_DOCUMENT_PROJECT_ROOT', '""')) if option is None else str(option)
    if not isinstance(configured, str) or (configured and not Path(configured).is_absolute()):
        raise ValueError('La racine des dossiers clients doit être un chemin absolu.')
    root = Path(configured) if configured else None
    with closing(sqlite3.connect((erp_home / 'minipilot.db').resolve().as_uri() + '?mode=ro', uri=True)) as db:
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='network_links'").fetchone():
            for project, value in db.execute("SELECT project_id,chemin FROM network_links WHERE code='dossier_client_kiara'"):
                folder = Path(value or '')
                if (not folder.is_absolute() or folder.name != project or not folder.is_dir()
                        or root is not None and root != folder.parent):
                    raise ValueError('Un dossier client référencé est inaccessible ou incohérent avec la racine.')
                root = folder.parent
    return root


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=["backup", "restore", "verify"])
    parser.add_argument("--output", type=Path)
    parser.add_argument("--source", type=Path)
    parser.add_argument("--client-root", type=Path, help="Racine absolue des dossiers clients pour la sauvegarde")
    args = parser.parse_args()
    if args.mode != 'verify' and args.output is None:
        parser.error('--output requis pour créer une sauvegarde ou une restauration')
    if args.mode == "backup":
        with socket.socket() as probe:
            if probe.connect_ex(("127.0.0.1", 8001)) == 0:
                parser.error("Arrêter Agent sur 8001 avant la sauvegarde coordonnée")
        from app.config import settings, STORAGE_DIR
        from sqlalchemy.engine import make_url
        from app.services.backup import create_backup
        home = Path(os.environ.get("MINIPILOT_HOME", str(Path.home() / ".minipilot")))
        result = create_backup(args.output, Path(make_url(settings.database_url).database), home, STORAGE_DIR,
                               client_root=managed_root(args.client_root, home))
    elif args.mode == 'restore':
        if args.source is None:
            parser.error("--source requis pour restaurer")
        from app.services.backup import restore_backup
        result = restore_backup(args.source, args.output)
    else:
        if args.source is None:
            parser.error('--source requis pour vérifier une sauvegarde')
        from app.services.backup import verify_backup
        result = verify_backup(args.source)
    print(result)


if __name__ == "__main__":
    main()
