"""Build the Windows player ZIP. Downloads pinned runtime files only at build time."""
import argparse
import hashlib
from pathlib import Path
import shutil
import tempfile
from urllib.request import urlopen
from zipfile import ZipFile, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parents[1]
DEPS = {
 'https://www.python.org/ftp/python/3.13.12/python-3.13.12-embed-amd64.zip':'76f238f606250c87c6beac75dccd35ee99070a13490555936abb6cb64ecce3d0',
 'https://files.pythonhosted.org/packages/d9/82/b9c06c870f3bd8767c201f1edbdf9e8dc34be5b0fbc5682c4f80fe948475/zstandard-0.25.0-cp313-cp313-win_amd64.whl':'1f830a0dac88719af0ae43b8b2d6aef487d437036468ef3c2ea59c51f9d55fd5',
}

def main():
    a=argparse.ArgumentParser()
    for arg in ('native','cache','out','minhook-license'):
        a.add_argument('--'+arg,type=Path,required=True)
    p=a.parse_args()
    p.cache.mkdir(exist_ok=True,parents=True)
    p.out.parent.mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory(dir=p.cache) as tmp:
        dst=Path(tmp)/'Isaac-Recorder'
        rt=dst/'runtime'
        rt.mkdir(parents=True)
        for url,expected in DEPS.items():
            file=p.cache/url.rsplit('/',1)[-1]
            if not file.exists():
                with urlopen(url,timeout=120) as res: file.write_bytes(res.read())
            if hashlib.sha256(file.read_bytes()).hexdigest()!=expected:
                raise ValueError('Runtime dependency mismatch: '+file.name)
            with ZipFile(file) as z: z.extractall(rt)
        (rt/'python313._pth').write_text('python313.zip\n.\n../python\n',encoding='ascii')
        shutil.copytree(ROOT/'mod', dst/'mod')
        for name in ('player','run_recording','replay_run','irr_build','irr_config','load_run'):
            f=Path('python',name+'.py')
            (dst/f.parent).mkdir(exist_ok=True)
            shutil.copyfile(ROOT/f,dst/f)
        shutil.copytree(ROOT/'python/run_viewer',dst/'python/run_viewer',ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
        (dst/'companion').mkdir()
        for name in ('rr_mt.dll','rr_launch.exe'):
            shutil.copyfile(p.native/name,dst/'companion'/name)
        shutil.copyfile(p.minhook_license,dst/'companion/MinHook-LICENSE.txt')
        for name in ('Start Recorder.cmd','View Recording.cmd','Exact Replay.cmd','Recover Recording.cmd','README.md'):
            shutil.copyfile(ROOT/name,dst/name)
        with ZipFile(p.out,'w',ZIP_DEFLATED,compresslevel=6) as z:
            for f in sorted(dst.rglob('*')):
                if f.is_file(): z.write(f, f.relative_to(dst.parent))

if __name__=='__main__': main()

