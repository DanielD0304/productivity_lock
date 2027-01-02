#!/bin/bash
# Installs or updates the AI news on the Pi. Run from a copy of the repository: sudo bash pi/einrichten.sh /path/to/claude
# It starts nothing that costs Claude usage: the timer is enabled by hand after the first good run (see README.md).
set -euo pipefail
cd "$(dirname "$0")/.."
[ "$(id -u)" = 0 ] || { echo "Bitte mit sudo starten"; exit 1; }
claude_source=${1:-}
[ -n "$claude_source" ] || [ -x /opt/ki-news/claude ] || { echo "Pfad zum Programm claude fehlt"; exit 1; }

id ki-news >/dev/null 2>&1 || useradd --system --home-dir /var/lib/ki-news/home --shell /usr/sbin/nologin ki-news
install -d -m 755 /opt/ki-news/app /opt/ki-news/pi /var/lib/ki-news
install -d -m 755 -o ki-news -g ki-news /var/lib/ki-news/news
install -d -m 700 -o ki-news -g ki-news /var/lib/ki-news/home
install -d -m 755 /etc/ki-news
install -m 644 app/__init__.py app/news.py /opt/ki-news/app/
install -m 644 pi/__init__.py pi/news_job.py pi/news_server.py /opt/ki-news/pi/
if [ -n "$claude_source" ]; then
  install -m 755 "$(readlink -f "$claude_source")" /opt/ki-news/claude
fi
# The token is typed in by hand later; an update never touches it.
[ -e /etc/ki-news/zugang.env ] || install -m 600 /dev/null /etc/ki-news/zugang.env
install -m 644 pi/ki-news.service pi/ki-news.timer pi/ki-news-server.service /etc/systemd/system/
systemctl daemon-reload
systemctl enable ki-news-server.service
systemctl restart ki-news-server.service
echo "Fertig. Weiter mit Schritt 2 in pi/README.md"
