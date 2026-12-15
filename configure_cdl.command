#!/bin/bash
# v0.21.4: store the contact Liquipedia asks API users to put in their User-Agent
# (an email address or a URL where they can reach you). Kept outside the website folder.
# Usage: bash configure_cdl.command            (asks for it)
#        bash configure_cdl.command you@mail   (no prompt)
set -euo pipefail
if [ $# -ge 1 ]; then
  contact="$1"
else
  read -r -p 'Contact for Liquipedia User-Agent (your real email or URL): ' contact </dev/tty
fi
CDL_NEW_CONTACT="$contact" python3 -c '
import os,pathlib,tempfile,sys
c=os.environ["CDL_NEW_CONTACT"].strip()
host=c.rsplit("@",1)[-1].lower() if "@" in c else c.lower()
if not c or any(ch.isspace() or ch in "()" for ch in c): sys.exit("Empty or invalid contact; no changes made")
if any(d in host for d in ("example.com","example.org","example.net")): sys.exit("That is the placeholder address; enter your real email or URL. No changes made")
p=pathlib.Path.home()/"Library"/"Application Support"/"Edge Analytics"/"v18";p.mkdir(parents=True,exist_ok=True,mode=0o700);os.chmod(p,0o700)
with tempfile.NamedTemporaryFile(dir=p,delete=False,mode="w") as f: f.write(c);tmp=f.name
os.chmod(tmp,0o600);os.replace(tmp,p/"cdl_contact.txt")
print("Saved to",p/"cdl_contact.txt","(permissions 600). It is sent only to liquipedia.net, in the User-Agent header.")
'
