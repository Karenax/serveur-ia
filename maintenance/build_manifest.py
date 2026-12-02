"""Record the actual source/tool/runtime versions beside a built public artifact."""
import argparse
from datetime import datetime, timezone
import hashlib
import importlib.metadata
import json
from pathlib import Path
import platform
import subprocess
import sys

WINDOWS_EXTENSION_SOURCES = tuple('agent/extensions/thunderbird-agent/' + name for name in (
    'manifest.json', 'core.js', 'background.js', 'options.html', 'options.js',
))

ROOT=Path(__file__).resolve().parents[1]
SOURCE_DIRS=('lanceur','client-qwen','client-android','client-voice','maintenance')
COMPONENT_DIRS={
    'windows':('client-qwen','client-tauri','client-voice','shared','maintenance/2026-10-25-assistant-integration',
               *WINDOWS_EXTENSION_SOURCES),
    'android':('client-android','client-qwen','maintenance/2026-10-25-assistant-integration'),
    'server':('lanceur','shared','maintenance/codex','agent/app','agent/backend','agent/scripts',
              'agent/extensions','agent/web/src','agent/web/public','agent/web/package.json',
              'agent/web/pnpm-lock.yaml','agent/web/pnpm-workspace.yaml','agent/web/index.html',
              'agent/web/tsconfig.json','agent/web/vite.config.ts','agent/README.md',
              'agent/README_BACKEND.md','agent/THIRD_PARTY_NOTICES.md','agent/requirements*.txt',
              'agent/requirements*.in','Start-Interface-Qwen.ps1','strata-iq4-p100-hybride.json',
              'maintenance/package_server.py'),
    'voice':('client-voice','shared'),
}
WEB_CONVERSATION_SOURCES = tuple('client-qwen/' + name for name in (
    'chat.html', 'workspace.html', 'ui.css', 'ui.js', 'attachments.js', 'corrector.js', 'selection.js',
    'thinking.js', 'voice.js', 'conversation.js', 'project-reply.js', 'project-reply.css',
    'project-conversation.js', 'web_conversations.js',
    'markdown.js', 'vendor/markdown-it.min.js', 'kiara-shell.html', 'notification-settings-panel.js',
    'help.html', 'help.css', 'help.mjs', 'help.d.mts',
))
SUFFIXES={'.py','.js','.cjs','.html','.css','.ps1','.cmd','.go','.mod','.sum','.java','.gradle','.xml','.toml','.properties','.cpp','.h','.cmake','.json','.rs','.nsh'}
AGENT_SUFFIXES={'.ts','.tsx','.mjs','.svg','.md','.yml','.yaml','.in','.ico','.png','.po'}

def command(arguments,cwd=ROOT):
    result=subprocess.run(arguments,cwd=cwd,capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=30)
    if result.returncode:raise ValueError('Version outil indisponible : '+str(arguments[0]))
    return (result.stdout+result.stderr).strip()

def digest(path):
    with path.open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()

WEB_DIST = Path('agent/web/dist')


def source_path(name, web_dist=None):
    path = Path(name)
    if web_dist is not None and path.is_relative_to(WEB_DIST):
        return Path(web_dist) / path.relative_to(WEB_DIST)
    return ROOT / path


def source_names(component, web_dist=None):
    if component not in COMPONENT_DIRS:raise ValueError('Composant inconnu : '+component)
    listed=command(['git','ls-files','--cached','--others','--exclude-standard','-z',*COMPONENT_DIRS[component],
                    'maintenance/build_manifest.py','maintenance/prepare_build_environment.py',
                    'maintenance/check_windows_artifact.py']).split('\0')
    for name in sorted(set(listed)):
        path=ROOT/name
        if not name or not path.is_file():continue
        if component == 'server' and name in ('agent/scripts/agent_runtime.py', 'lanceur/base-strata.json'):
            continue
        is_windows_input = component == 'windows' and name in {
            'client-tauri/Cargo.lock', 'client-qwen/kiara-relay.spec', 'client-qwen/help.mjs',
        }
        if not is_windows_input and path.suffix.lower() not in SUFFIXES and not (path.suffix=='.txt' and (path.name.startswith('requirements') or path.name=='product-version.txt')):
            if not (component=='server' and name.startswith('agent/') and path.suffix.lower() in AGENT_SUFFIXES):continue
        if path.name.startswith(('test_','preview_','verify_','validate_')) or any(part in {'tests','__pycache__','node_modules'} for part in path.parts):continue
        if '/src/androidTest/' in name or '/src/debug/' in name:continue
        if component=='android' and name.startswith('client-qwen/') and path.suffix not in {'.js','.html','.css'}:continue
        if component=='windows' and ('/android-outils/' in name or
                                     name.startswith(('client-tauri/gen/', 'client-tauri/installer-input/'))):continue
        yield name
    if component == 'server':
        for name in WEB_CONVERSATION_SOURCES:
            if not (ROOT / name).is_file():
                raise ValueError('Source Conversations absente : ' + name)
            yield name
        dist = Path(web_dist) if web_dist is not None else ROOT / WEB_DIST
        assets = dist / 'assets'
        if (not (dist / 'index.html').is_file()
                or not any(assets.glob('*.js')) or not any(assets.glob('*.css'))):
            raise ValueError('Interface Projets absente. Construire agent/web avant de préparer le paquet serveur.')
        for path in (dist, assets, dist / 'index.html', *sorted(assets.iterdir())):
            if path.is_symlink() or path.is_junction():
                raise ValueError('Lien inattendu dans le frontend Agent compilé.')
            if path.is_file() and path.suffix.lower() in {'.html', '.js', '.css', '.svg', '.png', '.ico', '.woff2'}:
                yield (WEB_DIST / path.relative_to(dist)).as_posix()


def generate(artifact,component=None, *, web_dist=None):
    component=component or ('android' if artifact.suffix.lower()=='.apk' else 'windows')
    sources={name:digest(source_path(name, web_dist)) for name in source_names(component, web_dist)}
    engines=json.loads((ROOT/'dependances/moteurs.json').read_text(encoding='utf-8'))
    for row in engines:
        if row.get('patch'):row['patch_sha256']=digest(ROOT/'dependances'/row['patch'])
    result={'version':2,'component':component,'created_at':datetime.now(timezone.utc).isoformat(),'source_commit':command(['git','rev-parse','HEAD']),
            'source_branch':command(['git','branch','--show-current']),'source_files':sources,
            'artifact':{'name':artifact.name,'bytes':artifact.stat().st_size,'sha256':digest(artifact)},
            'host':{'system':platform.system(),'release':platform.release(),'machine':platform.machine()},
            'python':{'version':platform.python_version(),'packages':{
                name:importlib.metadata.version(name) for name in sorted(
                    {d.metadata['Name'] for d in importlib.metadata.distributions()},key=str.lower)}},
            'engines':engines,'tools':{},
            'runtime_locks':{path.name:digest(path) for path in sorted((ROOT/'dependances/verrous').glob('*.requirements.txt'))}}
    spec=json.loads((ROOT/'client-qwen/wireguard-toolchain.json').read_text(encoding='utf-8'))
    for name,path,args in [('go',ROOT/'client-qwen/wireguard-tools/versions'/spec['version']/'go/bin/go.exe',['version']),
                            ('cmake',ROOT/'toolchain/cmake-3.31.8-windows-x86_64/bin/cmake.exe',['--version'])]:
        if path.is_file():result['tools'][name]=command([str(path),*args])
    import os
    java=Path(os.environ.get('JAVA_HOME',''))/'bin/java.exe'
    if java.is_file():result['tools']['java']=command([str(java),'-version'])
    sdk=ROOT/'toolchain/android-sdk'
    result['android']={name:sorted(p.name for p in (sdk/name).iterdir() if p.is_dir()) if (sdk/name).is_dir() else [] for name in ('build-tools','platforms','ndk')}
    result['android']['gradle']='8.13'
    sys.path.insert(0,str(ROOT/'lanceur'))
    from hermes_service import installation
    try:
        native=installation();result['hermes']={'commit':native['commit'],'python':command([str(native['python']),'--version']),
            'clean_checkout':not command(['git','status','--porcelain'],cwd=native['source'])}
    except (OSError,ValueError):result['hermes']={'available':False}
    return result

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--artifact',type=Path,required=True);parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--component',choices=tuple(COMPONENT_DIRS))
    args=parser.parse_args();data=generate(args.artifact.resolve(),args.component);args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print('Build manifest:',args.output.resolve())
