#!/bin/sh
set -e

PO2JSON="../node_modules/gettext.js/bin/po2json"

# The catalogue is a script that base.html loads before the client bundle, so translations are
# there before any module code runs.
for lang in */; do
mkdir -p ../static/lang/"$lang"/LC_MESSAGES
po="$lang"LC_MESSAGES/client.po
out=../static/lang/"$lang"LC_MESSAGES/client
# A bad run must not replace a good catalogue: po2json writes {} and exits 0 when it cannot read.
[ -f "$po" ] || { echo "po2json.sh: $po is missing" >&2; exit 1; }
node --no-deprecation "$PO2JSON" "$po" "$out".tmp.json -p
if ! node -e 'process.exit("" in require(process.argv[1]) ? 0 : 1)' "$(realpath "$out".tmp.json)"; then
    rm -f "$out".tmp.json
    echo "po2json.sh: $po gave no catalogue header" >&2
    exit 1
fi
{ printf 'window.PYCHESS_I18N = '; cat "$out".tmp.json; printf ';\n'; } > "$out".js
rm "$out".tmp.json
done
