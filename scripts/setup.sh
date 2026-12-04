#!/bin/bash
# CourseSync setup for macOS: guide step 2 in one command (M12, D80), the twin of setup.ps1. Safe to run again.
# NOT YET TESTED ON A MAC: if it stops, report the reason code and what it printed (guide section 10).
#
#   bash scripts/setup.sh          (add --yes to install Poppler and LibreOffice without asking)
#
# 1. Python: creates the private environment .venv (needs Python 3.12+: python3.14, python3.13, python3.12 or python3).
# 2. Installs the program's one package (requirements.txt).
# 3. Checks this computer and folder (setup-check): folder, Python, Chrome, Git, Poppler, LibreOffice.
# 4. If Poppler or LibreOffice is missing, offers to install it with Homebrew (asks first; --yes skips the question).
# 5. Runs the automated tests.
# It never installs Python, Git, Chrome or Homebrew, and never touches config/ or your data (the tests use their own
# folders in data/). Every stop prints a reason code and its fix, explained in docs/GETTING_STARTED.md section 11.
# Written for the bash 3.2 that every Mac has.

YES=0
[ "$1" = "--yes" ] && YES=1
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT" || exit 1
VENV_PY="$ROOT/.venv/bin/python"
export PYTHONUTF8=1

stop_setup() {
    echo ""
    echo "Setup stopped: $1"
    echo "Fix: $2"
    echo "(Every code is explained in docs/GETTING_STARTED.md, section 11.)"
    exit 1
}

show_step() {
    echo ""
    echo "== $1"
}

# setup-check's answer, kept in CHECK (JSON); `field <python expression on d>` reads from it.
get_check() {
    CHECK="$("$VENV_PY" scripts/coursesync.py setup-check)" || stop_setup "setup_check_failed" "Report it with support-info (section 10)"
    field 'd["ok"]' >/dev/null 2>&1 || stop_setup "setup_check_failed" "Report it with support-info (section 10)"
}

field() {
    printf '%s' "$CHECK" | "$VENV_PY" -c "import json, sys; d = json.load(sys.stdin); r = $1; print('\n'.join(r) if isinstance(r, list) else r)"
}

# 1. Python and the private environment
show_step "1/5 Python environment (.venv)"
if [ -x "$VENV_PY" ]; then
    "$VENV_PY" -c "import pip" 2>/dev/null || stop_setup "venv_failed" "The .venv folder is broken (its Python may have been removed): delete the .venv folder and run setup again"
    echo "ok    .venv is already there"
else
    CHOSEN=""
    for candidate in python3.15 python3.14 python3.13 python3.12 python3; do
        if command -v "$candidate" >/dev/null 2>&1 && \
           "$candidate" -c "import sys; sys.exit(0 if sys.version_info >= (3, 12) else 1)" 2>/dev/null; then
            CHOSEN="$candidate"; break
        fi
    done
    if [ -z "$CHOSEN" ]; then
        # Apple's /usr/bin/python3 without the command line tools is only a stub that cannot run: not installed
        if command -v python3 >/dev/null 2>&1 && python3 -c "import sys" >/dev/null 2>&1; then
            stop_setup "python_too_old" "Install Python 3.12 or newer (brew install python@3.13, or from https://www.python.org/downloads/macos/), open a new Terminal window, and run setup again"
        fi
        stop_setup "python_not_found" "Python is not installed (macOS's own python3 needs Apple's command line tools first). Install Python 3.12 or newer (brew install python@3.13, or from https://www.python.org/downloads/macos/), open a new Terminal window, and run setup again"
    fi
    "$CHOSEN" -m venv .venv
    if [ $? -ne 0 ] || [ ! -x "$VENV_PY" ]; then
        stop_setup "venv_failed" "Delete the .venv folder if there is one, and run setup again; if it stops again, report it"
    fi
    echo "made  .venv ($CHOSEN)"
fi

# 2. The program's package
show_step "2/5 Installing the program's package"
"$VENV_PY" -m pip install --disable-pip-version-check --quiet -r requirements.txt || stop_setup "pip_install_failed" "Check your internet connection and run setup again"
echo "ok    package installed"

# 3. Is this computer and folder ready?
show_step "3/5 Checking this computer and folder"
get_check
NOTES="$(field '["note  " + w["reason_code"] + ": " + w["fix"] for w in d["warnings"]]')"
[ -n "$NOTES" ] && echo "$NOTES"
OTHER="$(field '[p["reason_code"] for p in d["problems"] if p["reason_code"] != "tool_missing"]')"
if [ -n "$OTHER" ]; then
    field '["stop  " + p["reason_code"] + ": " + p["fix"] for p in d["problems"] if p["reason_code"] != "tool_missing"]'
    stop_setup "$(field '[p for p in d["problems"] if p["reason_code"] != "tool_missing"][0]["reason_code"]')" \
               "$(field '[p for p in d["problems"] if p["reason_code"] != "tool_missing"][0]["fix"]')"
fi
echo "ok    folder, Python and Chrome"

# 4. Poppler and LibreOffice
show_step "4/5 Poppler and LibreOffice"
COUNT="$(field 'len(d["missing_tools"])')"
if [ "$COUNT" != "0" ]; then
    BREW="$(command -v brew 2>/dev/null)"
    for candidate in /opt/homebrew/bin/brew /usr/local/bin/brew; do   # just installed: maybe not on PATH yet
        [ -z "$BREW" ] && [ -x "$candidate" ] && BREW="$candidate"
    done
    if [ -z "$BREW" ]; then
        stop_setup "brew_not_found" "Install Homebrew from https://brew.sh (then open a new Terminal window), or install Poppler and LibreOffice by hand and set COURSESYNC_PDFINFO, COURSESYNC_PDFTOPPM, COURSESYNC_PDFTOTEXT and COURSESYNC_SOFFICE (guide step 2)"
    fi
    i=0
    while [ "$i" -lt "$COUNT" ]; do
        PACKAGE="$(field "d['missing_tools'][$i]['package']")"
        ARGS="$(field "d['missing_tools'][$i]['brew_args']")"
        ANSWER="n"
        if [ "$YES" = "1" ]; then
            ANSWER="y"
        elif [ -t 0 ]; then   # no person at the keyboard: never take silence as a yes
            printf "Install %s with Homebrew now? [Y/n] " "$PACKAGE"
            read -r ANSWER || ANSWER="n"
            ANSWER="$(printf "%s" "$ANSWER" | tr -d " 	" | tr "[:upper:]" "[:lower:]")"
            [ -z "$ANSWER" ] && ANSWER="y"
        fi
        case "$ANSWER" in
            y|yes) ;;
            *) stop_setup "tool_missing" "brew install $ARGS , then run setup again" ;;
        esac
        # shellcheck disable=SC2086   # ARGS is "poppler" or "--cask libreoffice": two words on purpose
        "$BREW" install $ARGS || echo "      brew ended with an error; checking again"
        i=$((i + 1))
    done
    get_check
fi
if [ "$(field 'd["ok"]')" != "True" ]; then   # also a COURSESYNC_... variable that points to a missing file
    field '["stop  " + p["reason_code"] + ": " + p["fix"] for p in d["problems"]]'
    stop_setup "$(field 'd["problems"][0]["reason_code"]')" "$(field 'd["problems"][0]["fix"]') (if a tool was just installed: open a new Terminal window and run setup again)"
fi
echo "ok    Poppler and LibreOffice found"

# 5. The automated tests (about one minute)
show_step "5/5 Running the automated tests (about one minute)"
OUT="$("$VENV_PY" scripts/validate_m2.py 2>&1)"
CODE=$?
SUMMARY="$(printf '%s\n' "$OUT" | grep '^{"tests":' | head -n 1)"
FOLDER="$(printf '%s\n' "$OUT" | grep 'm2-validation' | head -n 1)"
[ -n "$SUMMARY" ] && echo "      $(printf '%s' "$SUMMARY" | cut -c1-114)"
[ "$CODE" -ne 0 ] && stop_setup "tests_failed" "Report it with support-info (section 10); the details are in $FOLDER/unittest.txt"
printf '%s' "$SUMMARY" | grep -q '"tests": [1-9]' || stop_setup "tests_failed" "No tests were found or run; report it with support-info (section 10)"
echo "ok    all tests passed"

echo ""
echo "CourseSync is set up."
echo "Next: $(field 'd["next"]')"
exit 0
