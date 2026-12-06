#!/bin/sh

PO2JSON="../node_modules/gettext.js/bin/po2json"

# The catalogue is a script that base.html loads before the client bundle, so translations are
# there before any module code runs.
for lang in */; do
mkdir -p ../static/lang/"$lang"/LC_MESSAGES
out=../static/lang/"$lang"LC_MESSAGES/client
node --no-deprecation "$PO2JSON" "$lang"/LC_MESSAGES/client.po "$out".json -p
{ printf 'window.PYCHESS_I18N = '; cat "$out".json; printf ';\n'; } > "$out".js
rm "$out".json
done
