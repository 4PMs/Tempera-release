#!/bin/sh
set -eu

if [ "$(id -u)" -ne 0 ]; then
  echo "install.sh must run as root" >&2
  exit 1
fi
if [ "$#" -ne 1 ]; then
  echo "usage: $0 /path/to/tempera_gateway_controller-*.whl" >&2
  exit 2
fi

wheel=$1
root=/opt/tempera-gateway-controller
release="$root/releases/$(date -u +%Y%m%dT%H%M%SZ)"
id tempera-gateway-controller >/dev/null 2>&1 || \
  useradd --system --home /var/lib/tempera-gateway-controller --shell /usr/sbin/nologin tempera-gateway-controller
getent group tempera-gateway-logs >/dev/null || groupadd --system tempera-gateway-logs
getent group wireshark >/dev/null || {
  echo "wireshark group is required; install/configure dumpcap first" >&2
  exit 3
}
getent group evidence >/dev/null || {
  echo "evidence group is required; install tempera-gateway first" >&2
  exit 4
}
[ -d /evidence/tempera/runs ] || {
  echo "/evidence/tempera/runs is required; install tempera-gateway first" >&2
  exit 5
}
[ -x /usr/local/bin/caddy ] || {
  echo "/usr/local/bin/caddy is required" >&2
  exit 6
}
/usr/local/bin/caddy list-modules | grep -qx 'http.handlers.waf' || {
  echo "Caddy http.handlers.waf module is required" >&2
  exit 7
}
id caddy >/dev/null 2>&1 || \
  useradd --system --home /var/lib/caddy --shell /usr/sbin/nologin caddy
install -d -m 0755 "$root/releases" /etc/tempera-gateway-controller /etc/caddy
install -d -m 0750 -o tempera-gateway-controller -g tempera-gateway-controller \
  /var/lib/tempera-gateway-controller
install -d -m 0750 -o caddy -g caddy /var/lib/caddy
install -d -m 2750 -o caddy -g tempera-gateway-logs /var/log/caddy
usermod -a -G evidence,tempera-gateway-logs,wireshark tempera-gateway-controller
python3 -m venv "$release/venv"
"$release/venv/bin/pip" install "$wheel"
install -m 0644 deploy/tempera-gateway-controller.service /etc/systemd/system/
install -m 0644 deploy/caddy.service /etc/systemd/system/caddy.service
if [ -f /etc/caddy/Caddyfile ]; then
  cp -a /etc/caddy/Caddyfile "/etc/caddy/Caddyfile.before-tempera-$(date -u +%Y%m%dT%H%M%SZ)"
fi
install -m 0644 deploy/Caddyfile /etc/caddy/Caddyfile
touch /var/log/caddy/access.json /var/log/caddy/coraza-audit.json
chown caddy:tempera-gateway-logs /var/log/caddy/access.json /var/log/caddy/coraza-audit.json
chmod 0640 /var/log/caddy/access.json /var/log/caddy/coraza-audit.json
for port in 8080 8082 8084 8086; do
  touch "/var/log/caddy/coraza-audit-$port.json"
  chown caddy:tempera-gateway-logs "/var/log/caddy/coraza-audit-$port.json"
  chmod 0640 "/var/log/caddy/coraza-audit-$port.json"
done
runuser -u caddy -- /usr/local/bin/caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile
if [ -L "$root/current" ]; then
  ln -sfn "$(readlink -f "$root/current")" "$root/previous"
fi
ln -sfn "$release" "$root/current"
if [ ! -e /etc/tempera-gateway-controller/controller.yaml ]; then
  install -m 0640 -o root -g tempera-gateway-controller config/controller.example.yaml \
    /etc/tempera-gateway-controller/controller.yaml
fi
systemctl daemon-reload
echo "Installed $release. Review config and permissions before starting the service."


