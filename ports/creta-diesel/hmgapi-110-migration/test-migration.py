"""Off-car rehearsal: official HMG-API 1.1.0 installed over the diesel Creta's custom base.

Builds a fixture that matches the car after creta-base-repair 1.0.2.1 (status report of
9 Nov 2026), runs the official 1.1.0 install.sh on it with ROOT set, checks the result,
then runs the official uninstall.sh and checks that the stock files come back. Never touches
a mounted car or USB stick.
"""
import argparse
import hashlib
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ap = argparse.ArgumentParser()
ap.add_argument('--base', type=Path, required=True, help='07-base/packages/hmgapi.zip (1.0.1.2)')
ap.add_argument('--repair', type=Path, required=True, help='creta-base-repair-1.0.2.1.zip')
ap.add_argument('--upstream', type=Path, required=True, help='unpacked official 1.1.0 payload folder')
ap.add_argument('--stock', type=Path, required=True, help='CRETA-STOCK capture folder')
ap.add_argument('--qb', type=Path, required=True, help='pre-install qb_runtime.sh copy')
ap.add_argument('--prep', type=Path, required=True)
ap.add_argument('--mappkg', type=Path, required=True, help='creta-map-260430.zip')
ap.add_argument('--keep', type=Path, help='copy the final fixture here for inspection')
a = ap.parse_args()

md5 = lambda p: hashlib.md5(Path(p).read_bytes()).hexdigest()
results = []


def check(name, ok, detail=''):
    results.append((name, bool(ok), detail))
    print(('PASS ' if ok else 'FAIL ') + name + (f' — {detail}' if detail and not ok else ''))


tmp = Path(tempfile.mkdtemp(prefix='hmgapi110-'))
root = tmp / 'root'
mock = tmp / 'mock'
mock.mkdir()
for name, body in {
    # the head unit's md5 prints "<hash> <file>"; macOS md5 doesn't
    'md5': '#!/bin/sh\n[ -f "$1" ] || exit 1\nprintf "%s  %s\\n" "$(/sbin/md5 -q "$1")" "$1"\n',
    'sync': '#!/bin/sh\nexit 0\n',
    'getprop': '#!/bin/sh\n[ "$1" = sys.boot_completed ] && echo 1\nexit 0\n',
    'setprop': '#!/bin/sh\nexit 0\n',
    'am': '#!/bin/sh\nexit 0\n',
    # Android's package manager, only for the HMG-API app: an app signed by another key is
    # refused over the installed one, as on the car. $PMSTATE holds the installed app's signer.
    'pm': '''#!/bin/sh
case "$1" in
    path) [ -f "$PMSTATE" ] && echo "package:/data/app/hmgapi.app-1.apk" ;;
    uninstall) [ "$2" = hmgapi.app ] && [ -f "$PMSTATE" ] && rm -f "$PMSTATE" && echo Success || echo Failure ;;
    install) k=$(/usr/bin/unzip -p "$3" 'META-INF/*.RSA' 'META-INF/*.EC' 'META-INF/*.DSA' 2>/dev/null | /usr/bin/openssl pkcs7 -inform DER -print_certs 2>/dev/null | /sbin/md5 -q)
        if [ -f "$PMSTATE" ] && [ "$(cat "$PMSTATE")" != "$k" ]; then echo 'Failure [INSTALL_PARSE_FAILED_INCONSISTENT_CERTIFICATES]'
        else echo "$k" > "$PMSTATE"; echo Success; fi ;;
esac
''',
    # the head unit's toolbox cp takes no flags
    'cp': '#!/bin/sh\nfor x in "$@"; do case "$x" in -r) ;; -*) echo "cp: flag $x unsupported" >&2; exit 1;; esac; done\nexec /bin/cp "$@"\n',
}.items():
    f = mock / name
    f.write_text(body)
    f.chmod(0o755)

stock_ap = a.stock / 'system/bin/app_process'
stock_qb = a.qb
# install-recovery.sh was not in the stock capture: a NEMESIS-style one stands in for it
nem_ir = '#!/system/bin/sh\n/system/xbin/nemesis boot &\nexit 0\n'


def put(rel, data, mode=0o644):
    f = root / rel
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_bytes(data if isinstance(data, bytes) else data.encode())
    f.chmod(mode)
    return f


OLD_BLOCK = '# HMGAPI_HOOK begin (HMG-API)\nif [ -x /system/bin/hmgapid ]; then /system/bin/hmgapid boot; fi\n# HMGAPI_HOOK end\n'
REPAIR = ('if [ -f /data/creta-base-upgrade-1.0.2.1/READY ]; then\n'
          '  /system/bin/sh /data/creta-base-upgrade-1.0.2.1/recover.sh boot\n'
          '  r=$?; if [ "$r" = 19 ]; then /system/bin/reboot; exit 0; fi\n'
          '  [ "$r" = 0 ] || exit 1\nfi\n')

# ---- the car as it is now ----
with zipfile.ZipFile(a.base) as z:
    base = {n[len('payload/'):]: z.read(n) for n in z.namelist() if n.startswith('payload/') and not n.endswith('/')}
with zipfile.ZipFile(a.repair) as z:
    rep = {n[len('payload/new/'):]: z.read(n) for n in z.namelist() if n.startswith('payload/new/') and not n.endswith('/')}

put('system/bin/app_process', base['app_process'], 0o755)
put('system/bin/app_process.hmgapi-stock', stock_ap.read_bytes(), 0o755)
put('system/bin/hmgapid', rep['system/bin/hmgapid'], 0o755)
put('system/bin/lpatch', base['lpatch'], 0o755)
put('system/lib/libhmgapi_hook.so', base['libhmgapi_hook.so'])
put('system/framework/hmgapi-hook.jar', rep['system/framework/hmgapi-hook.jar'])
qb = stock_qb.read_text()
lines = qb.splitlines(keepends=True)
put('system/etc/qb_runtime.sh', lines[0] + REPAIR + ''.join(lines[1:]) + OLD_BLOCK, 0o755)
ir = nem_ir.splitlines(keepends=True)
put('system/etc/install-recovery.sh', ir[0] + REPAIR + OLD_BLOCK + ''.join(ir[1:]), 0o755)

D = 'data/hmgapi'
put(f'{D}/stock/system/bin/app_process', stock_ap.read_bytes(), 0o755)
put(f'{D}/stock/system/etc/qb_runtime.sh', stock_qb.read_bytes(), 0o755)
put(f'{D}/stock/system/etc/install-recovery.sh', nem_ir, 0o755)
for k, v in base.items():
    if k.startswith('maps/'):
        put(f'{D}/{k}', v, 0o600)
for k in ['lib.sh', 'uninstall.sh', 'boot.sh']:
    put(f'{D}/{k}', rep[f'data/hmgapi/{k}'], 0o700)
put(f'{D}/stock.txt', base.get('stock.txt', b''), 0o600)
installed = ('version 1.0.2.1\nbuild creta-base-repair-1.0.2.1\ndate fixture\n' + ''.join(
    f'file {md5(root / p)} /{p}\n' for p in ['system/bin/hmgapid', 'system/bin/lpatch', 'system/bin/app_process',
                                             'system/lib/libhmgapi_hook.so', 'system/framework/hmgapi-hook.jar']))
put(f'{D}/installed.txt', installed, 0o600)
personal = {
    f'{D}/settings/creta-auto-vent.json': '{"driver":true,"passenger":false,"level":2}',
    f'{D}/settings/hmgapi.json': '{"updates": false}',
    f'{D}/mods/working/mod.json': '{"id":"working"}',
    f'{D}/state/keep.txt': 'state',
}
for k, v in personal.items():
    put(k, v, 0o600)
put(f'{D}/hook/enable', '')
put(f'{D}/hook/starts', '3')
T = 'data/creta-base-upgrade-1.0.2.1'
put(f'{T}/state', 'complete\n')
put(f'{T}/READY', '')

before = {str(p.relative_to(root)): md5(p) for p in root.rglob('*') if p.is_file()}

# ---- the installed HMG-API app: the fork's, as on the car ----
pmstate = tmp / 'pm-signer'
os.environ['PMSTATE'] = str(pmstate)
old_apk = tmp / 'old.apk'
old_apk.write_bytes(base['HmgApi.apk'])
new_apk = a.upstream / 'HmgApi.apk'
pm = lambda *x: subprocess.run([str(mock / 'pm'), *map(str, x)], capture_output=True, text=True).stdout.strip()
pm('install', '-r', old_apk)
check("control: without prep the official app is refused over the fork's", 'INCONSISTENT_CERTIFICATES' in pm('install', '-r', new_apk))
old_signer = pmstate.read_text()

# ---- prep (ours): repair lines out of the boot scripts ----
penv = dict(os.environ, ROOT=str(root), CRETA_TEST='1', CRETA_TEST_PM='1', PATH=f'{mock}:/usr/bin:/bin:/usr/sbin:/sbin')
qb_before = (root / 'system/etc/qb_runtime.sh').read_bytes()
rp = subprocess.run(['/bin/sh', str(a.prep)], env=penv, capture_output=True, text=True)
check('prep exits 0', rp.returncode == 0, rp.stdout + rp.stderr)
for n in ['install-recovery.sh', 'qb_runtime.sh']:
    t = (root / 'system/etc' / n).read_text()
    check(f'prep: {n} has no repair lines', REPAIR not in t)
    check(f'prep: {n} kept its HMG-API block', t.count('# HMGAPI_HOOK begin') == 1)
check('prep: qb_runtime.sh is the captured file minus only the repair lines',
      (root / 'system/etc/qb_runtime.sh').read_bytes() == qb_before.replace(REPAIR.encode(), b''))
check('prep: old HMG-API app removed', not pmstate.exists())
check('prep: repair folder archived', not (root / T).exists() and (root / 'data/creta-migrate-110/repair-archive/state').is_file())
rp2 = subprocess.run(['/bin/sh', str(a.prep)], env=penv, capture_output=True, text=True)
check('prep: second run refused, nothing changed', rp2.returncode != 0)

# ---- official 1.1.0 install over it ----
payload = tmp / 'payload'
shutil.copytree(a.upstream, payload)
env = dict(os.environ, ROOT=str(root), CAPCHECK='0', HMGAPI_TEST_ANDROID='1', HMGAPI_FROM_NEMESIS='1', PATH=f'{mock}:/usr/bin:/bin:/usr/sbin:/sbin')
r = subprocess.run(['/bin/sh', str(payload / 'install.sh'), str(payload)], env=env, capture_output=True, text=True)
(tmp / 'install.out').write_text(r.stdout + r.stderr)
check('install exits 0', r.returncode == 0, (r.stdout + r.stderr)[-600:])
out = r.stdout
check('taken as an update of an HMG-API wrapper', "HMG-API's wrapper is in place" in out, out[-400:])
check('official HMG-API app installed', 'installed the HMG-API app' in out and pmstate.exists() and pmstate.read_text() != old_signer, out[-400:])
check('no app install left waiting', not (root / 'data/hmgapi/public/HmgApi.apk').exists())
check('no firmware-reset path', 'firmware update replaced' not in out)

inst = (root / f'{D}/installed.txt').read_text()
check('installed.txt says 1.1.0', inst.startswith('version 1.1.0'), inst[:80])
check('app_process is the 1.1.0 wrapper', md5(root / 'system/bin/app_process') == md5(payload / 'app_process'))
check('stock copy unchanged', md5(root / 'system/bin/app_process.hmgapi-stock') == md5(stock_ap))
check('app_process backup unchanged', md5(root / f'{D}/stock/system/bin/app_process') == md5(stock_ap))
for f, src in [('system/bin/hmgapid', 'hmgapid'), ('system/bin/lpatch', 'lpatch'),
               ('system/lib/libhmgapi_hook.so', 'libhmgapi_hook.so'), ('system/framework/hmgapi-hook.jar', 'hmgapi-hook.jar')]:
    check(f'{f} is 1.1.0', md5(root / f) == md5(payload / src))
check('official map for SU2IFL.IND 260430 present', (root / f'{D}/maps/hyundai/su2ifl/ind/260430/car.json').is_file())
check('old diesel map replaced (as expected)', not (root / f'{D}/maps/hyundai/creta-diesel').exists())
for k, v in personal.items():
    check(f'kept {k.split("/", 2)[2]}', (root / k).is_file() and (root / k).read_text() == v)
for n in ['install-recovery.sh', 'qb_runtime.sh']:
    t = (root / 'system/etc' / n).read_text()
    check(f'{n}: one HMG-API block', t.count('# HMGAPI_HOOK begin') == 1, t)
    check(f'{n}: no repair lines', REPAIR not in t)
check('hooks on at next restart', (root / f'{D}/hook/enable').exists() and (root / f'{D}/hook/starts').read_text().strip() == '0')
check('boot backups kept', md5(root / f'{D}/stock/system/etc/qb_runtime.sh') == md5(stock_qb))

# ---- map (ours) ----
mp = tmp / 'mappkg'
with zipfile.ZipFile(a.mappkg) as z: z.extractall(mp)
rm_ = subprocess.run(['/bin/sh', str(mp / 'map.sh'), str(mp)], env=penv, capture_output=True, text=True)
check('map exits 0', rm_.returncode == 0, rm_.stdout + rm_.stderr)
md = root / f'{D}/maps/hyundai/su2ifl/ind/260430'
check('map: full map in place', all(md5(md / f.name) == md5(f) for f in (mp / 'map').glob('*.json')) and len(list(md.glob('*.json'))) == 12)
check('map: released map kept', (root / 'data/creta-migrate-110/map-released/car.json').is_file())
check('map: no leftovers', not (md.parent / '260430.creta-new').exists() and not (md.parent / '260430.creta-old').exists())

# ---- official uninstall afterwards: stock back ----
shutil.copy2(root / f'{D}/uninstall.sh', tmp / 'uninstall.sh')
r2 = subprocess.run(['/bin/sh', str(root / f'{D}/uninstall.sh')], env=env, capture_output=True, text=True, cwd=root / D)
(tmp / 'uninstall.out').write_text(r2.stdout + r2.stderr)
check('uninstall exits 0', r2.returncode == 0, (r2.stdout + r2.stderr)[-600:])
check('app_process back to stock', md5(root / 'system/bin/app_process') == md5(stock_ap))
for f in ['system/bin/hmgapid', 'system/bin/lpatch', 'system/lib/libhmgapi_hook.so', 'system/framework/hmgapi-hook.jar',
          'system/bin/app_process.hmgapi-stock']:
    check(f'{f} removed', not (root / f).exists())
qb_now = (root / 'system/etc/qb_runtime.sh').read_text()
check('qb_runtime.sh: HMG-API block gone', '# HMGAPI_HOOK' not in qb_now)
check('qb_runtime.sh: byte-identical to stock after official uninstall', (root / 'system/etc/qb_runtime.sh').read_bytes() == stock_qb.read_bytes())
check('install-recovery.sh: byte-identical to its backup after official uninstall', (root / 'system/etc/install-recovery.sh').read_text() == nem_ir)

if a.keep:
    if a.keep.exists():
        shutil.rmtree(a.keep)
    shutil.copytree(tmp, a.keep, symlinks=True)
shutil.rmtree(tmp)
failed = [n for n, ok, _ in results if not ok]
print(f'\n{len(results) - len(failed)}/{len(results)} PASS')
sys.exit(1 if failed else 0)
