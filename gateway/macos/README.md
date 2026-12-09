# macOS setup — Omnis gateway pilot

The ZIP contains the same Python relay as Windows, with macOS-specific launchers. Python 3.12+ is required. Use the Python distribution matching your Mac (Apple silicon or Intel); no native application binaries are included. Native macOS execution, firewall permissions and physical ARGO/VPN behavior have not yet been verified.

## Install

1. Extract `omnis-gateway.zip` to a permanent folder, such as `~/Applications/OmnisGateway`. Work from a fresh extracted folder on each computer. Do not copy an installed `.venv` from Windows or another Mac.
2. Install Python 3.12+ from python.org or your organization's approved software distribution. If using the python.org installer, complete its **Install Certificates.command** step in `/Applications/Python 3.x/`. See [Python's macOS installation instructions](https://docs.python.org/3/using/mac.html). Do not disable TLS verification if a certificate check fails.
3. Double-click **Install.command**. It creates `.venv`, installs the pinned dependencies and creates `gateway.json` only if that file does not exist. Existing configuration is preserved.
4. Edit `gateway.json` as plain text using the addresses described in README.md. Do not change it to rich text or add passwords. The example addresses must be checked against your LAN and VPN routes before use.
5. Connect the organization's approved macOS VPN client/profile and confirm you can open the Omnis portal. The package does not install a VPN client and does not assume the Windows Sophos client/profile runs on macOS.
6. Double-click **Check.command**. It must report that private Omnis HTTPS is reachable and the certificate verified.
7. Double-click **Start.command** and keep the Terminal window open. Stop with Ctrl+C. No macOS LaunchAgent or background service is installed.

If Finder did not preserve executable permissions, use Terminal in the extracted folder:

```sh
bash Install.command
bash Check.command
bash Start.command
```

Run those one at a time; edit the configuration and connect VPN before Check/Start. Alternatively, set executable permissions on these three files with `chmod u+x Install.command Check.command Start.command`. Follow your organization's normal review/approval policy if macOS or endpoint management blocks scripts; do not disable Gatekeeper or strip quarantine attributes to bypass it.

## Local connection and permissions

Prefer Wi-Fi for broadband plus a dedicated Ethernet/USB Ethernet link to ARGO. Keep the terminal powered independently. A possible private link is Mac Ethernet 192.168.50.1/24 and ARGO 192.168.50.2/24, but only if this subnet is unused and does not overlap VPN routes. Leave the dedicated Mac Ethernet router/default gateway and DNS blank. The utility does not enable Internet Sharing or bridge network interfaces.

macOS firewall settings are under **System Settings → Network → Firewall → Options**. IT may need to allow incoming connections for the Python interpreter running the gateway; endpoint management can impose further restrictions. The gateway additionally binds only the configured local IP and rejects any peer except the configured ARGO IP. This application check is not a packet-filter rule. For a per-source-IP OS firewall rule, ask IT to apply its managed policy; this package does not modify `pf` or disable the firewall. See [Apple's firewall instructions](https://support.apple.com/en-gb/guide/mac-help/mh34041/mac).

If macOS requests Local Network permission for Terminal/Python while using the local terminal, approve it under your organization's policy. Verify that the approved VPN policy permits local ARGO access while connected. Keep the Mac awake and powered during synchronization; closing the lid or losing VPN may interrupt the link. No power-management setting is changed automatically.


## Automatic local addressing (APIPA / self-assigned IPv4)

`listen_ip` is the **actual laptop IP on the Ethernet/local connection to ARGO**. It is not the Omnis server IP or the VPN IP. The example 192.168.50.1 is only a suggested static setup; it does not assign that address to the laptop.

Static addressing is optional. The relay accepts usable APIPA/self-assigned addresses from 169.254.1.0 through 169.254.254.255 for both `listen_ip` and `device_ip`. Both must be distinct addresses on the same physical link with mask 255.255.0.0. Windows may assign APIPA when Ethernet is set to automatic addressing and no DHCP server answers. macOS can show this as a self-assigned IPv4 address. The terminal must also have a compatible address; ARGO's automatic APIPA support has not been verified. If it remains at 192.168.5.80, a laptop with only a 169.254 address will not reach it in this setup.

Read the actual Ethernet IPv4 address using Windows `ipconfig` or macOS Network → Ethernet details. Read the terminal's actual IP on its network screen. Put those values into gateway.json. For example ONLY:

```json
{
  "listen_ip": "169.254.25.10",
  "device_ip": "169.254.25.20",
  "server_ip": "192.168.0.195",
  "server_name": "omnis.parason.com",
  "listen_port": 8090
}
```

Leave the dedicated laptop Ethernet default gateway/DNS unset; use Wi-Fi plus the VPN for Omnis. Set ARGO's Third Party server address to the laptop's **actual** APIPA address, port 8090, directory matrix/push, retaining its PUSH credentials. The upstream still dials private Omnis over verified HTTPS; link-local traffic itself is not routed through the VPN.

The utility does not assign IPs, provide DHCP, discover the terminal or automatically track address changes. If either local IP changes, update gateway.json and the terminal server destination as needed, review/update the source-scoped Windows firewall rule, and restart the gateway. Static or reserved IPs remain useful for unattended reliability, but are not required for an APIPA pilot. This package update does not reconfigure the live terminal.

References: [Microsoft automatic TCP/IP addressing](https://learn.microsoft.com/en-us/troubleshoot/windows-server/networking/how-to-use-automatic-tcpip-addressing-without-a-dh) and [RFC 3927 IPv4 link-local addressing](https://www.rfc-editor.org/rfc/rfc3927.html).

## Switch and test

Follow the shared cutover and outage-test steps in README.md only after Check.command succeeds and ARGO can reach the Mac. Keep the same PUSH credentials. Use HTTPS / VPN policy in Omnis, and the Mac's local IP/port 8090 as ARGO's Third Party destination. Test normal punches, VPN disconnection/reconnection, utility restart and sleep/wake. Check that queued punches arrive once after reconnect.

This release is a source-based pilot, not a signed/notarized `.app`. Native macOS/Windows and physical terminal acceptance tests remain pending. The existing terminal connection is not changed by downloading or installing this package.
