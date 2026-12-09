# Omnis Windows gateway — pilot

ARGO → laptop Ethernet/local network → this utility → Sophos VPN → private Omnis HTTPS.

This is an application relay, not a Windows router. It uses the existing Sophos connection and never reads VPN credentials. No Internet Connection Sharing, network bridge, inbound broadband forwarding or public Omnis DNS record is required. Sophos must permit the laptop to access the server on TCP 443 and must permit the terminal's local connection. The gateway dials the fixed private server IP and checks the certificate for omnis.parason.com, so public DNS cannot redirect its upstream traffic.

## Prerequisites

- Windows laptop with Python 3.12+ and the Python launcher installed from python.org or your approved software distribution. Gateway was tested on Linux/Python 3.12; Windows execution/firewall behavior and physical ARGO through Sophos still need the pilot test below.
- Sophos VPN connected; the Omnis portal already opens from this laptop.
- Stable, distinct laptop/terminal IP addresses on a reachable local subnet. Avoid overlap with any VPN route, especially Omnis's 192.168.0.0/24.
- ARGO independently powered. A normal laptop Ethernet port does not supply PoE; use the proper power supply or PoE injector.

Recommended: laptop Wi-Fi for broadband, dedicated Ethernet to ARGO. Example ONLY: laptop Ethernet 192.168.50.1/24, ARGO 192.168.50.2/24. Use this range only after checking it is unused and not routed through Sophos. Leave the laptop Ethernet default gateway and DNS blank; broadband/VPN uses Wi-Fi. Do not change the working terminal's network until this cabling/address plan is ready. Both devices may instead use the same existing LAN if it allows peer communication; then enter their actual reserved addresses.

## Install and check

1. Extract the ZIP into a permanent folder, e.g. `C:\OmnisGateway`.
2. Run `Install.cmd` as the HR Windows user. It creates a local virtual environment and installs pinned FastAPI/Uvicorn dependencies. It does not modify VPN/network settings or Windows execution policy. Corporate application-control policies still apply.
3. Edit `gateway.json`:
   - `listen_ip`: laptop's terminal-facing IP, never 0.0.0.0 and not the VPN IP.
   - `device_ip`: ARGO's IP on that local link.
   - `server_ip`: private Omnis IP, currently 192.168.0.195.
   - `server_name`: omnis.parason.com (certificate verification name).
   - `listen_port`: 8090.
   No passwords belong in this file.
4. Connect Sophos VPN and run `Check.cmd`. It must say private Omnis HTTPS is reachable and the certificate verified. It does not change terminal records or prove device authentication. If it fails, check private-IP routing/443 permissions, certificate trust and clock; do not disable certificate checking.
5. IT should run `Allow-Terminal.ps1` in an Administrator PowerShell under the organization's normal script policy, or create the equivalent Windows Firewall rule manually. It permits only configured device IP → configured laptop IP TCP 8090 for this virtual environment's python.exe. It does not disable the firewall. Do not accept an unrestricted Python firewall exception. If a corporate rule blocks local LAN while VPN is connected, IT must adjust that policy.
6. Run `Start.cmd` as the normal HR user and keep the window open. Check for a bind error if the configured laptop IP is not present. For this pilot there is no installed Windows service or automatic startup.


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

## Switch one terminal to the laptop

First record the terminal's current settings for rollback. Do not reset it or clear its logs.

- In Omnis → Offline users → select the terminal → Connection policy, select **HTTPS / VPN** and apply. Its internal API value remains `internet`; it means HTTPS plus per-device credentials with changing source IPs, not public exposure. The server will see the laptop's VPN address or the Sophos-translated address, rather than ARGO's LAN address.
- On ARGO's Third Party server settings: hostname/IP = the laptop's `listen_ip`, port = 8090, directory = `matrix/push`, HTTP encryption off for this local link. Keep the existing independent PUSH username/password exactly as configured; do not substitute web-administrator or Omnis administrator credentials.
- The local link uses HTTP; put it on the dedicated wired connection. The laptop-to-Omnis connection uses verified HTTPS over Sophos VPN.
- Wait for Omnis's terminal Last contact to update. Console status 200 only proves an HTTP response; configuration success still requires Omnis's actual job acknowledgement.

Do not switch the current device until the laptop utility is ready. If switching fails, restore the previous terminal server/network settings and previous Omnis connection policy. This package does not automatically alter any production terminal or server policy.

## Pilot acceptance test

1. With VPN connected, verify terminal contact and one known-user punch in Omnis. Confirm the stored terminal ID and time.
2. Disconnect Sophos VPN while leaving ARGO and the gateway running. Private Omnis must become unreachable; the gateway returns 503 and must not emit a local success acknowledgement. Make two or three punches on the terminal.
3. Reconnect Sophos VPN. Wait for ARGO to retry; verify the buffered punches arrive once. A lost response after a database commit must not create a duplicate on retry.
4. Stop/restart the utility and repeat. Test Windows sleep/wake separately; the laptop is not a continuously available gateway while asleep, shut down, disconnected, or the VPN session has expired.
5. Verify an online user-sync operation and its actual device ACK through the gateway. Offline face enrolment still requires an already-created terminal user; this utility does not add new-user creation to the touchscreen.
6. Confirm a second LAN computer cannot access the listener and Omnis is unreachable from outside approved private/VPN networks. Check firewall policy on the server/Sophos; this utility does not close an existing public exposure.

## Data and failure handling

Only GET/POST for the seven documented Matrix PUSH actions is forwarded to one fixed server. Source-IP restriction complements, but does not replace, the server's credential and serial/type checks. Incoming proxy/Host headers are not trusted. Payloads pass in bounded memory; no local database, biometric files or credential cache is created. Console logs contain action/status only. The gateway never retries a command, follows an upstream redirect, or acknowledges an event independently. If the server's reply is lost, the terminal's existing retry/recovery behavior applies. Hardware reset/sequence-rollover recovery remains unverified.

To stop, press Ctrl+C in the gateway window. To remove its firewall exception, IT can run `Stop-Access.ps1`. Do not uninstall until the terminal has another working server path. Automatic service startup and a packaged/signed EXE can follow Windows pilot verification; this distribution requires Python.
