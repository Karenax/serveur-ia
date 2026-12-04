"""Package Kiara server sources and the built Projets web interface for deployment."""
import argparse
from pathlib import Path
import subprocess
import zipfile
from build_manifest import ROOT,digest,generate,source_names,source_path
from build_shared_wheel import MANIFEST_NAME, verified_wheel
from dependency_inventory import RUNTIMES
from verrous_runtime import HERMES_PYAV_LOCK
import json

WHEEL_PREFIX = 'dependances/kiara-shared/'


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--web-dist',type=Path,help='Use a freshly built frontend from an isolated build directory')
    parser.add_argument('--shared-wheel', type=Path, default=ROOT/'toolchain/build-python/local-wheels',
                        help='Dossier contenant la wheel locale et son manifeste')
    parser.add_argument('--inventory-python', type=Path, default=ROOT/'toolchain/build-python/Scripts/python.exe',
                        help='Interpréteur avec PyYAML verrouillé pour l’inventaire')
    args=parser.parse_args()
    wheel, wheel_hash = verified_wheel(args.shared_wheel, source_root=ROOT)
    wheel_manifest = args.shared_wheel/MANIFEST_NAME
    wheel_inputs = {
        WHEEL_PREFIX + wheel.name: wheel_hash,
        WHEEL_PREFIX + MANIFEST_NAME: digest(wheel_manifest),
    }
    args.output.mkdir(parents=True,exist_ok=True)
    artifact=args.output/'kiara-server-sources.zip'
    with zipfile.ZipFile(artifact,'w',compression=zipfile.ZIP_DEFLATED) as packed:
        for name in source_names('server', args.web_dist):packed.write(source_path(name, args.web_dist),name)
        packed.write(wheel, WHEEL_PREFIX + wheel.name)
        packed.write(wheel_manifest, WHEEL_PREFIX + MANIFEST_NAME)
        runtime_locks = (*(profile + '.requirements.txt' for profile in RUNTIMES['server']), HERMES_PYAV_LOCK)
        for name in ('RECONSTRUIRE-FRED.md', 'ARCHITECTURE-ACTUELLE.md', 'dependances/verrous/manifest.json',
                     *('dependances/verrous/' + lock for lock in runtime_locks)):
            packed.write(ROOT/name,name)
    report=generate(artifact,'server',web_dist=args.web_dist);report['artifact']['kind']='sources-with-agent-web'
    report['shared_wheel'] = wheel_inputs
    sbom = artifact.with_name(artifact.name + '.cdx.json')
    subprocess.run([str(args.inventory_python), '-B', str(ROOT/'maintenance/dependency_inventory.py'),
                    '--scope', 'server', '--output', str(sbom), '--artifact', str(artifact)], check=True)
    report['sbom'] = {'file': sbom.name, 'sha256': digest(sbom)}
    (args.output/'build-manifest.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(artifact)


if __name__=='__main__':main()
