"""Verify the network files resolved by the original 4.0.52 and 4.0.53 launchers."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


VERSIONS = ("4.0.52", "4.0.53")
BRIDGE = "client-qwen/wireguard-bridge-4039.exe"
LEGACY_BRIDGE = "client-qwen/wireguard-bridge.exe"
FIREWALL = "lanceur/Autoriser-WireGuard.ps1"
LAN = "lanceur/Configurer-Qwen-LAN.ps1"
HASHES = {
    BRIDGE: "1eaffd4cca049e2a280610fcd77aaf3b9385205f87ecbdd83f1d52b0d156528a",
    LEGACY_BRIDGE: "4db788e9f745c78e525df4be851531116c516fa2813a02f253be9160dfedcc6e",
    FIREWALL: "2a802a377a0dc2e7d276de278db5fc95ef1b58ac47e02d47f58622d29ba23e9f",
    LAN: "9553589900bb67d43cc427b6c1734efbdc3ba31ad77718c9954d1a287bcb33be",
}
# The path contract is specific to these released modules, not just their directory names.
MODULES = {
    "lanceur/core.py": "927b402b01431fde353b04167608727670a17faff694011c480957d15363db39",
    "lanceur/wireguard_access.py": "1eb41f8f827b1744795829b771f6874c289755dac31cfae1493ffdab0056fe89",
    "lanceur/local_network.py": "ac8f7f6167b96a1bea8e183c161d78606dc749b5128e84e692f234bcdd3119be",
}
ADAPTER = Path(__file__).resolve().parents[2] / "lanceur" / "Autoriser-Pont-WireGuard.ps1"
ADAPTER_SHA256 = "29e1d496e3ad145ad490c725b365555fae4a14ae8b04e52d0f1d2928baacb4fb"
# The displaced owner belongs to Fred's previous Windows installation. The
# exception is solely for the migrated data directory, never for a program.
HISTORICAL_DATA_OWNER = "S-1-5-21-3741671113-2650798458-3897971733-1009"


def direct(path):
    path = Path(path).absolute()
    if path.resolve() != path or any(p.is_symlink() or p.is_junction() for p in (path, *path.parents)):
        raise ValueError(f"Chemin de compatibilité redirigé : {path}")
    return path


def digest(path):
    with direct(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def sidecars(directory):
    directory = direct(directory)
    if not directory.exists():
        return {}
    return {entry.name: digest(entry) for entry in directory.iterdir() if entry.suffix.lower() == ".dll"}


def checked(path, expected):
    actual = digest(path)
    if actual != expected:
        raise ValueError(f"Empreinte réseau différente de celle des versions qualifiées : {path} ({actual})")
    return actual


def verify(versions, source, destination, *, require_ready=False):
    versions, source, destination = map(direct, (versions, source, destination))
    if source == destination or not destination.name or destination.name.lower() == "client-qwen":
        raise ValueError("Choisissez une racine de données cible distincte.")
    observed = {}
    libraries = {}
    releases = {}
    for version in VERSIONS:
        # The installed rollback is deliberately a junction to its versioned
        # checkout. Only the release root is resolved; nested links stay forbidden.
        release = direct((versions / version).resolve(strict=True))
        if release.name != version:
            raise ValueError(f"Cible de version différente : {release}")
        releases[version] = release
        observed[version] = {name: checked(release / name, expected)
                             for name, expected in (MODULES | HASHES).items()}
        libraries[version] = sidecars(release / "client-qwen")
    old = {name: (source / Path(name).name if name in (FIREWALL, LAN) else source.parent / name)
           for name in HASHES}
    observed["ancienne_racine"] = {name: checked(old[name], expected) for name, expected in HASHES.items()}
    libraries["ancienne_racine"] = sidecars(source.parent / "client-qwen")
    libraries["cible"] = sidecars(destination.parent / "client-qwen")
    if any(libraries.values()):
        raise ValueError("DLL applicative adjacente absente du lot qualifié : " + json.dumps(libraries, ensure_ascii=False))

    reference = releases[VERSIONS[-1]]
    checked(ADAPTER, ADAPTER_SHA256)
    required = {BRIDGE: reference / BRIDGE,
                str(Path(destination.name) / Path(FIREWALL).name): ADAPTER,
                str(Path(destination.name) / Path(LAN).name): reference / LAN}
    files = []
    for relative, original in required.items():
        target = direct(destination.parent / relative)
        expected = digest(original)
        if target.exists():
            checked(target, expected)
            if require_ready:
                if relative == BRIDGE:
                    check_writers(target.parent)
                else:
                    check_data_root(target.parent, source)
                check_writers(target)
        elif require_ready:
            raise ValueError(f"Dépendance réseau absente à l’emplacement utilisé : {target}")
        files.append({"origine": str(original), "relatif": Path(relative).as_posix(), "cible": str(target),
                      "sha256": expected, "presente": target.exists()})
    return {"versions": observed, "racines_versions": {v: str(p) for v, p in releases.items()},
            "dll_adjacentes": libraries, "fichiers": files,
            "ancien_pont": str(old[BRIDGE]), "ancienne_aide": str(old[FIREWALL]),
            "pare_feu": "Vérifier séparément l’autorisation UDP pour le chemin exact du pont à la bascule."}


def stage(report, directory):
    """Construct an operator-reviewable tree. Never write into a launcher or its data."""
    directory = direct(directory)
    if directory.exists():
        raise ValueError(f"Le dossier de préparation doit être neuf : {directory}")
    forbidden = [Path(row[key]).parent for row in report["fichiers"] for key in ("origine", "cible")]
    forbidden.extend((Path(report["ancien_pont"]).parent, Path(report["ancienne_aide"]).parent))
    if any(directory.is_relative_to(parent) or parent.is_relative_to(directory) for parent in forbidden):
        raise ValueError("Préparez les fichiers en dehors des dossiers actifs et de destination.")
    with tempfile.TemporaryDirectory(dir=directory.parent, prefix="kiara-reseau-") as work:
        tree = Path(work) / "aménagement"
        tree.mkdir()
        for row in report["fichiers"]:
            target = tree / row["relatif"]
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(direct(row["origine"]), target)
            checked(target, row["sha256"])
        tree.rename(directory)


def check_writers(path):
    """Files executed by the launcher must not be writable by other local accounts."""
    _check_acl(path)


def check_data_root(path, source):
    """Keep the original offline owner's SID only on the migrated data root."""
    path, source = direct(path), direct(source)
    if not path.is_dir() or not source.is_dir() or path == source:
        raise ValueError("Deux racines de données distinctes sont requises pour comparer le propriétaire.")
    _check_acl(path, source)


def _check_acl(path, data_source=None):
    path = direct(path)
    if os.name != "nt":
        if path.stat().st_mode & 0o022:
            raise ValueError(f"Droits en écriture trop larges : {path}")
        return
    script = r"""
$ErrorActionPreference='Stop'
$path=$env:KIARA_NETWORK_ACL_CHECK
$acl=if ([IO.Directory]::Exists($path)) { [IO.Directory]::GetAccessControl($path) } else { [IO.File]::GetAccessControl($path) }
$sid=[Security.Principal.SecurityIdentifier]
$trusted=@('S-1-5-18','S-1-5-32-544',[Security.Principal.WindowsIdentity]::GetCurrent().User.Value)
$owner=$acl.GetOwner($sid)
if ($owner.Value -notin $trusted) {
    if (!$env:KIARA_NETWORK_DATA_SOURCE -or $owner.Value -ne $env:KIARA_NETWORK_OLD_OWNER) {
        throw 'Propriétaire hors des identités autorisées.'
    }
    $src=[IO.Directory]::GetAccessControl($env:KIARA_NETWORK_DATA_SOURCE)
    if ($src.GetOwner($sid).Value -ne $owner.Value -or !$acl.AreAccessRulesProtected) {
        throw 'Le propriétaire historique ou la protection de la racine diffère de la copie qualifiée.'
    }
    try { [void]$owner.Translate([Security.Principal.NTAccount]); throw 'Le propriétaire historique est résolu.' }
    catch [Security.Principal.IdentityNotMappedException] {}
    $machine=[Management.ManagementObjectSearcher]::new('SELECT PartOfDomain FROM Win32_ComputerSystem')
    try { $hosts=@($machine.Get()); if ($hosts.Count -ne 1 -or $hosts[0].PartOfDomain -ne $false) {
        throw 'Un poste Windows local hors domaine est requis.'
    }} finally { $machine.Dispose() }
    $fred=[Security.Principal.NTAccount]::new([Environment]::MachineName,'Fred').Translate($sid)
    if (!$fred.AccountDomainSid -or $fred.AccountDomainSid.Value -eq $owner.AccountDomainSid.Value) {
        throw 'Le propriétaire historique appartient au domaine de comptes de ce poste.'
    }
    $trusted=@('S-1-5-18','S-1-5-32-544',$fred.Value)
}
$descriptor=[Security.AccessControl.RawSecurityDescriptor]::new($acl.GetSecurityDescriptorBinaryForm(),0)
if ($null -eq $descriptor.DiscretionaryAcl) { throw 'Permissions absentes.' }
# Write, delete, change ownership/DACL, generic write and generic all.
$write=[uint32]0x500d0156
foreach ($rule in $acl.GetAccessRules($true,$true,$sid)) {
    if ($rule.AccessControlType -eq 'Allow' -and
        $rule.IdentityReference.Value -ne 'S-1-3-4' -and $rule.IdentityReference.Value -notin $trusted -and
        (([int64]$rule.FileSystemRights -band $write) -ne 0)) { throw 'Écriture ouverte à une autre identité.' }
}
"""
    result = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
                            env={**os.environ, "KIARA_NETWORK_ACL_CHECK": str(path),
                                 "KIARA_NETWORK_DATA_SOURCE": str(data_source or ""),
                                 "KIARA_NETWORK_OLD_OWNER": HISTORICAL_DATA_OWNER}, capture_output=True,
                            timeout=20, creationflags=subprocess.CREATE_NO_WINDOW)
    if result.returncode:
        detail = " ".join(result.stderr.decode("oem", errors="replace").splitlines()[:2])
        raise ValueError(f"Droits en écriture ou propriétaire à vérifier : {path}. {detail}")


def install(versions, source, destination, *, part):
    """Prepare the bridge online or install verified helpers in migrated data before restart."""
    if part not in ("pont", "aides"):
        raise ValueError("Phase réseau inconnue.")
    if not __package__:
        # python -I omits the entry script's directory from sys.path.
        sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from maintenance.production.prepare_launcher_data import private_directory
    report = verify(versions, source, destination)
    chosen = [f for f in report["fichiers"] if (f["relatif"] == BRIDGE) == (part == "pont")]
    directory = direct(Path(chosen[0]["cible"]).parent)
    if directory in (direct(source), direct(source).parent / "client-qwen"):
        raise ValueError("La compatibilité doit se trouver hors des chemins historiques actifs.")
    if part == "aides" and not directory.is_dir():
        raise ValueError("Préparez d’abord la nouvelle racine de données.")
    if directory.exists():
        if part == "aides":
            check_data_root(directory, source)
        else:
            check_writers(directory)
    if part == "pont" and directory.exists() and not Path(chosen[0]["cible"]).exists() and any(directory.iterdir()):
        raise ValueError("Répertoire de pont déjà occupé : vérifier son contenu avant la préparation.")
    if all(Path(row["cible"]).exists() for row in chosen):
        for row in chosen:
            check_writers(row["cible"])
        return report
    with tempfile.TemporaryDirectory(dir=directory if directory.exists() else directory.parent, prefix="kiara-reseau-") as work:
        temp = Path(work)
        private_directory(temp)
        check_writers(temp)
        ready = temp / "fichiers"
        ready.mkdir(mode=0o700)
        for row in chosen:
            copy = ready / Path(row["relatif"]).name
            shutil.copyfile(direct(row["origine"]), copy)
            checked(copy, row["sha256"])
            check_writers(copy)
        if not directory.exists():
            if part != "pont":
                raise ValueError("Racine de données absente pendant la préparation.")
            # A complete, access-controlled directory becomes visible atomically.
            ready.rename(directory)
        else:
            for row in chosen:
                target = direct(row["cible"])
                try:
                    os.link(ready / target.name, target)
                except FileExistsError:
                    checked(target, row["sha256"])
    if part == "aides":
        check_data_root(directory, source)
    else:
        check_writers(directory)
    for row in chosen:
        checked(row["cible"], row["sha256"])
        check_writers(row["cible"])
    return verify(versions, source, destination)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("versions", type=Path, help="Dossier contenant les deux versions installées")
    parser.add_argument("source", type=Path, help="Ancienne racine des données du lanceur")
    parser.add_argument("destination", type=Path, help="Future racine des données du lanceur")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--preparer", type=Path, help="Construire séparément l’arborescence dans un dossier neuf")
    modes.add_argument("--verifier-cible", action="store_true", help="Exiger les empreintes exactes à la destination")
    modes.add_argument("--installer", choices=("pont", "aides"), help="Préparer le pont ou compléter les données déjà copiées")
    args = parser.parse_args()
    result = (install(args.versions, args.source, args.destination, part=args.installer) if args.installer else
              verify(args.versions, args.source, args.destination, require_ready=args.verifier_cible))
    if args.preparer:
        stage(result, args.preparer)
    print(json.dumps(result, indent=2, ensure_ascii=False))
