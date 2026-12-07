#!/bin/sh
# Builds fred-3.0_<version>_arm64.deb of the FrED 3.0 GUI with the twin, as the SoP "Rebuilding Executable and
# Packaging Deb": the PyInstaller executable (dist/FrED_3.0), then dpkg-buildpackage with debian/. Run it on the
# Raspberry Pi (Raspberry Pi OS / Debian Trixie, arm64, Python 3.13) or in the same container as
# .github/workflows/fred3-deb.yml. The .deb is written next to apps/fred3 (apps/).
#
#     sh apps/fred3/packaging/build_deb.sh            version of debian/changelog
#     sh apps/fred3/packaging/build_deb.sh 3.0-2      adds that version on top of debian/changelog first
#
# Needs: python3 python3-venv python3-dev build-essential debhelper dpkg-dev binutils (apt), and the Qt runtime
# libraries PyInstaller has to find (libgl1 libegl1 libxkbcommon0 libglib2.0-0 libfontconfig1 libdbus-1-3).
set -e
cd "$(dirname "$0")/.."
VERSION="$1"
if [ -n "$VERSION" ] && ! head -n 1 debian/changelog | grep -q "($VERSION)"; then
    {
        printf 'fred-3.0 (%s) unstable; urgency=medium\n\n  * FrED 3.0 GUI with the digital twin built in (apps/fred3).\n\n' "$VERSION"
        printf ' -- FrED digital twin <noreply@localhost>  %s\n\n' "$(date -R)"
        cat debian/changelog
    } > debian/changelog.new
    mv debian/changelog.new debian/changelog
fi
PY=.venv-build/bin/python
[ -x "$PY" ] || python3 -m venv .venv-build
"$PY" -m pip install --quiet --upgrade pip
"$PY" -m pip install --quiet -r packaging/requirements-freeze.txt
rm -rf build dist
"$PY" -m PyInstaller --noconfirm --clean EducationalFrED.spec
dpkg-buildpackage -us -uc -b
ls -l ../fred-3.0_*.deb
