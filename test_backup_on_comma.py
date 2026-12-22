#!/usr/bin/env python3
"""Simulates a wiped comma, on the comma itself but in a temporary folder, and checks that a full backup brings every car back.
The real profiles and settings aren't touched. Usage: python3 test_backup_on_comma.py <comma address> <backup file>"""
import base64, os, subprocess, sys
from pathlib import Path
import comma_backup as cb

TEST = r'''
import sys,shutil,subprocess,json,os
sys.path.insert(0,'/data/openpilot')
from pathlib import Path
import openpilot.frogpilot.common.vehicle_profiles as vp
from openpilot.common.params import Params
from cereal import car
B=Path('/data/zz_wipe_test'); keys=vp.get_settings_keys(); live=Params(); vp.REBOOT_FILE=Path('/dev/shm/zz_reboot')
def everything():
    import tarfile
    with tarfile.open('/data/zz_backup.tgz') as t:
        return [json.loads(t.extractfile(m).read())['name'] for m in t if m.name.endswith('/profile.json')]
ALL=everything(); assert len(ALL)>1,'needs a backup with two cars'
def restore():
    r=subprocess.run([sys.executable,'-B','/data/zz_restore.py'],stdin=open('/data/zz_backup.tgz','rb'),stderr=subprocess.PIPE); assert r.returncode==0,r.stderr
def car_of(f):
    with car.CarParams.from_bytes((f/'calibration/CarParamsPersistent').read_bytes()) as c: return c.carVin,c.carFingerprint
def same(P,f):
    bad=[p.name for p in (f/'settings').iterdir() if p.name in keys and (P.get(p.name) or b'')!=p.read_bytes()]
    bad+=[p.name for p in (f/'calibration').iterdir() if (P.get(p.name) or b'')!=p.read_bytes()]
    return bad
for first in ALL:
  for started in (False,True):
    shutil.rmtree(B,ignore_errors=True); B.mkdir(); root=B/'vehicle_profiles'
    if not started: restore()
    ref=B/'ref'; 
    import tarfile
    with tarfile.open('/data/zz_backup.tgz') as t: t.extractall(ref,filter='data')
    prof={json.loads((f/'profile.json').read_text())['name']:f for f in vp._saved_profiles(ref/'vehicle_profiles')}
    a=next(f for n,f in prof.items() if first in n); b=next(f for n,f in prof.items() if first not in n)
    (B/'p').mkdir(); P=Params(str(B/'p'))
    if started:   # wiped device was already started once with plain settings, then restored
        P.put('NoUploads',b'0'); vp.switch_vehicle_profile(P,*car_of(a),root=root,settings_keys=keys); restore()
    r1=vp.switch_vehicle_profile(P,*car_of(a),root=root,settings_keys=keys); d1=same(P,a)
    r2=vp.switch_vehicle_profile(P,*car_of(b),root=root,settings_keys=keys); d2=same(P,b)
    r3=vp.switch_vehicle_profile(P,*car_of(a),root=root,settings_keys=keys); d3=same(P,a)
    print('wiped, first start in',first,'already started' if started else 'fresh','| loads',r1,r2,r3,'| differences',d1,d2,d3)
    assert r1 and r2 and r3 and not (d1 or d2 or d3)
shutil.rmtree(B); Path('/dev/shm/zz_reboot').unlink(missing_ok=True)
print('PASS')
'''

def ssh(command, data=b""):
  options = os.environ.get("COMMA_SSH_OPTIONS", "").split()
  return subprocess.run(["ssh", *options, f"comma@{sys.argv[1]}", command], input=data).returncode

restore = ("import sys\nsys.path.insert(0, '/data/openpilot')\nfrom pathlib import Path\nimport openpilot.frogpilot.common.vehicle_profiles as v\n"
           "v.PROFILES_PATH = Path('/data/zz_wipe_test/vehicle_profiles')\nACTION = 'restore'\n" + cb.DEVICE)
if ssh('[ "$(cat /data/params/d/IsOnroad)" = 0 ]'): sys.exit("turn the car off first")
ssh("cat > /data/zz_backup.tgz", Path(sys.argv[2]).expanduser().read_bytes())
ssh("cat > /data/zz_restore.py", restore.encode())
code = ssh(f"cd /data/openpilot; PYTHONPATH=. {cb.PYTHON} -B - 2>/dev/null; r=$?; rm -rf /data/zz_wipe_test /data/zz_backup.tgz /data/zz_restore.py; exit $r", TEST.encode())
sys.exit(code)
