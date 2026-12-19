# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_all

from pathlib import Path

client = Path(SPECPATH).resolve()

datas = [(str(client / 'voice'), 'voice'), (str(client / 'voice.js'), '.'), (str(client / 'conversation.js'), '.'), (str(client / 'workspace.html'), '.'), (str(client / 'ui.css'), '.'), (str(client / 'ui.js'), '.'), (str(client / 'project-followup.js'), '.'), (str(client / 'project-companion.js'), '.'), (str(client / 'attachments.js'), '.'), (str(client / 'selection.js'), '.'), (str(client / 'thinking.js'), '.'), (str(client / 'markdown.js'), '.'), (str(client / 'corrector.js'), '.'), (str(client / 'vendor'), 'vendor'), (str(client / 'chat.html'), '.'), (str(client / 'LICENSE.txt'), '.'), (str(client / 'THIRD-PARTY.txt'), '.')]
datas.append((str(client.parent / 'shared/web/project-reply.js'), '.'))
datas += [(str(client / name), '.') for name in (
    'planning_local.html', 'planning_local.js', 'planning_local.css', 'project-reply.css')]
binaries = [(str(client / 'wireguard-bridge.exe'), '.')]
hiddenimports = []
tmp_ret = collect_all('kiara_shared')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]
tmp_ret = collect_all('webview')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]
tmp_ret = collect_all('pythonnet')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]
tmp_ret = collect_all('clr_loader')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]


a = Analysis(
    [str(client / 'client.py')],
    pathex=[str(client.parent / 'shared'), str(client.parent / 'agent/backend')],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='Accès serveur Fred',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    version=str(client / 'product-version.txt'),
    icon=[str(client / 'fred.ico')],
)
