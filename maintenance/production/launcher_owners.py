"""Restore Windows ownership using the caller's existing SeRestorePrivilege."""
from contextlib import contextmanager
import ctypes
from ctypes import wintypes as w
from pathlib import Path


class Luid(ctypes.Structure):
    _fields_ = [('low', w.DWORD), ('high', w.LONG)]


class TokenPrivileges(ctypes.Structure):
    _fields_ = [('count', w.DWORD), ('luid', Luid), ('attributes', w.DWORD)]


class WindowsOwners:
    def __init__(self):
        adv = ctypes.WinDLL('advapi32', use_last_error=True)
        kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        ptr = ctypes.c_void_p
        out = ctypes.POINTER(ptr)
        self.adv = adv
        self.kernel = kernel
        for dll, name, returns, args in (
                (kernel, 'GetCurrentProcess', w.HANDLE, []),
                (kernel, 'CloseHandle', w.BOOL, [w.HANDLE]),
                (kernel, 'LocalFree', ptr, [ptr]),
                (adv, 'OpenProcessToken', w.BOOL, [w.HANDLE, w.DWORD, ctypes.POINTER(w.HANDLE)]),
                (adv, 'LookupPrivilegeValueW', w.BOOL, [w.LPCWSTR, w.LPCWSTR, ctypes.POINTER(Luid)]),
                (adv, 'AdjustTokenPrivileges', w.BOOL, [w.HANDLE, w.BOOL, ctypes.POINTER(TokenPrivileges),
                                                       w.DWORD, ctypes.POINTER(TokenPrivileges), ctypes.POINTER(w.DWORD)]),
                (adv, 'GetNamedSecurityInfoW', w.DWORD, [w.LPCWSTR, w.DWORD, w.DWORD, out, out, out, out, out]),
                (adv, 'SetNamedSecurityInfoW', w.DWORD, [w.LPCWSTR, w.DWORD, w.DWORD, ptr, ptr, ptr, ptr]),
                (adv, 'GetLengthSid', w.DWORD, [ptr]),
                (adv, 'ConvertSidToStringSidW', w.BOOL, [ptr, out]),
                (adv, 'ConvertStringSidToSidW', w.BOOL, [w.LPCWSTR, out])):
            function = getattr(dll, name)
            function.argtypes = args
            function.restype = returns

    @contextmanager
    def restore_privilege(self):
        token = w.HANDLE()
        if not self.adv.OpenProcessToken(self.kernel.GetCurrentProcess(), 0x28, ctypes.byref(token)):
            raise ctypes.WinError(ctypes.get_last_error())
        previous = TokenPrivileges()
        try:
            requested = TokenPrivileges(count=1, attributes=2)  # SE_PRIVILEGE_ENABLED
            if not self.adv.LookupPrivilegeValueW(None, 'SeRestorePrivilege', ctypes.byref(requested.luid)):
                raise ctypes.WinError(ctypes.get_last_error())
            size = w.DWORD()
            ctypes.set_last_error(0)
            if not self.adv.AdjustTokenPrivileges(token, False, ctypes.byref(requested), ctypes.sizeof(previous),
                                                  ctypes.byref(previous), ctypes.byref(size)):
                raise ctypes.WinError(ctypes.get_last_error())
            error = ctypes.get_last_error()
            if error not in (0, 1300):  # ERROR_NOT_ALL_ASSIGNED on a regular token
                raise ctypes.WinError(error)
            yield error == 0
        finally:
            try:
                if previous.count and not self.adv.AdjustTokenPrivileges(
                        token, False, ctypes.byref(previous), 0, None, None):
                    raise ctypes.WinError(ctypes.get_last_error())
            finally:
                self.kernel.CloseHandle(token)

    def owner(self, path):
        descriptor, sid = ctypes.c_void_p(), ctypes.c_void_p()
        code = self.adv.GetNamedSecurityInfoW(str(path), 1, 1, ctypes.byref(sid), None, None,
                                              None, ctypes.byref(descriptor))
        if code:
            raise ctypes.WinError(code)
        try:
            if not sid.value:
                raise ValueError('Propriétaire absent du descripteur NTFS.')
            return ctypes.string_at(sid, self.adv.GetLengthSid(sid))
        finally:
            self.kernel.LocalFree(descriptor)

    def set_owner(self, path, owner):
        code = self.adv.SetNamedSecurityInfoW(str(path), 1, 1, ctypes.c_char_p(owner), None, None, None)
        if code:
            raise ctypes.WinError(code)

    def sid_text(self, owner):
        allocated = ctypes.c_void_p()
        if not self.adv.ConvertSidToStringSidW(ctypes.c_char_p(owner), ctypes.byref(allocated)):
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            return ctypes.wstring_at(allocated)
        finally:
            self.kernel.LocalFree(allocated)

    def test_system_owner(self, path):
        original = self.owner(path)
        system = ctypes.c_void_p()
        if not self.adv.ConvertStringSidToSidW('S-1-5-18', ctypes.byref(system)):
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            sid = ctypes.string_at(system, self.adv.GetLengthSid(system))
            self.set_owner(path, sid)
            if self.owner(path) != sid:
                raise ValueError('La vérification du propriétaire SYSTEM a échoué.')
        finally:
            self.kernel.LocalFree(system)
            self.set_owner(path, original)


def restore_owners(source, destination, names, probe=None):
    control = WindowsOwners()
    changed = 0
    with control.restore_privilege() as enabled:
        if enabled and probe is not None:
            probe.touch(exist_ok=False)
            control.test_system_owner(probe)
        for name in names:
            owner = None
            try:
                original, copied = source / name, destination / name
                if original.resolve(strict=True) != original or copied.resolve(strict=True) != copied:
                    raise ValueError('Chemin redirigé.')
                owner = control.owner(original)
                if control.owner(copied) != owner:
                    control.set_owner(copied, owner)
                    changed += 1
                if control.owner(copied) != owner:
                    raise ValueError('Propriétaire différent après copie.')
            except (OSError, ValueError) as error:
                sid = control.sid_text(owner) if owner else 'inconnu'
                raise ValueError(f'Propriétaire NTFS, chemin relatif « {Path(name)} », SID {sid}, '
                                 f'SeRestorePrivilege {"actif" if enabled else "absent"} : {error}') from error
    return {'proprietaires_verifies': len(names), 'proprietaires_retablis': changed,
            'privilege_restauration_actif': enabled, 'temoin_systeme_verifie': enabled and probe is not None}
