# Omnis web portal — 27 October 2026

The user requested the portal at **https://omnis.parason.com**, installation of Nginx, and independent control of certificate issuance. Installed Ubuntu's Nginx package (1.28.3, package 1.28.3-2ubuntu1.12) using the [Ubuntu installation instructions](https://ubuntu.com/server/docs/how-to/web-services/install-nginx/). The user subsequently supplied an already issued Let's Encrypt certificate; no Certbot installation or certificate issuance was performed by this agent.

## Active configuration

- Enabled site: `/etc/nginx/sites-enabled/omnis.parason.com`, linked to `/etc/nginx/sites-available/omnis.parason.com`.
- Source configuration: [deploy/nginx/omnis.parason.com.conf](../deploy/nginx/omnis.parason.com.conf).
- Nginx enabled at boot and currently active; listens on IPv4/IPv6 ports 80 and 443.
- HTTP redirects to the canonical HTTPS domain with status 308. HTTP ACME challenge requests remain available from `/var/www/letsencrypt`.
- HTTPS proxies to the existing loopback application at `127.0.0.1:8080`, with HTTP/2 and TLS 1.2/1.3 configured according to the [Nginx HTTPS documentation](https://nginx.org/en/docs/http/configuring_https_servers.html).
- Certificate: `/etc/letsencrypt/live/omnis.parason.com/fullchain.pem`; private key referenced at the user-provided path, never displayed or copied into the project.
- Public certificate SAN is `omnis.parason.com`, issued by Let's Encrypt YE2, valid from 2026-10-27 12:26:04 UTC through 2027-01-25 12:26:03 UTC.
- Access logs omit query strings and authorization headers. Dot-file paths and `/matrix/` routes return 404 at this portal. The real device connection remains separate on `192.168.0.195:8090`.
- Previous HTTP-only site configuration is preserved at `/etc/nginx/sites-available/omnis.parason.com.pre-https`.

User-managed certificate renewal must reload Nginx after replacing the certificate, for example `sudo nginx -t && sudo systemctl reload nginx`. Certificate renewal scheduling/issuance remains with the user. Preserve any subsequent Certbot changes to the active site; do not blindly overwrite it from an older template.

## Verification

`nginx -t` passed. Using a local hostname/DNS override (not bypassing TLS verification), checked:

- HTTPS dashboard returns 200; certificate trust/hostname validation succeeds.
- HTTP redirects to `https://omnis.parason.com/` with 308.
- HTTP ACME webroot serves a temporary verification file; the file was removed after testing.
- Unauthenticated employee API returns 401.
- Public Matrix protocol and `.env` paths return 404.
- Chromium, with normal certificate validation, followed HTTP to HTTPS, loaded the portal, authenticated with the existing administrator token, displayed employee/terminal data and logged out. No uncaught JavaScript errors. Screenshot: [nginx-https-portal.png](verification/nginx-https-portal.png).

No application code, user profiles, device configuration or database schema was changed by this web publication task. Existing bearer authentication is retained. User registration/profile setup will be performed by the user.

## External availability

Initially the VM resolver returned no address. At the final check, internal DNS resolved `omnis.parason.com` to `192.168.0.195` (no hosts-file override), and normal hostname HTTPS returned 200 with certificate validation passing. Google's public DNS-over-HTTPS still returned NXDOMAIN for A and AAAA. The domain now works from this VM using internal DNS; public Internet reachability remains unverified.

For public access, configure an A record for `omnis.parason.com` to the incoming public IP and route/forward TCP 80 and 443 to this VM, `192.168.0.195`. For LAN-only access, internal DNS can instead resolve the name directly to `192.168.0.195`. No AAAA record should be advertised without working inbound IPv6 routing. DNS and router configuration were not changed; external availability remains unverified until those are in place. Host UFW was already inactive and was left unchanged.
