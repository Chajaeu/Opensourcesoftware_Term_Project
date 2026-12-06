#!/bin/bash
# Keep this launcher in the project folder. Double-click from Finder.
cd "$(dirname "$0")" || exit 1
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin:$PATH"
# Avoid launching a second server if this exact project is already running.
if command -v curl >/dev/null && curl -fsS --max-time 2 http://127.0.0.1:8765/api/health >/dev/null 2>&1; then
    if command -v python3 >/dev/null && python3 -c 'import json,urllib.request,pathlib,sys; d=json.load(urllib.request.urlopen("http://127.0.0.1:8765/api/health",timeout=2)); sys.exit(0 if d.get("app")=="StudyOptimizer" and d.get("root")==str(pathlib.Path.cwd().resolve()) else 1)' 2>/dev/null; then
        /usr/bin/open http://127.0.0.1:8765
        exit 0
    fi
fi
fail() { printf '\n%s\n' "$1"; printf 'Press Enter to close...'; read -r _; exit 1; }
if [ ! -x .venv/bin/python ]; then
    command -v python3 >/dev/null || fail 'Python 3.10+ is required. Install it from python.org and retry.'
    python3 -c 'import sys; sys.exit(sys.version_info < (3,10))' || fail 'Python 3.10+ is required.'
    python3 -m venv .venv || fail 'Could not create the virtual environment.'
fi
# Only install packages if missing or incompatible. First run needs internet.
if ! .venv/bin/python -c 'from importlib.metadata import version; assert 5<=int(version("pypdf").split(".")[0])<7; assert (3,4)<=tuple(map(int,version("networkx").split(".")[:2]))<(4,0)' 2>/dev/null; then
    .venv/bin/python -m pip install -r requirements.txt || fail 'Dependency installation failed. Check your internet connection.'
fi
printf '\nStudyOptimizer — http://127.0.0.1:8765\nClose the server with Control+C in this window.\n\n'
.venv/bin/python app.py || fail 'Server could not start. If port 8765 is in use, stop the previous server and retry.'
