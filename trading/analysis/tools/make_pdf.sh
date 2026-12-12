#!/bin/sh
# 사용: sh analysis/tools/make_pdf.sh <report.md> "<꼬리말>"  → 같은 폴더에 .html, .pdf 생성
set -e
MD="$1"; FOOT="$2"; DIR=$(dirname "$MD"); BASE=$(basename "$MD" .md); T=$(dirname "$0")
python3 - "$MD" "$DIR/.tmp.md" <<'PY'
import re,sys
s=open(sys.argv[1]).read()
s=re.sub(r'([^\n|])\n(\|)',r'\1\n\n\2',s)               # 표 앞 빈 줄
s=re.sub(r'\*\*(.+?)\*\*',r'<strong>\1</strong>',s)       # 한글 옆 굵게
open(sys.argv[2],'w').write(s)
PY
pandoc "$DIR/.tmp.md" -f markdown -t html5 -s --metadata title="$BASE" -c "$(realpath $T/style.css)" -o "$DIR/$BASE.html" \
  -V header-includes='<style>header#title-block-header{display:none}</style>'
rm -f "$DIR/.tmp.md"
node "$T/pdf.js" "$DIR/$BASE.html" "$DIR/$BASE.pdf" "$FOOT"
echo "$DIR/$BASE.pdf"
