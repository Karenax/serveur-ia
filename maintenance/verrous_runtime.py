"""Create runtime locks from installed packages and PyPI hashes, or check them offline."""
import argparse
import concurrent.futures
import hashlib
import json
import os
from pathlib import Path
from datetime import date
import subprocess
import sys
import urllib.request

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'dependances/verrous'
sys.path[:0]=[str(ROOT/'lanceur'),str(ROOT/'client-qwen')]
from hermes_service import installation

def environments():
    from eg2_runtime import configuration
    return {'strata':Path(os.environ.get('KIARA_RUNTIME_PYTHON') or ROOT/'Strata-src/.venv/Scripts/python.exe').expanduser().resolve(),
        'eg2':ROOT/'toolchain/eg2-python/Scripts/python.exe',
        'eg2-gpu':ROOT/Path(configuration().get('python','toolchain/eg2-gpu-benchmark-python-20261104/Scripts/python.exe')),
        'voix-serveur':ROOT/'toolchain/phonon-server-python/Scripts/python.exe',
        'conversation-windows':ROOT/'toolchain/conversation-client-python/Scripts/python.exe',
        'hermes-fred':installation()['python'],
        'construction-windows':ROOT/'toolchain/build-python/Scripts/python.exe'}

def inventory(python):
    # Some development venvs inherit a tooling site-packages directory. Resolve
    # each name through Python's import priority instead of retaining the last
    # duplicate distribution enumerated from the fallback directory.
    code="import importlib.metadata as m,json;names=dict.fromkeys(d.metadata['Name'] for d in m.distributions());print(json.dumps({n.lower().replace('_','-'):m.version(n) for n in names}))"
    return json.loads(subprocess.check_output([str(python),'-c',code],text=True))

def public_hashes(item):
    name,version=item
    if name in {'hermes-agent','artifact-tool-v2','kiara-shared'}:
        return item,{'local_or_tooling':True}
    with urllib.request.urlopen('https://pypi.org/pypi/'+name+'/'+version+'/json',timeout=30) as response:
        metadata=json.load(response)
    hashes=sorted({f['digests']['sha256'] for f in metadata['urls'] if not f.get('yanked')})
    if not hashes:raise ValueError('Aucune distribution publique non retirée : '+name)
    return item,{'hashes':hashes}

def create():
    OUT.mkdir(parents=True,exist_ok=True)
    installed={name:inventory(python) for name,python in environments().items()}
    pairs=sorted({pair for packages in installed.values() for pair in packages.items()})
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        artifacts=dict(pool.map(public_hashes,pairs))
    manifest={'format':1,'environments':{},'local_exclusions':['hermes-agent','artifact-tool-v2','kiara-shared']}
    for name,packages in installed.items():
        lines=['# Versions installées et vérifiées le '+date.today().isoformat()+'.',
               '# Installation dans un environnement neuf : pip install --require-hashes -r ce-fichier.']
        public={}
        for package,version in sorted(packages.items()):
            record=artifacts[(package,version)]
            if record.get('local_or_tooling'):
                lines.append('# '+package+'=='+version+' : source locale / outil hors application.')
                continue
            public[package]=version
            lines.append(package+'=='+version+' \\\n'+' \\\n'.join('    --hash=sha256:'+value for value in record['hashes']))
        path=OUT/(name+'.requirements.txt')
        path.write_text('\n'.join(lines)+'\n',encoding='utf-8')
        manifest['environments'][name]={'packages':public,'sha256':hashlib.sha256(path.read_bytes()).hexdigest()}
    (OUT/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print('Verrous et empreintes publiques générés pour '+str(len(installed))+' environnements.')

def check():
    manifest=json.loads((OUT/'manifest.json').read_text(encoding='utf-8'))
    results=[]
    for name,python in environments().items():
        try:
            locked=manifest['environments'][name]
            path=OUT/(name+'.requirements.txt')
            if hashlib.sha256(path.read_bytes()).hexdigest()!=locked['sha256']:
                raise ValueError('Verrou modifié sans nouveau manifeste.')
            actual=inventory(python)
            wrong={p:{'expected':v,'installed':actual.get(p)} for p,v in locked['packages'].items() if actual.get(p)!=v}
            extra=set(actual)-set(locked['packages'])-set(manifest['local_exclusions'])
            results.append({'runtime':name,'passed':not(wrong or extra),'mismatch':wrong,'extra':sorted(extra)})
        except (OSError,ValueError,KeyError,subprocess.SubprocessError) as error:
            results.append({'runtime':name,'passed':False,'error':str(error)})
    print(json.dumps({'passed':all(value['passed'] for value in results),'environments':results},ensure_ascii=False,indent=2))
    if any(not value['passed'] for value in results):raise SystemExit(1)

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('phase',choices=['create','check']);args=parser.parse_args()
    globals()[args.phase]()
