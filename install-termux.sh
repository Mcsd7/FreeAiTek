#!/data/data/com.termux/files/usr/bin/bash
set -eu
ROOT="$(cd "$(dirname "$0")" && pwd)"
[ -n "${PREFIX:-}" ] || { echo 'Execute no Termux.' >&2; exit 1; }
DEST="$PREFIX/bin/fta"
if [ -e "$DEST" ] || [ -L "$DEST" ]; then
  echo "Já existe: $DEST" >&2
  exit 1
fi
cat > "$DEST" <<EOF2
#!/data/data/com.termux/files/usr/bin/bash
exec python "$ROOT/fta" "\$@"
EOF2
chmod 700 "$DEST"
echo "Comando instalado: fta (aponta para $ROOT)"
