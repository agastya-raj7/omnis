#!/usr/bin/env bash
# Monthly dependency check, run by omnis-audit-deps.timer. Report only: never upgrades anything.
# Saves the report under /var/log/omnis/ and emails it to every active Omnis Owner.
set -uo pipefail
cd /home/it/omnis
# Installed root-owned as /usr/local/sbin/omnis-audit-deps-monthly + /usr/local/sbin/omnis-audit-deps, so the
# root timer never executes a script that an ordinary login could have edited.
audit=/usr/local/sbin/omnis-audit-deps; [ -x "$audit" ] || audit=scripts/audit-deps.sh
mkdir -p /var/log/omnis
log="/var/log/omnis/audit-deps-$(date +%Y-%m).log"
{ echo "Omnis dependency check — $(date -u '+%Y-%m-%d %H:%M UTC') on $(hostname)"; echo; OMNIS_DIR=/home/it/omnis bash "$audit"; } > "$log" 2>&1
status=$?
report=$(grep -v -e '^WARNING:pip_audit' -e 'pip-compile' -e 'Unable to find image' -e 'Pulling from' -e '^Digest:' -e '^Status: Downloaded' "$log")
outdated=$(printf '%s\n' "$report" | awk '/^== Libraries/{f=1;next} /^== Known/{f=0} f && NF && !/^Package|^---/' | wc -l)
if printf '%s\n' "$report" | grep -q "^No known vulnerabilities"; then vulns="no known vulnerabilities"; subject_state="OK";
elif [ $status -ne 0 ] && ! printf '%s\n' "$report" | grep -q "known vulnerabilit"; then vulns="CHECK FAILED"; subject_state="check failed";
else vulns="VULNERABILITIES FOUND"; subject_state="action needed"; fi
headline="Monthly library check: $vulns, $outdated outdated"
printf '%s\n' "$report" | docker compose exec -T app python -m attendance.cli notify-owners \
  --subject "monthly library check — $subject_state" --headline "$headline" >> "$log" 2>&1
echo "$headline"
find /var/log/omnis -name 'audit-deps-*.log' -mtime +400 -delete
