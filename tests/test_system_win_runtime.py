"""Verify the opt-in external-runtime guard without loading the target fixtures.

The fake binaries contain only placeholder headers, no code. Win32 and Tk are
mocked in the startup tests. Nothing is installed or removed from the OS.
"""

from pathlib import Path
import ctypes
import hashlib
import importlib.util
import struct
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock as mk
ROOT = Path(__file__).resolve().parents[1]
src = ROOT / 'tools' / 'build_windows.py'
sp=importlib.util.spec_from_file_location('external_runtime_qa',src)
b=importlib.util.module_from_spec(sp); sys.modules[sp.name]=b; sp.loader.exec_module(b)
def sha(x): return hashlib.sha256(x).hexdigest()
def fixture_image(tag):
    # Header coercion only: no runnable sections, imports, or instructions.
    data=bytearray(96)
    struct.pack_into('<2s',data,0,b'MZ')
    struct.pack_into('<I',data,60,64)
    struct.pack_into('<4sH',data,64,b'PE\x00\x00',0x8664)
    struct.pack_into('<H',data,88,0x20b)
    return bytes(data)+tag
DEF={'_internal/VCRUNTIME140.dll':fixture_image(b'bundled sidecar fixture'),
     '_internal/python313.dll':fixture_image(b'python runtime fixture'),
     '_internal/_tkinter.pyd':fixture_image(b'non-Microsoft fixture'),
     'LICENSE':b'original project notice',
     'LocalAIDoctor.exe':b'not executable test data'}
contract={'remove':{'_internal/VCRUNTIME140.dll':sha(DEF['_internal/VCRUNTIME140.dll'])},
          'retain':{n:sha(DEF[n]) for n in ('_internal/python313.dll','_internal/_tkinter.pyd')}}
def check(mode):
    with tempfile.TemporaryDirectory(prefix='doctor-external-crt-qa-') as td:
        folder=Path(td)/'bundle'
        fixtures=dict(DEF)
        strip=True
        expected=True
        post=False
        if mode=='bad-msvcrt': fixtures['_internal/VCRUNTIME140.dll']=fixture_image(b'baseline differs');expected=False
        if mode=='bad-python': fixtures['_internal/python313.dll']=fixture_image(b'baseline differs');expected=False
        if mode=='bad-pyd': fixtures['_internal/_tkinter.pyd']=fixture_image(b'baseline differs');expected=False
        if mode=='miss-python': fixtures.pop('_internal/python313.dll');expected=False
        if mode=='miss-pyd': fixtures.pop('_internal/_tkinter.pyd');expected=False
        if mode=='unknown-dll': fixtures['_internal/unknown.dll']=fixture_image(b'unknown test data');expected=False
        if mode=='unknown-rt': fixtures['_internal/api-ms-win-sample-l1-1-0.dll']=fixture_image(b'test data');expected=False
        if mode=='nested-zip': fixtures['_internal/test-driver.zip']=b'test data';expected=False
        if mode=='nested-installer': fixtures['_internal/test-driver.msi']=b'test data';expected=False
        if mode=='nested-cab': fixtures['_internal/test-driver.cab']=b'test data';expected=False
        if mode=='extra-exe': fixtures['_internal/test-tool.exe']=fixture_image(b'test data');expected=False
        if mode=='rt-in-existing-after-audit': strip=False;expected=False
        if mode=='already-clean': fixtures.pop('_internal/VCRUNTIME140.dll');strip=False
        if mode=='restored-after-audit': post=True
        for rel,data in fixtures.items():
            f=folder/rel
            f.parent.mkdir(parents=True,exist_ok=True)
            f.write_bytes(data)
        with mk.patch.object(b,'load_system_runtime_manifest',return_value=contract),mk.patch.object(b,'verify_windows_gui_pe'):
            try:
                b.audit_system_runtime_bundle(folder,strip=strip)
            except (RuntimeError, ValueError, OSError) as exc:
                assert not expected,(mode,exc)
                if '_internal/VCRUNTIME140.dll' in fixtures:
                    assert (folder/'_internal'/'VCRUNTIME140.dll').read_bytes()==fixtures['_internal/VCRUNTIME140.dll']
            else:
                assert expected,(mode,'did not reject')
                for rel in set(contract['retain'])|{'LICENSE'}:
                    assert (folder/rel).read_bytes()==DEF[rel]
                assert not (folder/'_internal'/'VCRUNTIME140.dll').exists()
                b.audit_system_runtime_bundle(folder,strip=False)
                if post:
                    (folder/'_internal'/'VCRUNTIME140.dll').write_bytes(DEF['_internal/VCRUNTIME140.dll'])
                    try: b.audit_system_runtime_bundle(folder,strip=False)
                    except (RuntimeError, ValueError, OSError): pass
                    else: raise AssertionError('failed to detect reintroduced runtime')

spec=importlib.util.spec_from_file_location('external_runtime_entry_qa',ROOT/'tools'/'windows_gui_entry.py')
e=importlib.util.module_from_spec(spec)
with mk.patch.object(sys,'path',[str(ROOT),*sys.path]):
    spec.loader.exec_module(e)


class SystemRuntimeBuildTests(unittest.TestCase):
    def test_inventory_cases(self):
        for case in ('strip-and-retain','already-clean','bad-msvcrt','bad-python','bad-pyd',
                     'miss-python','miss-pyd','unknown-dll','unknown-rt','nested-zip',
                     'nested-installer','nested-cab','extra-exe','rt-in-existing-after-audit',
                     'restored-after-audit'):
            with self.subTest(case=case):
                check(case)

    def test_runtime_accepts_only_complete_system_paths(self):
        def set_text(buffer,text):
            buffer.value=text
            return len(text)
        files=('ucrtbase.dll','vcruntime140.dll','vcruntime140_1.dll')
        with tempfile.TemporaryDirectory(prefix='doctor-runtime-path-qa-') as td:
            fixture=Path(td)
            system=fixture/'System32'; system.mkdir()
            private=fixture/'other'; private.mkdir()
            for name in files:
                (system/name).touch()
            (private/files[1]).touch()
            for mode in ('system','wrong-directory','truncated','not-loaded'):
                with self.subTest(mode=mode):
                    paths={name:str(system/name) for name in files}
                    if mode=='wrong-directory':
                        paths[files[1]]=str(private/files[1])
                    kernel=SimpleNamespace(
                        GetSystemDirectoryW=mk.Mock(side_effect=lambda b,n:set_text(b,str(system))),
                        GetModuleHandleW=mk.Mock(side_effect=lambda name:0 if name==files[2] and mode=='not-loaded' else files.index(name)+1),
                        GetModuleFileNameW=mk.Mock(side_effect=lambda h,b,n:n if h==3 and mode=='truncated' else set_text(b,paths[files[h-1]])),
                    )
                    with mk.patch.object(ctypes,'WinDLL',return_value=kernel,create=True) as loader, \
                         mk.patch.object(sys,'platform','win32'), \
                         mk.patch.object(sys,'getwindowsversion',return_value=SimpleNamespace(major=10),create=True), \
                         mk.patch.dict(sys.modules,{'_wmi':SimpleNamespace()}):
                        self.assertIs(e._windows_system_runtime_loaded(), mode=='system')
                        loader.assert_called_once_with('kernel32',use_last_error=True,winmode=0x800)

    def test_entrypoint_requires_runtime_proof_only_in_external_mode(self):
        cases=[('--portable-self-test',False,0),('--portable-system-runtime-self-test',False,1),
               ('--portable-system-runtime-self-test',True,0)]
        for argument,runtime,result in cases:
            with self.subTest(argument=argument,runtime=runtime):
                window_root=mk.MagicMock()
                window_root.state.return_value='withdrawn'
                window_root.title.return_value='Local AI Doctor '+e.__version__
                app=mk.MagicMock()
                app.diagnose_button.cget.side_effect=[e.STRINGS['en']['diagnose'],e.STRINGS['fr']['diagnose']]
                ui=(SimpleNamespace(Tk=lambda:window_root),)
                with mk.patch.object(sys,'argv',['doctor.exe',argument]), \
                     mk.patch.object(e,'_load_tk',return_value=ui), \
                     mk.patch.object(e,'DoctorWindow',return_value=app), \
                     mk.patch.object(e,'_windows_system_runtime_loaded',return_value=runtime) as check_runtime:
                    self.assertEqual(e.main(),result)
                    window_root.withdraw.assert_called_once()
                    window_root.destroy.assert_called_once()
                    if argument=='--portable-system-runtime-self-test':
                        check_runtime.assert_called_once()
                    else:
                        check_runtime.assert_not_called()
