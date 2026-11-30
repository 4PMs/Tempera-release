#!/bin/sh
set -eu
root=/opt/tempera-gateway-controller
if [ "$(id -u)" -ne 0 ]; then
  echo "rollback.sh must run as root" >&2
  exit 1
fi
if [ ! -L "$root/previous" ]; then
  echo "no previous release" >&2
  exit 2
fi
current=$(readlink -f "$root/current")
previous=$(readlink -f "$root/previous")
ln -sfn "$previous" "$root/current"
ln -sfn "$current" "$root/previous"
systemctl restart tempera-gateway-controller.service
systemctl --no-pager --full status tempera-gateway-controller.service


