#!/bin/bash
# Stop the bot and remove the launchd agent. Leaves the project and database.
LABEL="com.lituk.bot"
AGENT="$HOME/Library/LaunchAgents/$LABEL.plist"
launchctl unload "$AGENT" 2>/dev/null && echo "stopped"
rm -f "$AGENT" && echo "removed $AGENT"
echo "Project files and lituk.sqlite3 were left untouched."
