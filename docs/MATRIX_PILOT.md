# Matrix terminal pilot — 27 October 2026

**Live update:** The user authorized the attendance/face pilot and deferred door/lock control. The terminal now connects directly to Omnis at 192.168.0.195:8090; physical login, polling, buffered system-event collection and pilot-user registration were confirmed. First PUSH face-enrolment failed; a separate native-web enrolment request returned Enrollment started, with physical capture/test punch still awaiting confirmation. Commands are enabled for this pilot. See [STANDALONE.md](STANDALONE.md) for details, private backup locations and current limits. The notes below describe initial discovery, before this connection was configured.

## Observed device

Read-only inspection of the physical terminal at `192.168.5.80` succeeded from the Omnis VM. The supplied administrator login worked; credentials and session cookies are not recorded here.

| Item | Observed value |
| --- | --- |
| Web banner | ARGO FACE Door |
| Device variant | COSEC ARGO FACEE |
| Firmware | V01R22.01 (Feb 27 2025 - 18:27:07) |
| Last firmware upgrade displayed | Jun 23 2025 - 09:29:57 |
| Face library / camera application | 1.4.7 / 1.0.6 |
| Door mode | Direct Door |
| Server mode | Third Party |
| Interface | Ethernet |
| Server communication status | Connecting... |
| Device date/time observed | 30-10-2025 03:00:46 |
| Configured timezone | GMT+05:30, Chennai/Kolkata/New Delhi/Mumbai |
| Automatic NTP synchronization | Disabled |

The clock differs substantially from the VM date. It has not been corrected. Clock interpretation and any correction must be part of the pilot, preserving original event timestamps. The HTTP Date header also reported a 2025 date. The label “Direct Door” describes the device mode; whether a physical door/lock is attached remains unconfirmed.

## Integration observations

The vendor web interface exposes “Server Settings - Third Party” with a server URL, directory name, user ID, password, optional HTTPS and automatic/manual interface selection. Existing server credentials were not printed or recorded in project documentation. No Submit, Default, Test Connection, restore, upgrade, door-control, enrollment or deletion operation was invoked.

These controls show that a third-party connection mode exists on this device. They do not establish its handshake, transport payloads, event identity, acknowledgement or recovery semantics, applicable licensing, or compatibility with Omnis. The vendor web configuration endpoints are not a documented attendance integration protocol. No Matrix adapter or real-device registry entry has been created. No real punches have been imported.

## Event backup

Used the vendor's visible **Backup Events** download control, after inspecting its client-side handler. The handler requests `GetEventBackup` and downloads the generated archive; it does not invoke a clear/reset operation. Saved the download privately on this VM:

`backups/matrix/events-20261027T115753.backup`

- Download size: 733 bytes.
- ZIP archive with four members, total uncompressed size 327 bytes.
- ZIP CRC validation passed. Record meanings/completeness have not been interpreted or verified.
- SHA-256: `537f1f469628570b78de8356d43626d02a1bccc7262ad52df2340885329a825d`.
- Directory permissions 0700; archive permissions 0600. Archive contents were not printed or added to documentation.

The inspected page offers configuration restore and firmware upgrade, but no configuration-export control was identified. A restorable settings backup remains outstanding. No operational configuration or device logs were changed or purged. No biometric templates or images were downloaded.

## Required next information

1. Confirm whether this terminal controls a physical door or lock.
2. Obtain the applicable Matrix third-party PUSH/DAPI integration documentation for COSEC ARGO FACEE firmware V01R22.01, plus licence/activation requirements. In particular: authentication, registration/handshake, event formats/IDs, sequence reset/wrap behavior, acknowledgements, retry policy, backlog/recovery controls and device clock semantics.
3. Establish a settings backup/recovery method before changing the server target, clock or other configuration.
4. Implement the documented Matrix protocol separately from the simulator, preserving raw accepted deliveries, immutable punches and transactional acknowledgements. Add versioned migrations before any deployed schema changes.
5. Collect controlled test punches with COSEC disconnected, then verify replay, lost acknowledgement, network outage, reboot, clock offset and backlog recovery. Do not reset counters or purge logs.

The Mac screenshot path supplied in chat is not accessible from this Linux VM. The model/firmware observations above came directly from the terminal's web interface, so the screenshot was not needed for identification.
