# Omnis host firewall

`apply.sh` is a reviewed plan for the VM's host firewall. It is **not applied automatically**; the default run is a dry run that only prints the commands and files it would write.

| Port | Who may connect | Why |
| --- | --- | --- |
| 80/tcp | anyone | Let's Encrypt HTTP-01 renewal and redirect to HTTPS |
| 443/tcp | anyone | Admin portal and `/matrix/push/` for remote-site terminals (nginx) |
| 22/tcp | `192.168.0.0/21` only | SSH from the office LAN |
| 8090/tcp | `192.168.0.0/21` only | Office terminals posting directly to the device listener |
| everything else | nobody | default deny incoming |

There are no VPN users. To add another trusted range later, set `OFFICE_NETWORKS` (space-separated) in the script or the environment, e.g. `OFFICE_NETWORKS="192.168.0.0/21 10.8.0.0/24"`. Only private IPv4 networks are accepted. Keep `OMNIS_LAN_NETWORKS` in Omnis consistent with it.

## Docker caveat

Published Docker ports (`MATRIX_BIND_IP:8090`) are DNATed in `PREROUTING` and then traverse the `FORWARD` chain, so **ufw rules do not apply to them**. The script therefore also installs:

- `/usr/local/sbin/omnis-docker-user`: creates chain `OMNIS-DEVICE` (RETURN for the office networks, DROP otherwise) and inserts a single jump at the top of `DOCKER-USER` for DNATed flows whose original destination port is 8090. Re-running it rebuilds the chain; the jump is added only once.
- `omnis-docker-user.service`: a oneshot systemd unit that runs it after `docker.service` at boot. Docker does not flush `DOCKER-USER`.

nginx on the host reaches 8090 through `OUTPUT`, not `FORWARD`, so `/matrix/push/` over 443 is unaffected. Port 8080 is published on 127.0.0.1 only.

The rules assume Docker's default iptables firewall backend. If Docker is switched to the nftables backend, or the host moves to firewalld, rewrite this part. The iptables rules were syntax-checked and re-run twice (idempotent) in a throwaway container. They have not been applied on this VM.

## Usage

```bash
bash deploy/firewall/apply.sh                 # dry run: review everything printed
sudo bash deploy/firewall/apply.sh --apply    # apply (from a LAN SSH session, VM console open)
sudo bash deploy/firewall/apply.sh --status
```

Before `--apply`: make sure your SSH session comes from `192.168.0.0/21` (the script adds the SSH rule before enabling ufw) and keep the hypervisor console open. SSH configuration is not modified.

After applying, check:
- A terminal on `192.168.5.x` still logs in (the Terminals page shows **Online**).
- `curl -sk https://omnis.parason.com/healthz` works from the VM, and the portal loads from an office PC.
- From outside the office, `nc -vz <public IP> 8090` and `nc -vz <public IP> 22` fail. Port 8090 is normally not forwarded by the edge firewall anyway.

## Rollback

```bash
sudo bash deploy/firewall/apply.sh --rollback-dry-run   # show
sudo bash deploy/firewall/apply.sh --rollback           # do
```

Rollback disables and removes the systemd unit and helper, deletes the `DOCKER-USER` jump and the `OMNIS-DEVICE` chain, and runs `ufw disable`. ufw's rules are kept, so `sudo ufw enable` restores them. `sudo ufw reset` deletes them.

Manual fallback from the VM console: `sudo ufw disable; sudo iptables -D DOCKER-USER 1` (only if `sudo iptables -S DOCKER-USER` shows the OMNIS-DEVICE jump first).
