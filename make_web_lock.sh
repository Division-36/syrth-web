#!/bin/bash
cd /mnt/d/Axioms/Syrth/syrth-web || exit 1
export PATH="$HOME/.local/bin:$PATH"
pip-compile --generate-hashes --strip-extras \
  --output-file=requirements-web.lock requirements-web.in > /tmp/weblock.log 2>&1
echo "rc=$?"
tail -5 /tmp/weblock.log
grep -E '^[a-zA-Z]' requirements-web.lock | head
