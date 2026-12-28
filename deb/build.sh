#!/bin/bash
# Build the package: bash deb/build.sh [FOLDER]    writes allswell_VERSION_all.deb there (default: dist). Needs dpkg-deb
set -euo pipefail
cd "$(dirname "$0")/.."
OUT=${1:-dist}
VERSION=$(python3 allswell --version | cut -d' ' -f2)
ROOT=$(mktemp -d); trap 'rm -rf "$ROOT"' EXIT
LIB=$ROOT/usr/lib/allswell
umask 022; chmod 755 "$ROOT"

install -d "$LIB/static" "$ROOT/DEBIAN" "$ROOT/usr/bin" "$ROOT/usr/lib/systemd/system" "$ROOT/usr/share/doc/allswell"
install -m 755 allswell "$LIB/allswell.py"
install -m 644 static/* "$LIB/static/"
install -m 644 allswell.conf.example allswell-alerts.conf.example "$LIB/"      # not in doc, which small images leave out
ln -s ../lib/allswell/allswell.py "$ROOT/usr/bin/allswell"
sed 's|/usr/local/lib/allswell|/usr/lib/allswell|' allswell.service > "$ROOT/usr/lib/systemd/system/allswell.service"
install -m 644 LICENSE "$ROOT/usr/share/doc/allswell/copyright"
install -m 755 deb/postinst deb/prerm deb/postrm "$ROOT/DEBIAN/"
(cd "$ROOT" && find usr -type f -exec md5sum {} + > DEBIAN/md5sums)
cat > "$ROOT/DEBIAN/control" <<X
Package: allswell
Version: $VERSION
Architecture: all
Maintainer: $(sed -n 's/^Copyright (c) [0-9]* //p' LICENSE) <ifrutella@users.noreply.github.com>
Installed-Size: $(du -sk "$ROOT/usr" | cut -f1)
Depends: python3 (>= 3.9), curl, systemd
Section: admin
Priority: optional
Homepage: https://github.com/ifrutella/allswell
Description: light monitor for a Raspberry Pi or a small Linux server at home
 One page of charts (CPU, temperature, memory, disks, network), and a message
 to Telegram, ntfy or a command of your own when something breaks and when it
 works again. One Python process, standard library only, about 15 MB of memory.
X
mkdir -p "$OUT"
# xz: dpkg of Debian 11 and 12 cannot read the zstd that Ubuntu's dpkg-deb writes by default
dpkg-deb -Zxz --root-owner-group --build "$ROOT" "$OUT/allswell_${VERSION}_all.deb"
