"""Drop Windows integrity before decoding documents and bound Python file operations."""
import ctypes
import os
from pathlib import Path
import sys


def lower_windows_integrity():
    from ctypes import wintypes as w
    adv = ctypes.WinDLL('advapi32', use_last_error=True)
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    token = w.HANDLE()
    sid = ctypes.c_void_p()
    class Label(ctypes.Structure):
        _fields_ = [('sid', ctypes.c_void_p), ('attributes', w.DWORD)]
    kernel.GetCurrentProcess.restype = w.HANDLE
    adv.OpenProcessToken.argtypes = [w.HANDLE, w.DWORD, ctypes.POINTER(w.HANDLE)]
    adv.ConvertStringSidToSidW.argtypes = [w.LPCWSTR, ctypes.POINTER(ctypes.c_void_p)]
    adv.GetLengthSid.argtypes = [ctypes.c_void_p]
    adv.SetTokenInformation.argtypes = [w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD]
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    kernel.CloseHandle.argtypes = [w.HANDLE]
    if not adv.OpenProcessToken(kernel.GetCurrentProcess(), 0x0080 | 0x0008, ctypes.byref(token)):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        if not adv.ConvertStringSidToSidW('S-1-16-4096', ctypes.byref(sid)):
            raise ctypes.WinError(ctypes.get_last_error())
        label = Label(sid, 0x20)
        if not adv.SetTokenInformation(token, 25, ctypes.byref(label), ctypes.sizeof(label) + adv.GetLengthSid(sid)):
            raise ctypes.WinError(ctypes.get_last_error())
    finally:
        kernel.LocalFree(sid)
        kernel.CloseHandle(token)


def restrict_parser(scratch, source_root):
    if os.name == 'nt':
        lower_windows_integrity()
    libraries = [Path(p).resolve() for p in sys.path if p and Path(p).exists() and Path(p).resolve() != source_root]
    libraries.extend((source_root / 'app', source_root / 'backend'))
    def audit(event, args):
        if event == 'open' and not isinstance(args[0], int):
            file = Path(os.fsdecode(args[0])).resolve()
            if file.is_relative_to(scratch):
                return
            write = args[2] & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND)
            if write or not any(file.is_relative_to(directory) for directory in libraries):
                raise PermissionError('Accès hors du dossier de traitement.')
        if event in ('os.remove', 'os.rmdir', 'os.mkdir', 'os.chmod', 'os.truncate', 'os.rename',
                     'os.symlink', 'os.link'):
            paths = args[:2] if event in ('os.rename', 'os.symlink', 'os.link') else args[:1]
            if any(not isinstance(p, (str, bytes)) or not Path(os.fsdecode(p)).resolve().is_relative_to(scratch) for p in paths):
                raise PermissionError('Modification hors du dossier de traitement.')
        if event in ('socket.connect', 'socket.bind', 'os.system', 'os.exec', 'os.posix_spawn', 'subprocess.Popen'):
            raise PermissionError('Opération indisponible pendant l’extraction.')
    sys.addaudithook(audit)
