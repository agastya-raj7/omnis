# Per-user face recognition flag — 28 October 2026

The user reported successful face registration followed by a terminal message that face recognition was disabled.

## Findings

- Physical terminal: COSEC ARGO FACEE V01R22.01 at 192.168.5.80.
- Global face recognition was already enabled, with the Local recognition engine selected.
- Omnis had received nine event-175 (`User Denied – FR Disabled`) records mapped to employee `ppm0001`, terminal user `tt0001`, numeric reference 1.
- Read-only terminal search confirmed that this user was active but its per-user Face Recognition flag was 0.
- Omnis user sync incorrectly mapped active employees to `enable-fr=0`. The vendor v2 manual's user-configuration table labels 0/1 oppositely to the face-parameter table and the observed terminal flag. Following that user table introduced this bug.

## Correction and verification

Changed ARGO FACE user configuration to send `enable-fr=1` for active employees and 0 for inactive employees. This affects future user-sync requests without changing stored punch records or biometric templates.

Saved the affected user's non-biometric configuration privately in `backups/matrix/fr-profile-before-20261028.json` (0600). Rebuilt only the administrator/application service; the device listener continued running. Queued a normal user sync specifically for `ppm0001`, preserving its existing terminal display name. The device acknowledged configuration success. Read-only terminal inspection then confirmed its Face Recognition flag changed from **0 to 1**; the user ID, reference ID, display name and active state still matched the snapshot. No enrolment, template fetch/delete, global FR change, clock adjustment, reset or door-control command was sent.

Added a regression test for both active/inactive mappings, executed against SQLite and PostgreSQL. The full suite passed **56 tests, zero skips**, in 13.079 seconds. See [face-flag-backend-check.log](verification/face-flag-backend-check.log) and [face-flag-fix.json](verification/face-flag-fix.json).

The user was asked to retry punching. The configuration correction is physically verified; recognition and a newly committed attendance punch still require the person's retry. Previously synced users with a disabled per-user flag may need a new **Sync user to terminal** operation. Only the user associated with the observed denials was re-synced automatically; other user profiles were not changed.
