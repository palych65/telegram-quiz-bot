#!/bin/bash
# Install the bot as a launchd user agent: starts at boot, restarts on crash.
# No sudo needed. A user agent starts when you log in; turn on automatic login
# if the Mac should bring the bot back unattended after a reboot or power cut.
set -euo pipefail

LABEL="com.quizbot.telegram"
DEST="$HOME/Library/QuizBot"
AGENT_DIR="$HOME/Library/LaunchAgents"
AGENT="$AGENT_DIR/$LABEL.plist"
SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

say() { printf '\n\033[1m%s\033[0m\n' "$*"; }

# --- 1. move off Desktop/Documents/Downloads --------------------------------
# macOS guards those folders with TCC. A background agent gets permission
# denied there and dies silently, so the project has to live elsewhere.
if [[ "$SRC" == "$HOME/Desktop/"* || "$SRC" == "$HOME/Documents/"* || "$SRC" == "$HOME/Downloads/"* ]]; then
    say "Relocating out of a macOS-protected folder"
    echo "  from: $SRC"
    echo "  to  : $DEST"
    echo "  (background agents cannot read ~/Desktop — the bot would fail at boot)"
    mkdir -p "$DEST"
    rsync -a --delete \
          --exclude '.venv/' --exclude '__pycache__/' --exclude '*.pyc' \
          "$SRC/" "$DEST/"
    say "Rebuilding the virtual environment at the new location"
    rm -rf "$DEST/.venv"
    python3 -m venv "$DEST/.venv"
    "$DEST/.venv/bin/pip" install -q --upgrade pip
    "$DEST/.venv/bin/pip" install -q -r "$DEST/requirements.txt"
    # leave a Desktop shortcut so the project is still easy to find
    if [ ! -L "$SRC" ]; then
        rm -rf "$SRC"
        ln -s "$DEST" "$SRC"
        echo "  left a shortcut at $SRC"
    fi
    APP="$DEST"
else
    APP="$SRC"
fi

chmod +x "$APP/deploy/run.sh"
mkdir -p "$APP/logs" "$AGENT_DIR"

# --- 2. refuse to start without a real token --------------------------------
if ! "$APP/.venv/bin/python" - <<'PY'
import sys
sys.path.insert(0, ".")
from bot.config import BOT_TOKEN
sys.exit(0 if BOT_TOKEN and not BOT_TOKEN.startswith("123456789:") else 1)
PY
then
    echo
    echo "❌ No usable BOT_TOKEN in $APP/.env"
    echo "   Add it, then run this script again."
    exit 1
fi

# --- 3. write the agent -----------------------------------------------------
say "Writing $AGENT"
cat > "$AGENT" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN"
  "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>              <string>$LABEL</string>
    <key>ProgramArguments</key>
    <array>
        <string>$APP/deploy/run.sh</string>
    </array>
    <key>WorkingDirectory</key>   <string>$APP</string>

    <!-- start at login (with automatic login on, effectively at boot) -->
    <key>RunAtLoad</key>          <true/>
    <!-- and bring it straight back if it ever exits -->
    <key>KeepAlive</key>          <true/>
    <key>ThrottleInterval</key>   <integer>30</integer>

    <key>StandardOutPath</key>    <string>$APP/logs/launchd.out</string>
    <key>StandardErrorPath</key>  <string>$APP/logs/launchd.err</string>
    <key>ProcessType</key>        <string>Background</string>
    <key>EnvironmentVariables</key>
    <dict>
        <key>PYTHONUNBUFFERED</key> <string>1</string>
        <key>LANG</key>             <string>en_GB.UTF-8</string>
    </dict>
</dict>
</plist>
PLIST
plutil -lint "$AGENT" > /dev/null

# --- 4. (re)start -----------------------------------------------------------
say "Starting the service"
launchctl unload "$AGENT" 2>/dev/null || true
launchctl load -w "$AGENT"
sleep 4

if launchctl list | grep -q "$LABEL"; then
    printf '\n\033[32m✅ installed and running\033[0m\n'
    launchctl list | awk -v l="$LABEL" '$3==l {print "   pid="$1"  last exit="$2}'
    echo "   project : $APP"
    echo "   logs    : $APP/logs/bot.log"
    echo
    echo "   status  : $APP/deploy/status.sh"
    echo "   stop    : launchctl unload $AGENT"
    echo "   remove  : $APP/deploy/uninstall.sh"
else
    echo "❌ did not start — check $APP/logs/launchd.err"
    exit 1
fi
