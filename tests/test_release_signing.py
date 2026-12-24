"""Verify release gating with inert files and mocked external processes. No real signing."""
from __future__ import annotations
import contextlib, hashlib, importlib.util, io, shutil, subprocess, sys, tempfile, unittest
from unittest import mock as mk
from pathlib import Path
from zipfile import ZipFile
src=Path(__file__).resolve().parents[1] / 'tools' / 'build_windows.py'
sp=importlib.util.spec_from_file_location('signed_builder_qa',src)
b=importlib.util.module_from_spec(sp); sys.modules[sp.name]=b; sp.loader.exec_module(b)
def check(mode):
    with tempfile.TemporaryDirectory(prefix="doctor-independent-qa-") as t:
        temp=Path(t); out=temp/"out"; tool=temp/"signtool.exe"; tool.write_text("test data; not executable")
        pylic=temp/"TEST_LICENSE"; pylic.write_text("dummy third-party notice")
        thumb='12'*20; ts='https://timestamp.example.test/timestamp'
        args=['--output-dir',str(out)]
        if mode!='unsigned':
            args+=['--sign','--signtool',str(tool),'--certificate-thumbprint',thumb,'--timestamp-url',ts]
        expected_path=out/('Local-AI-Doctor-'+b.package_version()+'-Windows-x64-portable'+('' if mode=='unsigned' else '-signed')+'.zip')
        if mode=='old_existing':
            out.mkdir();expected_path.write_bytes(b'keep existing download')
        calls=[]; result_error=None
        def fake_process(cmd, cwd=None, env=None,check=None,timeout=None,**kwargs):
            assert check is True, "nonzero not checked"
            cmd=list(map(str,cmd)); stage=Path(cwd)
            if 'PyInstaller' in cmd:
                calls.append('bundle')
                bundle=stage/"dist"/b.APP
                (bundle/"_internal").mkdir(parents=True)
                (bundle/(b.APP+".exe")).write_bytes(b"TEST_PACKET; not an executable")
                (bundle/"_internal"/"fixture.bin").write_bytes(b"do not sign dependencies")
            elif cmd[0]==str(tool):
                exe=Path(cmd[-1]); assert exe.name==b.APP+'.exe' and '_internal' not in exe.parts
                if cmd[1]=='sign':
                    calls.append('sign')
                    assert cmd==[str(tool),'sign','/s','My','/sha1',thumb.upper(),'/fd','SHA256','/tr',ts,'/td','SHA256',str(exe)]
                    assert 'dist' in exe.parts
                    if mode.startswith('signerror'): raise subprocess.CalledProcessError(int(mode[-1]),[str(tool),'sign'])
                    if mode=='signtimeout': raise subprocess.TimeoutExpired([str(tool),'sign'],120)
                    if mode=='nochange': return
                    exe.write_bytes(b"test data changed (nothing is signed)")
                elif cmd[1]=='verify':
                    phase='checked_extracted' if 'smoke' in exe.parts else 'checked_bundle'; calls.append(phase)
                    assert cmd==[str(tool),'verify','/pa','/all','/tw',str(exe)]
                    if mode=='verifyerror' and phase=='checked_bundle': raise subprocess.CalledProcessError(1,[str(tool),'verify'])
                    if mode=='missingstamp' and phase=='checked_bundle': raise subprocess.CalledProcessError(2,[str(tool),'verify'])
                    if mode=='badextracted' and phase=='checked_extracted': raise subprocess.CalledProcessError(1,[str(tool),'verify'])
                else: raise AssertionError(cmd)
            elif '--portable-self-test' in cmd:
                exe=Path(cmd[0]); assert 'smoke' in exe.parts and not 'dist' in exe.parts; calls.append('smoke')
                if mode=='badsmoke': raise subprocess.CalledProcessError(7,['self-test'])
                if mode=='changed_during_smoke': exe.write_bytes(b"changed by test")
            elif 'venv' not in cmd and 'pip' not in cmd: raise AssertionError(cmd)
        original_copy=shutil.copyfile
        def copied(src,dst,*a,**kw):
            r=original_copy(src,dst,*a,**kw)
            if mode=='badzipcopy' and Path(dst).suffix=='.zip':
                Path(dst).write_bytes(b"test-only mismatch")
            return r
        original_extract=ZipFile.extractall
        def extracted(self,path=None,members=None,pwd=None):
            r=original_extract(self,path,members,pwd)
            if mode=='removed_after_archive':
                (Path(path)/b.APP/(b.APP+'.exe')).write_text("different fixture contents")
            return r
        stdout=io.StringIO(); stderr=io.StringIO()
        with contextlib.ExitStack() as st:
            st.enter_context(mk.patch.object(b,'require_windows_build_host',return_value=pylic))
            st.enter_context(mk.patch.object(b.subprocess,'run',side_effect=fake_process))
            # These bytes are deliberately non-executable. Model the trusted OS response separately
            # from native checks of a real certificate, which require an authorized publisher identity.
            st.enter_context(mk.patch.object(b,'verify_windows_gui_pe'))
            st.enter_context(mk.patch.object(b,'require_embedded_signature',
                side_effect=ValueError('No valid embedded signature') if mode=='invalidtable' else None))
            st.enter_context(mk.patch.object(b.shutil,'copyfile',side_effect=copied))
            st.enter_context(mk.patch.object(b.ZipFile,'extractall',new=extracted))
            st.enter_context(contextlib.redirect_stdout(stdout)); st.enter_context(contextlib.redirect_stderr(stderr))
            try: b.main(args)
            except SystemExit as exc: result_error=exc.code
        if mode=='old_existing':
            assert not calls and expected_path.read_bytes()==b'keep existing download'
        elif mode in ('unsigned','success'):
            assert result_error is None and expected_path.is_file(),(stderr.getvalue(),calls)
            expected=['bundle','smoke'] if mode=='unsigned' else ['bundle','sign','checked_bundle','checked_extracted','smoke']
            assert calls==expected,(calls,expected)
            with ZipFile(expected_path) as zf:
                assert zf.testzip() is None
                assert zf.read(b.APP+'/LICENSE')==(b.ROOT/'LICENSE').read_bytes()
                assert zf.read(b.APP+'/LICENSE-CPython.txt')==pylic.read_bytes()
                assert zf.read(b.APP+'/THIRD_PARTY_NOTICES.md')==(b.ROOT/'THIRD_PARTY_NOTICES.md').read_bytes()
                for name in b.RUNTIME_NOTICE_HASHES:
                    assert zf.read(b.APP+'/third_party/'+name)==(b.ROOT/'third_party'/name).read_bytes()
                assert zf.read(b.APP+'/_internal/fixture.bin')==b'do not sign dependencies'
                assert hashlib.sha256(zf.read(b.APP+'/'+b.APP+'.exe')).hexdigest() in stdout.getvalue()
                en=zf.read(b.APP+'/README.txt').decode('utf-8-sig')
                fr=zf.read(b.APP+'/README.fr.txt').decode('utf-8-sig'); assert ("n'est pas signée" in fr if mode=='unsigned' else 'Authenticode' in fr)
                assert ('unsigned prerelease' in en) if mode=='unsigned' else ('verified timestamped Authenticode' in en and 'unsigned' not in en)
            assert hashlib.sha256(expected_path.read_bytes()).hexdigest() in stdout.getvalue()
        else:
            assert result_error and not expected_path.exists(),(mode,stdout.getvalue(),stderr.getvalue(),calls)
            assert 'Signing status:' not in stdout.getvalue()
            if mode not in ('badsmoke','changed_during_smoke','badzipcopy'): assert 'smoke' not in calls


PHASES=('unsigned','success','signerror1','signerror2','signerror3','signtimeout','nochange','verifyerror','missingstamp','badextracted','badsmoke','changed_during_smoke','badzipcopy','removed_after_archive','old_existing','invalidtable')


def check_cli(i):
    with tempfile.TemporaryDirectory(prefix='doctor-args-') as td:
        d=Path(td); tool=d/'signtool.exe'; tool.touch()
        base=['--output-dir',str(d/'output')]
        a=['--signtool',str(tool),'--certificate-thumbprint','1'*40,'--timestamp-url','https://timestamp.example.test']
        variants=[a,['--sign'],['--sign']+a[:2],['--sign']+a[:4],
                  ['--sign']+a[:-1]+['http://timestamp.example.test'],
                  ['--sign']+a[:-1]+['https://timestamp.example.test/?query=one'],
                  ['--sign']+a[:-1]+['https://person@timestamp.example.test'],
                  ['--sign']+a[:3]+['bad']+a[4:],['--sign']+a[:1]+['signtool.exe']+a[2:]]
        with mk.patch.object(b,'build') as build,contextlib.redirect_stderr(io.StringIO()):
            try: b.main(base+variants[i])
            except SystemExit as exc: assert exc.code!=0
            else: raise AssertionError('unexpectedly admitted invalid input')
            build.assert_not_called()


class ReleaseSigningTests(unittest.TestCase):
    def test_require_embedded_signature_rejects_non_executable(self):
        with tempfile.TemporaryDirectory(prefix='doctor-not-exe-') as td:
            path=Path(td)/'inert'; path.write_bytes(b'Not a PE document.')
            with self.assertRaises(ValueError):
                b.require_embedded_signature(path)


def make_test(fn, arg):
    def test(self):
        fn(arg)
    return test

for phase in PHASES:
    setattr(ReleaseSigningTests,'test_build_'+phase,make_test(check,phase))
for i in range(9):
    setattr(ReleaseSigningTests,'test_invalid_arguments_'+str(i),make_test(check_cli,i))
