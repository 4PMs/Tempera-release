#!/bin/sh
# copy finished p6 cases into the working copy as raw/ and score with the unchanged analysis.py
A=/c/Users/info/Documents/Tempera-release/tests/artifacts/external-owasp-benchmarkjava-20261203
cd "$(dirname "$0")" && rm -rf raw && mkdir raw && for d in "$A"/raw-p6/*/; do [ -f "$d/case.json" ] && cp -r "$d" raw/; done
python -I analysis.py
