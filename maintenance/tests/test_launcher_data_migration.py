from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from maintenance.production import prepare_launcher_data as migration
from maintenance.production.prepare_launcher_data import prepare
from maintenance.verify_server_runtime import ENTRYPOINTS, verify


def workspace(root):
    directory = root / 'espaces-prives'
    directory.mkdir(parents=True)
    with closing(sqlite3.connect(directory / 'espaces.sqlite3')) as db:
        db.execute('create table notes (texte text)')
        db.commit()


class ProductionPreparationTests(unittest.TestCase):
    def test_hermes_live_and_recycled_markers_are_checked_and_never_adopted(self):
        import psutil
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            old, new = root / 'source', root / 'destination'
            workspace(old)
            hermes = old / 'hermes-fred'
            profile = hermes / 'profiles/recette'
            memories = profile / 'memories'
            memories.mkdir(parents=True)
            (memories / 'processes.json').write_text('document personnel fictif')
            supervisor = hermes / 'fred-gateway.pid.json'
            process = psutil.Process()
            born = process.create_time()
            native = (int(Path(f'/proc/{process.pid}/stat').read_text().rsplit(')', 1)[1].split()[19])
                      if sys.platform.startswith('linux') else round(born * 100))
            record = {'home': str(hermes), 'processes': [{'pid': process.pid, 'created': born}]}
            supervisor.write_text(json.dumps(record))
            with patch.object(psutil.Process, 'terminate', side_effect=AssertionError('arrêt interdit')), \
                    patch.object(psutil.Process, 'kill', side_effect=AssertionError('arrêt interdit')):
                with self.assertRaisesRegex(ValueError, 'fred-gateway.pid.json'):
                    prepare(old, new)
                record['processes'][0]['created'] -= 120
                supervisor.write_text(json.dumps(record))
                (hermes / 'gateway.lock').touch()
                (hermes / 'gateway_state.json').write_text('{}')
                (hermes / '.gateway_state_abc.tmp').touch()
                (hermes / 'fred-runtime.json').write_text('{"validated":true}')
                (profile / 'gateway.pid').write_text(json.dumps({'pid': process.pid, 'start_time': native}))
                with self.assertRaisesRegex(ValueError, 'gateway.pid'):
                    prepare(old, new)
                (profile / 'gateway.pid').write_text(json.dumps({'pid': process.pid, 'start_time': native - 12000}))
                jobs = [{'pid': process.pid, 'pid_scope': 'host', 'host_start_time': native}]
                (profile / 'processes.json').write_text(json.dumps(jobs))
                with self.assertRaisesRegex(ValueError, 'processes.json'):
                    prepare(old, new)
                jobs[0]['host_start_time'] -= 12000
                (profile / 'processes.json').write_text(json.dumps(jobs))
                prepare(old, new)
            self.assertTrue(supervisor.is_file())
            copied = new / 'hermes-fred'
            self.assertEqual(list(copied.rglob('*.pid')), [])
            self.assertFalse((copied / 'fred-gateway.pid.json').exists())
            self.assertFalse((copied / 'gateway.lock').exists())
            self.assertFalse((copied / 'gateway_state.json').exists())
            self.assertFalse((copied / 'fred-runtime.json').exists())
            self.assertFalse((copied / 'profiles/recette/processes.json').exists())
            self.assertEqual((copied / 'profiles/recette/memories/processes.json').read_text(),
                             'document personnel fictif')

    def test_metadata_scan_names_entry_removed_during_traversal(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            sidecar = root / 'espaces.sqlite3-wal'
            sidecar.touch()
            resolve = Path.resolve
            def rotate(path, *args, **kwargs):
                if path == sidecar:
                    sidecar.unlink(missing_ok=True)
                return resolve(path, *args, **kwargs)
            with patch.object(Path, 'resolve', rotate):
                with self.assertRaisesRegex(ValueError, 'Chemin relatif : - espaces.sqlite3-wal'):
                    migration.inventory(root, hashes=False)

    def test_inventory_change_reports_eight_relative_paths_without_contents(self):
        before = {Path('etat.sqlite-shm'): ''}
        after = {Path(f'journaux/{n}.log'): '' for n in range(12)}
        message = migration.inventory_changes(before, after, set(), set())
        self.assertIn('12 ajouté(s), 1 retiré(s)', message)
        self.assertIn('- etat.sqlite-shm', message)
        self.assertIn('+ journaux/0.log', message)
        self.assertEqual(len(message.split('Chemins relatifs : ')[1].split(' | ')), 8)

    @unittest.skipUnless(os.name == 'nt', 'DACL Windows')
    def test_online_permissions_reject_and_identify_sidecars_that_change(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            source = root / 'source'
            workspace(source)
            (source / 'espaces-prives/espaces.sqlite3-wal').touch()
            def rotate(*args, **kwargs):
                (source / 'espaces-prives/espaces.sqlite3-wal').unlink()
                (source / 'espaces-prives/espaces.sqlite3-shm').touch()
                return {}
            with patch.object(migration, 'copy_permissions', side_effect=rotate):
                with self.assertRaises(ValueError) as failure:
                    migration.qualify_permissions(source, root / 'destination', root / 'qualification')
            self.assertIn('+ espaces-prives/espaces.sqlite3-shm', str(failure.exception))
            self.assertIn('- espaces-prives/espaces.sqlite3-wal', str(failure.exception))
            self.assertNotIn(str(source), str(failure.exception))

    @unittest.skipUnless(os.name == 'nt', 'DACL Windows')
    def test_isolated_python_cli_qualifies_permissions_from_absolute_script(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            source, destination, qualification = root / 'source', root / 'destination', root / 'qualification'
            workspace(source)
            script = Path(migration.__file__).resolve()
            result = subprocess.run([sys.executable, '-I', '-B', str(script), str(source), str(destination),
                                     '--qualifier-permissions', str(qualification)],
                                    cwd=root, capture_output=True, timeout=60)
            self.assertEqual(result.returncode, 0, result.stderr)
            receipt = json.loads(result.stdout)
            self.assertEqual(receipt['statut'], 'permissions_verifiees')
            self.assertEqual(receipt['fichiers_vides'], 1)
            self.assertEqual(receipt['proprietaires_verifies'], 3)
            self.assertEqual(receipt['dacl_verifiees'], 3)
            self.assertEqual((qualification / 'temoins/espaces-prives/espaces.sqlite3').stat().st_size, 0)
            self.assertFalse(destination.exists())

    @unittest.skipUnless(os.name == 'nt', 'DACL Windows')
    def test_online_permissions_qualify_every_placeholder_without_copying_live_bytes(self):
        import psutil
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            old, new, witness = root / 'source', root / 'destination', root / 'qualification'
            workspace(old)
            migration.private_directory(old / 'clients')
            (old / 'clients' / 'client.exe').write_bytes(b'profil fictif prive')
            (old / 'clients' / 'historique.log').write_bytes(b'journal en cours')
            process = psutil.Process()
            (old / 'interface.pid.json').write_text(json.dumps({'pid': process.pid, 'created': process.create_time()}))
            with patch.object(migration.shutil, 'copyfile', side_effect=AssertionError('copie interdite')), \
                    patch.object(migration.hashlib, 'file_digest', side_effect=AssertionError('lecture interdite')):
                report = migration.qualify_permissions(old, new, witness)
            tree = Path(report['repertoire_temoin'])
            self.assertEqual(report['dacl_verifiees'], 6)
            self.assertEqual(report['proprietaires_verifies'], 6)
            self.assertEqual(report['fichiers_vides'], 3)
            self.assertEqual((tree / 'clients/client.exe').read_bytes(), b'')
            self.assertTrue(all(path.stat().st_size == 0 for path in tree.rglob('*') if path.is_file()))
            self.assertEqual((old / 'clients/client.exe').read_bytes(), b'profil fictif prive')
            self.assertEqual(report['privilege_restauration_actif'], report['temoin_systeme_verifie'])
            self.assertFalse(new.exists())

    @unittest.skipUnless(os.name == 'nt', 'DACL Windows')
    def test_restore_owner_refusal_identifies_relative_path_and_assigned_sid(self):
        from maintenance.production.launcher_owners import WindowsOwners, restore_owners
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            old, dest = root / 'source', root / 'temoins'
            old.mkdir()
            dest.mkdir()
            name = Path('ancien-client.exe')
            (old / name).touch()
            (dest / name).touch()
            with patch.object(WindowsOwners, 'owner', side_effect=[b'source', b'cible']), \
                    patch.object(WindowsOwners, 'sid_text', return_value='S-1-5-18'), \
                    patch.object(WindowsOwners, 'set_owner', side_effect=OSError('1307')):
                with self.assertRaisesRegex(ValueError, 'ancien-client.exe.*S-1-5-18.*SeRestorePrivilege.*1307'):
                    restore_owners(old, dest, [name])

    @unittest.skipUnless(os.name == 'nt', 'DACL Windows')
    def test_windows_protected_profile_and_explicit_restrictions_survive_seed_and_move(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            old, new, cache = root / 'source', root / 'destination', root / 'amorce'
            workspace(old)
            clients = old / 'clients'
            migration.private_directory(clients)
            client = clients / 'client.exe'
            client.write_bytes(b'profil fictif')
            key = clients / 'cle.dpapi'
            key.write_bytes(b'cle fictive')
            # A denial for the built-in Guests group leaves the test process able to verify it.
            sid = '*S-1-5-32-546'
            for args in ([str(clients), '/deny', sid + ':(OI)(CI)R'],
                         [str(key), '/inheritance:d'], [str(key), '/deny', sid + ':W'],
                         [str(client), '/deny', sid + ':W']):
                subprocess.run(['icacls', *args], capture_output=True, check=True)
            def dacl(path):
                result = subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-Command',
                                         '$p=$env:KIARA_TEST_ACL; $acl=if([IO.Directory]::Exists($p)){'
                                         '[IO.Directory]::GetAccessControl($p)}else{[IO.File]::GetAccessControl($p)};'
                                         "$acl.GetOwner([Security.Principal.SecurityIdentifier]).Value;"
                                         "$acl.AreAccessRulesProtected;$acl.AreAccessRulesCanonical;"
                                         "$acl.GetAccessRules($true,$true,[Security.Principal.SecurityIdentifier])|"
                                         "ForEach-Object {'{0}:{1}:{2}:{3}:{4}:{5}' -f $_.IdentityReference.Value,"
                                         "$_.AccessControlType,$_.FileSystemRights,$_.InheritanceFlags,"
                                         "$_.PropagationFlags,$_.IsInherited}|Sort-Object"],
                                        env={**os.environ, 'KIARA_TEST_ACL': str(path)},
                                        capture_output=True, check=True)
                return result.stdout.strip()
            before = {p.name: dacl(p) for p in (clients, client, key)}
            migration.prime(old, new, cache)
            self.assertEqual(prepare(old, new, cache)['fichiers_amorcage_reutilises'], 1)
            for path in (clients, client, key):
                self.assertEqual(dacl(new / path.relative_to(old)), before[path.name])
                self.assertEqual(dacl(path), before[path.name])

    def test_online_seed_reuses_only_verified_files_and_recovers_stale_or_corrupt_copies(self):
        import psutil
        import shutil
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            old, new, cache = root / 'source', root / 'destination', root / 'amorce'
            workspace(old)
            clients = old / 'clients'
            clients.mkdir()
            archive = old / 'sauvegardes'
            archive.mkdir()
            installers = old / 'installateurs'
            installers.mkdir()
            (installers / 'Kiara-fixture.exe').write_bytes(b'installateur finalise')
            (installers / 'Kiara-fixture.exe.tmp').write_bytes(b'en preparation')
            for name in ('stable.exe', 'corrompu.exe', 'remplace.exe'):
                (clients / name).write_bytes((name * 1024).encode('ascii'))
            (archive / 'archive.qwenbackup').write_bytes(b'archive fictive')
            (archive / 'cle.dpapi').write_bytes(b'cle fictive')
            (archive / 'operation.log').write_text('activite')
            (archive / 'nouvelle.tmp').write_bytes(b'en cours')
            marker = old / 'interface.pid.json'
            process = psutil.Process()
            marker.write_text(json.dumps({'pid': process.pid, 'created': process.create_time()}))
            self.assertEqual(migration.prime(old, new, cache)['fichiers_amorces'], 5)
            self.assertFalse((cache / 'installateurs/Kiara-fixture.exe.tmp').exists())
            self.assertFalse((cache / 'espaces-prives').exists())
            self.assertFalse((cache / 'sauvegardes' / 'cle.dpapi').exists())
            self.assertFalse((cache / 'sauvegardes' / 'operation.log').exists())
            self.assertFalse((cache / 'sauvegardes' / 'nouvelle.tmp').exists())
            with self.assertRaisesRegex(ValueError, 'utilise encore'):
                prepare(old, new, cache)
            marker.unlink()
            (clients / 'remplace.exe').write_bytes(b'nouveau contenu')
            (cache / 'clients' / 'corrompu.exe').write_bytes(b'copie incomplete')
            copy = shutil.copyfile
            with patch.object(migration.shutil, 'copyfile', wraps=copy) as copies:
                receipt = prepare(old, new, cache)
            copied_sources = {args[0] for args, _ in copies.call_args_list}
            self.assertNotIn(clients / 'stable.exe', copied_sources)
            self.assertNotIn(archive / 'archive.qwenbackup', copied_sources)
            self.assertEqual(receipt['fichiers_amorcage_reutilises'], 3)
            self.assertNotIn(installers / 'Kiara-fixture.exe', copied_sources)
            for file in clients.iterdir():
                self.assertEqual((new / 'clients' / file.name).read_bytes(), file.read_bytes())
            self.assertFalse((cache / 'clients' / 'stable.exe').exists())
            self.assertEqual((new / 'sauvegardes' / 'cle.dpapi').read_bytes(), b'cle fictive')

    def test_return_preserves_old_clients_and_private_identity(self):
        project = Path(__file__).resolve().parents[2]
        with patch.object(sys, 'path', [str(project / 'lanceur'), str(project / 'shared'), *sys.path]):
            from releases import rollback
            from wg_crypto import keypair
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            old = root / 'source'
            workspace(old)
            (old / 'clients').mkdir()
            client = '1122334455667788'
            token = f'qwen_{client}_' + 'x' * 43
            private, public = keypair()
            profile = {'token': token, 'url': 'wireguard://10.77.0.1:8766', 'transport': 'wireguard',
                       'wireguard': {'private_key': private, 'server_public_key': public, 'preshared_key': private,
                                     'address': '10.77.0.2/32', 'endpoint': '127.0.0.1:51820'}}
            encoded = json.dumps(profile).encode()
            previous = b'fixture' + encoded + struct.pack('<I', len(encoded)) + b'QWENPROFILE1'
            current = (old / 'clients' / (client + '.exe'))
            current.write_bytes(b'client actuel fictif')
            record = {'id': client, 'hash': hashlib.sha256(token.encode()).hexdigest(), 'revoked': False,
                      'wireguard_public_key': public, 'address': profile['wireguard']['address']}
            (old / 'acces-distants.json').write_text(json.dumps({'clients': [record]}))
            for name in ('clients-retour', 'clients-retour-v2', 'clients-retour-v1'):
                archive = old / name
                archive.mkdir()
                (archive / current.name).write_bytes(previous)
                (archive / 'hashes.json').write_text(json.dumps({current.name: hashlib.sha256(previous).hexdigest()}))
                (archive / 'versions.json').write_text(json.dumps({client: {'version': name}}))
            for active in ('clients-retour', 'clients-retour-v2'):
                with self.subTest(active=active):
                    if active != 'clients-retour':
                        (old / 'retour-client.json').write_text(json.dumps({'folder': active}))
                    new = root / ('donnees-' + active)
                    receipt = prepare(old, new)
                    self.assertEqual({p.name for p in new.glob('clients-retour*')}, {active})
                    self.assertEqual(len(receipt['anciens_retours_conserves_a_la_source']), 2)
                    self.assertEqual(rollback(new)['message'].split()[0], '1')
                    self.assertEqual((new / 'clients' / current.name).read_bytes(), previous)
                    self.assertEqual(json.loads((new / 'versions-clients.json').read_text())[client]['version'], active)
                    self.assertEqual(current.read_bytes(), b'client actuel fictif')

    def test_sessions_reopen_from_copy_and_keep_external_runtime_paths_and_history(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            old, new = root / 'source', root / 'destination'
            workspace(old)
            run = old / 'sessions' / 'essai'
            run.mkdir(parents=True)
            asset = old / 'mermaid-runtime'
            asset.mkdir()
            (old / 'session.json').write_text(json.dumps({'directory': str(run)}))
            (run / 'state.json').write_text(json.dumps({'config_path': str(run / 'strata.json')}))
            (run / 'strata.json').write_text(json.dumps({'log': str(run / 'engine.log'), 'runtime': str(asset)}))
            history = json.dumps({'texte': str(run)}).encode('utf-8')
            (run / 'historique.json').write_bytes(history)
            receipt = prepare(old, new)
            new_run = Path(json.loads((new / 'session.json').read_text())['directory'])
            config = Path(json.loads((new_run / 'state.json').read_text())['config_path'])
            self.assertEqual(json.loads(config.read_text()), {'log': str(new_run / 'engine.log'), 'runtime': str(asset)})
            self.assertEqual((new_run / 'historique.json').read_bytes(), history)
            self.assertEqual(len(receipt['configurations_relocalisees']), 3)

    def test_hermes_dependency_junction_is_not_followed_and_other_redirects_abort(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            old, new = root / 'source', root / 'destination'
            workspace(old)
            home = old / 'hermes-fred'
            home.mkdir()
            deps = root / 'dependencies'
            deps.mkdir()
            (deps / 'runtime').write_bytes(b'fictif')
            if os.name == 'nt':
                import _winapi
                make_link = lambda link: _winapi.CreateJunction(str(deps), str(link))
            else:
                make_link = lambda link: link.symlink_to(deps, target_is_directory=True)
            make_link(home / 'installs')
            (home / 'conversations.txt').write_text('conversation fictive')
            prepare(old, new)
            self.assertFalse((new / 'hermes-fred' / 'installs').exists())
            self.assertTrue((new / 'hermes-fred' / 'conversations.txt').is_file())
            self.assertEqual((home / 'installs' / 'runtime').read_bytes(), b'fictif')
            make_link(home / 'autre')
            with self.assertRaisesRegex(ValueError, 'redirigé'):
                prepare(old, root / 'seconde-copie')
            self.assertFalse((root / 'seconde-copie').exists())

    def test_changed_source_and_live_session_do_not_publish_destination(self):
        with tempfile.TemporaryDirectory() as tmp:
            import psutil
            root = Path(tmp).resolve()
            old, new = root / 'source', root / 'destination'
            workspace(old)
            run = old / 'sessions' / 'essai'
            run.mkdir(parents=True)
            (old / 'session.json').write_text(json.dumps({'directory': str(run)}))
            process = psutil.Process()
            state = run / 'state.json'
            state.write_text(json.dumps({'server': {'pid': process.pid, 'created': process.create_time()}}))
            with self.assertRaisesRegex(ValueError, 'utilise encore'):
                prepare(old, new)
            state.write_text('{}')
            check = migration.ensure_offline
            def change_after_copy(source):
                check(source)
                if list(root.glob('kiara-migration-*')):
                    state.write_text('{"status":"modifie"}')
            with patch.object(migration, 'ensure_offline', side_effect=change_after_copy):
                with self.assertRaisesRegex(ValueError, 'changé'):
                    prepare(old, new)
            self.assertFalse(new.exists())
            self.assertEqual(list(root.glob('kiara-migration-*')), [])

    @unittest.skipUnless(os.name == 'nt', 'Démarrage Windows')
    def test_candidate_and_rollback_startup_read_the_same_prepared_copy(self):
        project = Path(__file__).resolve().parents[2]
        template = (project / 'maintenance/production/Demarrer-Production.ps1').read_text(encoding='utf-8-sig')
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            old, new = root / 'source', root / 'donnees-lanceur'
            workspace(old)
            default = r'D:\Kiara\donnees-lanceur'
            self.assertEqual(template.count(default), 1)
            for label in ('candidat', 'retour'):
                version = root / label
                version.mkdir()
                script = version / 'Demarrer-Production.ps1'
                script.write_text(template.replace(default, str(new).replace("'", "''")), encoding='utf-8-sig')
                (version / 'Start-Interface-Qwen.ps1').write_text(
                    "param([switch]$SansNavigateur)\n"
                    "if (!$SansNavigateur) {throw 'Option absente'}\n"
                    "[Console]::WriteLine($env:KIARA_DATA_DIR)\n", encoding='utf-8-sig')
            def start(label):
                return subprocess.run(['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass',
                                       '-File', str(root / label / 'Demarrer-Production.ps1'), '-SansNavigateur'],
                                      capture_output=True, timeout=30)
            self.assertNotEqual(start('candidat').returncode, 0)
            prepare(old, new)
            for label in ('candidat', 'retour'):
                result = start(label)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(Path(os.fsdecode(result.stdout).strip()), new)

    def test_copy_reopens_workspace_and_preserves_opaque_keys_and_empty_directories(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            old, new = root / 'source', root / 'donnees-lanceur'
            empty = old / 'espaces-prives/vide'
            empty.mkdir(parents=True)
            (old / 'app.py').write_text('pass')
            key = old / 'espaces-prives/cle'
            key.write_bytes(b'cle de recette')
            (old / 'profil.json').write_text(json.dumps({'cle': str(key)}))
            dbpath = Path('espaces-prives/espaces.sqlite3')
            with closing(sqlite3.connect(old / dbpath)) as db:
                db.execute('create table notes (texte text)')
                db.execute("insert into notes values ('note de recette')")
                db.commit()
            self.assertEqual(prepare(old, new)['fichiers_verifies'], 3)
            self.assertEqual((new / key.relative_to(old)).read_bytes(), key.read_bytes())
            self.assertTrue((new / empty.relative_to(old)).is_dir())
            self.assertFalse((new / 'app.py').exists())
            self.assertEqual(json.loads((new / 'profil.json').read_text())['cle'], str(new / key.relative_to(old)))
            with closing(sqlite3.connect((new / dbpath).as_uri() + '?mode=ro', uri=True)) as db:
                self.assertEqual(db.execute('select texte from notes').fetchone(), ('note de recette',))
            with self.assertRaises(ValueError):
                prepare(old, new)

    def test_qualified_python_detects_substitution_and_extra_module(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            sources = {}
            for name in ENTRYPOINTS:
                path = root / name
                path.parent.mkdir(exist_ok=True, parents=True)
                path.write_bytes(b'# original')
                sources[name] = hashlib.sha256(path.read_bytes()).hexdigest()
            manifest = {'component': 'server', 'version': 2, 'source_files': sources}
            self.assertEqual(verify(root, manifest), len(sources))
            extra = root / 'agent/app/autre.py'
            extra.touch()
            with self.assertRaisesRegex(ValueError, 'absent de la recette'):
                verify(root, manifest)
            extra.unlink()
            (root / ENTRYPOINTS[0]).write_bytes(b'# modifie')
            with self.assertRaisesRegex(ValueError, 'différent'):
                verify(root, manifest)
