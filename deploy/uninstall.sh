#!/bin/bash
# Stop the bot and remove the launchd agent. Leaves the project and database.
LABEL="com.quizbot.telegram"
AGENT="$HOME/Library/LaunchAgents/$LABEL.plist"
launchctl unload "$AGENT" 2>/dev/null && echo "stopped"
rm -f "$AGENT" && echo "removed $AGENT"
echo "Project files and quizbot.sqlite3 were left untouched."
