#!/bin/bash
# Is the bot alive, and what has it been doing?
LABEL="com.quizbot.telegram"
APP="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

line=$(launchctl list | awk -v l="$LABEL" '$3==l {print}')
if [ -z "$line" ]; then
    echo "❌ not loaded — run $APP/deploy/install.sh"
    exit 1
fi
pid=$(echo "$line" | awk '{print $1}')
code=$(echo "$line" | awk '{print $2}')
if [ "$pid" = "-" ]; then
    echo "⚠️  loaded but not running (last exit code $code)"
else
    echo "✅ running — pid $pid"
    ps -p "$pid" -o pid=,etime=,%cpu=,rss= | awk '{printf "   uptime %s   cpu %s%%   memory %.0f MB\n", $2, $3, $4/1024}'
fi
echo
echo "--- last 15 log lines ---"
tail -n 15 "$APP/logs/bot.log" 2>/dev/null || echo "(no log yet)"
if [ -s "$APP/logs/launchd.err" ]; then
    echo
    echo "--- launchd stderr (last 10) ---"
    tail -n 10 "$APP/logs/launchd.err"
fi
