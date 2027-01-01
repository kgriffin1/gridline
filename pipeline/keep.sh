#!/bin/bash
# Moves what record.py saved in $RECORD_DIR to the private repository. Needs the ODDS_TOKEN secret: a token that can write to gridline-odds and nothing else. Prints counts and sizes only.
# Files are first moved to an outbox, so more can be recorded while these are packed and sent. Whatever can't be sent stays there for the next try.
set -u; R=kgriffin1/gridline-odds; [ -n "${RECORD_DIR:-}" ] || exit 0; OUT="$RECORD_DIR.out"; mkdir -p "$OUT"
[ -d "$RECORD_DIR" ] && ( cd "$RECORD_DIR" && find . -type f -printf '%P\n' | while read -r f; do mkdir -p "$OUT/$(dirname "$f")"; mv "$f" "$OUT/$f"; done )
exec 9>"$RECORD_DIR.lock"; flock 9                                                                 # one at a time
find "$OUT" -name '*.jsonl' -exec xz -T0 -6 -f {} \;
n=$(find "$OUT" -name '*.xz' | wc -l); [ "$n" -gt 0 ] || exit 0
[ -n "${ODDS_TOKEN:-}" ] || { echo "::notice::PropLine's data isn't being saved: add the ODDS_TOKEN secret."; exit 0; }
read -r p mb < <(curl -s -m 20 -H "Authorization: Bearer $ODDS_TOKEN" https://api.github.com/repos/$R | python3 -c "import json,sys; d=json.load(sys.stdin); print(d.get('private'), d.get('size',0)//1024)" 2>/dev/null)
[ "${p:-}" = True ] || { echo "::warning::Not saved: $R can't be read with ODDS_TOKEN, or it isn't private."; exit 0; }
T=$(mktemp -d); U="https://x-access-token:$ODDS_TOKEN@github.com/$R.git"
for try in 1 2 3; do
  rm -rf "$T"; git clone -q --depth 1 --filter=blob:none --no-checkout "$U" "$T" 2>/dev/null && ( cd "$T" && git read-tree HEAD && mkdir -p data && cp -r "$OUT"/. data/ && ( cd "$OUT" && find . -name '*.xz' -printf 'data/%P\n' ) | xargs git add -- \
    && { git diff --cached --quiet || git -c user.name="github-actions[bot]" -c user.email="41898282+github-actions[bot]@users.noreply.github.com" commit -qm "PropLine $(date -u +%FT%RZ)"; } && git push -q 2>/dev/null ) \
    && { echo "Saved $n files, $(du -sk "$OUT" | cut -f1) KB; the repository held ${mb:-?} MB before"; rm -rf "${OUT:?}"/* "$T"; [ "${mb:-0}" -lt 4000 ] || echo "::warning::$R holds $mb MB. GitHub advises staying under 5 GB: start a new private repository."; exit 0; }
  sleep 5
done
echo "::warning::PropLine's data couldn't be saved this time; it will be tried again."
