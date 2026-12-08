#!/bin/sh
set -eu
for f in /secret-init/*.sql; do
  [ -f "$f" ] || continue
  mariadb --protocol=socket --user=root --password="$(cat /run/secrets/mysql/mysql_root_password)" --database="$MYSQL_DATABASE" < "$f"
done
