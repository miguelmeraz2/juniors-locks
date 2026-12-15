#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
if [ "$(uname)" != Darwin ]; then echo 'macOS only'; exit 1; fi
python3 - "$PWD" "${1:-install}" <<'PY'
import pathlib,plistlib,subprocess,sys,os
root=pathlib.Path(sys.argv[1]);action=sys.argv[2];label='local.edgeanalytics.v18.refresh';domain='gui/'+str(os.getuid());p=pathlib.Path.home()/'Library'/'LaunchAgents'/(label+'.plist');p.parent.mkdir(parents=True,exist_ok=True)
if action not in ('install','remove'): raise SystemExit('Use install or remove')
subprocess.run(['/bin/launchctl','bootout',domain+'/'+label],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
if action=='remove': p.unlink(missing_ok=True);print('Schedule removed');raise SystemExit(0)
state=pathlib.Path.home()/'Library'/'Application Support'/'Edge Analytics'/'v18';state.mkdir(parents=True,exist_ok=True,mode=0o700)
if not (root/'.venv/bin/python').exists(): raise SystemExit('Run refresh_all.command manually first')
with p.open('wb') as f: plistlib.dump(dict(Label=label,ProgramArguments=[str(root/'.venv/bin/python'),str(root/'model/refresh_all.py')],WorkingDirectory=str(root),StartCalendarInterval=dict(Hour=7,Minute=0),StandardOutPath=str(state/'scheduled.log'),StandardErrorPath=str(state/'scheduled-error.log')),f)
subprocess.run(['/bin/launchctl','bootstrap',domain,str(p)],check=True);print('Daily refresh registered for 7 AM local time (logged-in Mac).')
PY
