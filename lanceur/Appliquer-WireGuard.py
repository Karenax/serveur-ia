"""Apply the WireGuard migration while leaving the existing model running."""
import argparse
from contextlib import closing
from http.client import HTTPConnection
import json
import subprocess
from core import HOME,ROOT,HIDDEN,read_json,same_process
from remote import AccessStore
from wireguard_access import WireGuardAccess

def console_json(path, data=None, token=None, *, port=8765):
    headers = {'Accept': 'application/json'}
    method, body, timeout = 'GET', None, 10
    if data is not None:
        method, body, timeout = 'POST', json.dumps(data).encode(), 30
        headers.update({'Content-Type': 'application/json', 'X-Launcher-Token': token})
    with closing(HTTPConnection('127.0.0.1', port, timeout=timeout)) as connection:
        connection.request(method, path, body=body, headers=headers)
        with connection.getresponse() as response:
            if not 200 <= response.status < 300:
                raise OSError(f'La console locale a renvoyé HTTP {response.status}.')
            return json.load(response)

def main():
    args=argparse.ArgumentParser()
    args.add_argument('--public-host',required=True)
    args.add_argument('--port',type=int,default=51820)
    args.add_argument('--client-name')
    options=args.parse_args()
    access=WireGuardAccess(AccessStore())
    access.configure({'public_host':options.public_host,'listen_port':options.port})
    process=same_process(read_json(HOME/'interface.pid.json'))
    if process:
        if str(HOME/'app.py').lower() not in ' '.join(process.cmdline()).lower():
            raise ValueError('Le PID ne correspond pas à la console Qwen.')
        process.terminate();process.wait(timeout=10)
    subprocess.run(['powershell.exe','-NoProfile','-ExecutionPolicy','Bypass','-File',
                    str(ROOT/'Start-Interface-Qwen.ps1'),'-SansNavigateur'],check=True,creationflags=HIDDEN)
    token = console_json('/api/remote/launcher-token').get('launcher_token')
    if not isinstance(token, str) or not token:
        raise ValueError('Jeton de la console locale indisponible.')
    print(console_json('/api/remote/activate', {}, token)['message'])
    if options.client_name:
        result = console_json('/api/remote/create-client', {'name': options.client_name}, token)
        print('Client Windows :',HOME/'clients'/(result['id']+'.exe'))

if __name__=='__main__':main()
