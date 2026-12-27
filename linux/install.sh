#!/bin/sh
# Debian 12 / systemd. Run from a trusted checkout.
set -eu
test "$(id -u)" = 0 || { echo "请使用 sudo 运行"; exit 1; }
cd "$(dirname "$0")/.."
for cmd in python3.11 systemctl useradd; do command -v "$cmd" >/dev/null; done
if ! id nestask >/dev/null 2>&1; then
    useradd --system --user-group --home-dir /var/lib/nestask --shell /usr/sbin/nologin nestask
elif [ "$(getent passwd nestask | cut -d: -f6)" != /var/lib/nestask ] || [ "$(id -u nestask)" = 0 ]; then
    echo "系统已有同名账户，请先检查账户用途"
    exit 1
fi
install -d -m 700 -o nestask -g nestask /var/lib/nestask /srv/nestask
install -d -m 755 /opt/nestask
release=$(mktemp -d /opt/nestask/release.XXXXXXXX)
chmod 755 "$release"
install -d "$release/linux" "$release/fnos/app/server/assets"
install -m 644 linux/run.py "$release/linux/"
install -m 644 fnos/app/server/*.py fnos/app/server/index.html fnos/app/server/LICENSE* fnos/app/server/APACHE* "$release/fnos/app/server/"
install -m 644 fnos/app/server/assets/*.js fnos/app/server/assets/LICENSE* "$release/fnos/app/server/assets/"
python3.11 -m venv "$release/venv"
"$release/venv/bin/python" -m pip install --only-binary=:all: -r requirements.txt
if [ ! -e /etc/nestask.env ]; then
    printf '%s\n' 'NEST_HOST=127.0.0.1' 'NEST_PORT=18762' 'NEST_ROOT=/srv/nestask' > /etc/nestask.env
fi
cat > /etc/systemd/system/nestask.service <<'UNIT'
[Unit]
Description=NesTask
After=network.target

[Service]
User=nestask
Group=nestask
UMask=0077
WorkingDirectory=/var/lib/nestask
Environment=NEST_DATA=/var/lib/nestask HOME=/var/lib/nestask
EnvironmentFile=/etc/nestask.env
ExecStart=/opt/nestask/current/venv/bin/python -B /opt/nestask/current/linux/run.py serve
NoNewPrivileges=true
Restart=on-failure
RestartSec=5

[Install]
WantedBy=multi-user.target
UNIT
ln -s "$release" "$release.next"
mv -Tf "$release.next" /opt/nestask/current
systemctl daemon-reload
systemctl enable nestask.service
systemctl restart nestask.service
echo "栖信已启动，连接码位于 /var/lib/nestask/login-code.txt"
