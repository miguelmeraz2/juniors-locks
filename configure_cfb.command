#!/bin/bash
set -euo pipefail
python3 - <<'PY'
import getpass,os,pathlib,tempfile
p=pathlib.Path.home()/'Library'/'Application Support'/'Edge Analytics'/'v18';p.mkdir(parents=True,exist_ok=True,mode=0o700);os.chmod(p,0o700)
k=getpass.getpass('CFBD API key (hidden): ').strip()
if not k: raise SystemExit('Empty key; no changes made')
with tempfile.NamedTemporaryFile(dir=p,delete=False,mode='w') as f: f.write(k);tmp=f.name
os.chmod(tmp,0o600);os.replace(tmp,p/'cfbd.key');print('Key saved locally outside website files (permissions 600).')
PY
