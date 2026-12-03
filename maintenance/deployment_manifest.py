"""Bind component manifests and validation evidence into one deployment record."""
import argparse
from datetime import datetime,timezone
import hashlib
import json
from pathlib import Path
import zipfile

from build_manifest import WEB_DIST

ROOT=Path(__file__).resolve().parents[1]
REQUIRED_CHECKS={'sources','runtimes','server','windows','voice','android','ui','go','go-security','dependencies','maintenance','android-lint'}
WINDOWS_CHECKS = (REQUIRED_CHECKS - {'android', 'android-lint', 'server', 'ui', 'windows'}) | {
    'server-windows', 'ui-windows', 'windows-client', 'business-web', 'tauri', 'transport',
}


def digest(path):
    with path.open('rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()


def generate(manifests,validation,*,scope='all'):
    if scope not in {'all', 'windows'}:
        raise ValueError('Unknown deployment scope: ' + scope)
    evidence=json.loads(validation.read_text(encoding='utf-8'))
    if evidence.get('passed') is not True:raise ValueError('Deployment requires successful validation evidence')
    checked={value['check'] for value in evidence.get('results',[]) if value.get('passed') is True}
    required = WINDOWS_CHECKS if scope == 'windows' else REQUIRED_CHECKS
    if required-checked:raise ValueError('Missing deployment checks: '+','.join(sorted(required-checked)))
    components={}
    for path in manifests:
        data=json.loads(path.read_text(encoding='utf-8'))
        component=data.get('component')
        if data.get('version')!=2 or component not in {'server','windows','android','voice'}:
            raise ValueError('A scoped component manifest is required')
        if scope == 'windows' and component == 'android':
            raise ValueError('Android artifact outside Windows deployment scope')
        if component in components:raise ValueError('Duplicate component: '+component)
        artifact=data['artifact']
        if Path(artifact['name']).name!=artifact['name']:raise ValueError('Invalid artifact name')
        binary=path.parent/artifact['name']
        if not binary.is_file() or binary.stat().st_size!=artifact['bytes'] or digest(binary)!=artifact['sha256']:
            raise ValueError('Artifact no longer matches its manifest: '+component)
        packaged_frontend = {}
        for name,expected in data['source_files'].items():
            source=(ROOT/name).resolve()
            if component == 'server' and Path(name).is_relative_to(WEB_DIST) and source.is_relative_to(ROOT/WEB_DIST):
                packaged_frontend[name] = expected
                continue
            if not source.is_relative_to(ROOT) or not source.is_file() or digest(source)!=expected:
                raise ValueError('Source changed since build: '+name)
        shared_wheel = data.get('shared_wheel', {})
        if shared_wheel and component != 'server':
            raise ValueError('Wheel provenance is only supported for the server package.')
        if packaged_frontend or shared_wheel:
            try:
                with zipfile.ZipFile(binary) as archive:
                    for name, expected in packaged_frontend.items():
                        with archive.open(name) as stream:
                            if hashlib.file_digest(stream,'sha256').hexdigest() != expected:
                                raise ValueError('Packaged frontend changed since build: '+name)
                    for name, expected in shared_wheel.items():
                        if Path(name).parent.as_posix() != 'dependances/kiara-shared':
                            raise ValueError('Unexpected packaged wheel path: '+name)
                        with archive.open(name) as stream:
                            if hashlib.file_digest(stream, 'sha256').hexdigest() != expected:
                                raise ValueError('Packaged shared wheel changed since build: '+name)
            except (zipfile.BadZipFile, KeyError) as error:
                raise ValueError('Packaged server frontend is incomplete') from error
        components[component]={'manifest':path.name,'sha256':digest(path),'artifact':data['artifact'],
                               'source_commit':data['source_commit'],'source_files':data['source_files']}
        if shared_wheel:
            components[component]['shared_wheel'] = shared_wheel
        if 'sbom' in data:
            sbom = data['sbom']
            if sbom['file'] != binary.name + '.cdx.json':
                raise ValueError('Inventaire associé à un nom d’artefact inattendu.')
            sbom_path = binary.with_name(sbom['file'])
            if digest(sbom_path) != sbom['sha256']:
                raise ValueError('Inventaire des dépendances altéré.')
            bom = json.loads(sbom_path.read_text(encoding='utf-8'))
            subject = bom['metadata']['component']
            if (bom.get('bomFormat') != 'CycloneDX' or subject['name'] != binary.name
                    or {'alg': 'SHA-256', 'content': artifact['sha256']} not in subject.get('hashes', [])):
                raise ValueError('L’inventaire ne correspond pas au binaire livré.')
            components[component]['sbom'] = sbom
    if scope == 'windows' and not {'server', 'windows'} <= components.keys():
        raise ValueError('Windows deployment requires the server and Windows manifests')
    return {'format':1,'scope':scope,'created_at':datetime.now(timezone.utc).isoformat(),'components':components,
            'validation':{'file':validation.name,'sha256':digest(validation)}}


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--manifests',type=Path,nargs='+',required=True)
    parser.add_argument('--scope',choices=('all','windows'),default='all')
    parser.add_argument('--validation',type=Path,required=True);parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args();report=generate(args.manifests,args.validation,scope=args.scope)
    args.output.parent.mkdir(parents=True,exist_ok=True);args.output.write_text(json.dumps(report,indent=2),encoding='utf-8')
    print('Deployment manifest:',args.output)
