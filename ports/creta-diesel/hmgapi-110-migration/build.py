"""Build the one-time Creta migration packages and the USB layout for the move to official HMG-API 1.1.0.

  python3 build.py --upstream <official 1.1.0 NEMESIS zip> --map <expanded 260430 map dir>
                   --mods <HMG-API mod zips...> --out <usb dir>

Official packages go on the stick byte for byte (their SHA256 is checked against the
release's). Only the two small Creta packages are ours.
"""
import argparse
import hashlib
import io
import shutil
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
OFFICIAL_SHA = {
    'hmgapi-1.1.0-nemesis.zip': '2fafa1bc07f5e571979eab494e30eed814cb11815445ee2be771ed0d56c3afd5',
}

ap = argparse.ArgumentParser()
ap.add_argument('--upstream', type=Path, required=True)
ap.add_argument('--map', type=Path, required=True)
ap.add_argument('--mods', type=Path, nargs='+', required=True)
ap.add_argument('--rollback', nargs='*', default=[], metavar='ZIP=NAME', help='old NEMESIS packages kept on the stick for a rollback')
ap.add_argument('--extra', nargs='*', default=[], metavar='ZIP=NAME=DESC', help='more NEMESIS packages, listed after the map')
ap.add_argument('--out', type=Path, required=True, help='an empty or missing build folder: replaced. Never a USB stick')
a = ap.parse_args()

sha = lambda b: hashlib.sha256(b).hexdigest()
md5 = lambda b: hashlib.md5(b).hexdigest()
FIXED = (2026, 12, 15, 0, 0, 0)


def zwrite(path, files):
    """files: {name: (bytes, mode)} in a fixed order, fixed times"""
    with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as z:
        for name in sorted(files):
            data, mode = files[name]
            info = zipfile.ZipInfo(name, FIXED)
            info.external_attr = (0o100000 | mode) << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, data)


def nemesis_data(pid, name, version, desc):
    assert len(desc) <= 64, f'short-desc over 64 chars: {desc}'
    return (f'[nemesis]\nversion=1.1\nid={pid}\nname={name}\ntype=application\npackage-version={version}\n'
            f'short-desc="{desc}"\nos="SU2IFL.IND.0000.V010.001.260430"\nmodels=any\npostinstall=scripts/postinstall.sh\n').encode()


up = a.upstream.read_bytes()
assert sha(up) == OFFICIAL_SHA[a.upstream.name], 'official HMG-API zip does not match the release'
with zipfile.ZipFile(io.BytesIO(up)) as z:
    hmgapi_pkg = z.read('packages/hmgapi.zip')

out = a.out
assert not str(out.resolve()).startswith('/Volumes/'), 'build into a local folder, then copy to the stick'
if out.exists():
    shutil.rmtree(out)
(out / 'packages').mkdir(parents=True)
(out / 'HMGAPI/updates').mkdir(parents=True)

# 1. prep (ours)
post = b'#!/system/bin/sh\nunset ROOT CRETA_TEST CRETA_TEST_PM\nexec /system/bin/sh ./prep.sh\n'
zwrite(out / 'packages/creta-migrate-prep.zip', {
    'NEMESIS.data': (nemesis_data('creta.migrate.prep', '1 - Creta migration prep', '1.1.0',
                                  'Run first: gets the old base ready for HMG-API 1.1.0.'), 0o644),
    'scripts/postinstall.sh': (post, 0o755),
    'prep.sh': ((HERE / 'prep/prep.sh').read_bytes(), 0o755),
})
# 2. official HMG-API 1.1.0, unchanged
(out / 'packages/hmgapi.zip').write_bytes(hmgapi_pkg)
# 3. map (ours)
mapfiles = {f'map/{p.name}': (p.read_bytes(), 0o644) for p in sorted(a.map.glob('*.json'))}
assert len(mapfiles) == 12, 'expected car.json plus 11 app files'
md5list = ''.join(f'{md5(d)}  {n[4:]}\n' for n, (d, _) in sorted(mapfiles.items())).encode()
zwrite(out / 'packages/creta-map-260430.zip', dict(mapfiles, **{
    'NEMESIS.data': (nemesis_data('creta.map.260430', '3 - Creta map 260430', '1.0.0',
                                  'Run after HMG-API 1.1.0: full hook map for this car.'), 0o644),
    'scripts/postinstall.sh': (b'#!/system/bin/sh\nunset ROOT CRETA_TEST\nexec /system/bin/sh ./map.sh "$PWD"\n', 0o755),
    'map.sh': ((HERE / 'map/map.sh').read_bytes(), 0o755),
    'map.md5': (md5list, 0o644),
}))
listed = []
for x in a.extra:
    z, n, d = x.split('=', 2)
    shutil.copy2(z, out / 'packages' / Path(z).name)
    listed.append((f'packages/{Path(z).name}', n, d))
for r in a.rollback:
    z, n = r.split('=', 1)
    listed.append((f'rollback/{Path(z).name}', n, 'Rollback only. Do not install unless told to.'))
assert all(len(n) <= 64 and len(d) <= 64 for _, n, d in listed)
(out / 'NEMESIS.data').write_bytes(
    b'[nemesis]\nversion=1.1\ntype=list\n\n'
    b'[package.0]\npath=packages/creta-migrate-prep.zip\nname=1 - Creta migration prep\nshort-desc=Run first: gets the old base ready for HMG-API 1.1.0.\n\n'
    b'[package.1]\npath=packages/hmgapi.zip\nname=2 - HMG-API 1.1.0 (official)\nshort-desc=Official HMG-API 1.1.0 over the current base.\n\n'
    b'[package.2]\npath=packages/creta-map-260430.zip\nname=3 - Creta map 260430\nshort-desc=Run after HMG-API 1.1.0: full hook map for this car.\n'
    + b''.join(f'\n[package.{3 + i}]\npath={p}\nname={n}\nshort-desc={d}\n'.encode() for i, (p, n, d) in enumerate(listed)))
if a.rollback:
    (out / 'rollback').mkdir()
    for r in a.rollback:
        src = Path(r.split('=', 1)[0])
        assert len(r.split('=', 1)[1]) <= 64
        shutil.copy2(src, out / 'rollback' / src.name)
# 4. HMG-API mods for "Check USB updates"
for m in a.mods:
    shutil.copy2(m, out / 'HMGAPI/updates' / m.name)

with open(out / 'SHA256SUMS', 'w') as f:
    for p in sorted(out.rglob('*')):
        if p.is_file() and p.name != 'SHA256SUMS':
            f.write(f'{sha(p.read_bytes())}  {p.relative_to(out)}\n')
print((out / 'SHA256SUMS').read_text())
