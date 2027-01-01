#!/bin/bash
# Moves what record.py saved in $RECORD_DIR to the private repository. Needs the ODDS_TOKEN secret: a token that can write to gridline-odds and nothing else. Prints counts and sizes only.
set -u; R=kgriffin1/gridline-odds
[ -d "${RECORD_DIR:-}" ] && [ -n "$(ls -A "$RECORD_DIR")" ] || exit 0
[ -n "${ODDS_TOKEN:-}" ] || { echo "::notice::PropLine's data isn't being saved: add the ODDS_TOKEN secret."; exit 0; }
p=$(curl -s -m 20 -H "Authorization: Bearer $ODDS_TOKEN" https://api.github.com/repos/$R | python3 -c "import json,sys; print(json.load(sys.stdin).get('private'))" 2>/dev/null)
[ "$p" = True ] || { echo "::warning::Not saved: $R can't be read with ODDS_TOKEN, or it isn't private."; exit 0; }
T=$(mktemp -d); U="https://x-access-token:$ODDS_TOKEN@github.com/$R.git"
for try in 1 2 3; do
  rm -rf "$T"; git clone -q --depth 1 --filter=blob:none --no-checkout "$U" "$T" 2>/dev/null && ( cd "$T" && git read-tree HEAD && mkdir -p data && cp -r "$RECORD_DIR"/. data/ && ( cd "$RECORD_DIR" && find . -name '*.gz' -printf 'data/%P\n' ) | xargs git add -- \
    && { git diff --cached --quiet || git -c user.name="github-actions[bot]" -c user.email="41898282+github-actions[bot]@users.noreply.github.com" commit -qm "PropLine $(date -u +%FT%RZ)"; } && git push -q 2>/dev/null ) \
    && { echo "Saved $(find "$RECORD_DIR" -name '*.gz' | wc -l) files, $(du -sk "$RECORD_DIR" | cut -f1) KB"; rm -rf "${RECORD_DIR:?}"/*; rm -rf "$T"; exit 0; }
  sleep 5
done
echo "::warning::PropLine's data couldn't be saved this time; it will be tried again."
