#!/usr/bin/env bash
set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"

LOCAL_BIN="$HOME/.local/bin"
TARGET_CLI="$LOCAL_BIN/ascend"

echo "============================================================"
echo " ASCEND OPERATIONAL TERMINAL :: INSTALL CLI / TUI GLOBALLY"
echo "============================================================"

mkdir -p "$LOCAL_BIN"

# Create global wrapper script pointing to repo microlith
cat <<EOF > "$TARGET_CLI"
#!/usr/bin/env bash
exec uv run --directory "$REPO_ROOT" ascend "\$@"
EOF

chmod +x "$TARGET_CLI"

echo "[+] Ascend CLI launcher installed at: $TARGET_CLI"

# Check if ~/.local/bin is in PATH
if [[ ":$PATH:" != *":$LOCAL_BIN:"* ]]; then
    echo "[*] Adding $LOCAL_BIN to PATH in shell profile..."
    SHELL_PROFILE="$HOME/.bashrc"
    if [ -n "$ZSH_VERSION" ] || [ -f "$HOME/.zshrc" ]; then
        SHELL_PROFILE="$HOME/.zshrc"
    fi

    if ! grep -q 'export PATH="$HOME/.local/bin:$PATH"' "$SHELL_PROFILE" 2>/dev/null; then
        echo '' >> "$SHELL_PROFILE"
        echo '# Ascend Personal Operations CLI' >> "$SHELL_PROFILE"
        echo 'export PATH="$HOME/.local/bin:$PATH"' >> "$SHELL_PROFILE"
        echo "[+] Added PATH export to $SHELL_PROFILE"
    fi
fi

# Verify global invocation from scratch directory
echo "[*] Verifying global invocation..."
(
    cd /tmp
    "$TARGET_CLI" --help > /dev/null
)

echo "============================================================"
echo " ASCEND CLI / TUI SUCCESSFULLY INSTALLED GLOBALLY!"
echo "============================================================"
echo "  Executable: $TARGET_CLI"
echo ""
echo "You can now invoke 'ascend' from any terminal directory:"
echo "  ascend tui           # Launch green-glass TUI operational surface"
echo "  ascend task list     # List pending and completed tasks"
echo "  ascend note list     # List indexed vault Markdown notes"
echo "  ascend calendar list # View schedule agenda"
echo "  ascend files index   # Catalog local filesystem artifacts"
echo "  ascend sync status   # Inspect Google Drive & Syncthing adapters"
echo "  ascend ingest list   # View Docling & FFmpeg ingestion jobs"
echo "============================================================"
