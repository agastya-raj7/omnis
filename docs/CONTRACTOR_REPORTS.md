# Contractor profiles and punch reports — 18 November 2026

## Exact current terminal payloads

Omnis's employee profile is not transmitted as a whole. After assigning the employee to a terminal, user synchronization queues XML on the Matrix PUSH getconfig route with:

| Field | Meaning / limit |
| --- | --- |
| config-id | 10, user configuration |
| user-id | Terminal-specific user ID, 1–15 letters/digits/dot/underscore/hyphen |
| ref-user-id | Terminal-specific numeric reference, 1–99,999,999 |
| name | Terminal display name, nonblank ASCII, at most 15 characters |
| user-active | Active 1, inactive 0 |
| enable-fr | ARGO FACE only: active 1, inactive 0, verified mapping for V01R22.01 |

Face capture is a separate getcmd operation: user-id, cmd-id=1, cred-type=6, format=1, face-no=1. Physical capture still follows the terminal's screen and firmware behavior. This release did not start capture or change any terminal settings.

Central employee ID/full name, home site, contractor name, profile versions and report metadata are not sent in these commands. Existing firmware constraints and the earlier physical face-command limitation still apply. User sync may use an explicit short terminal name while retaining the full central name.

## Contractor details

Employee create/edit and the directory now include optional contractor_name (maximum 200 characters, trimmed). Existing employees retain a blank contractor until an operator enters the correct name. Employee search includes contractor names. Reports use exact saved contractor names; consistent spelling is required. Blank means unassigned, not necessarily a direct employee.

Migration 004 adds contractor_name, a contractor directory index, a time/device punch index and device_version. Existing device_version is initialized from the existing employee version to preserve queued operation checks. Full profile version still advances for optimistic editing; only device-facing name/active changes advance device_version or mark assignments stale. Contractor and home-site edits leave valid queued/sent enrolment and sync state intact. Applied migrations 001–003 were not edited.

## Report behavior

Portal: /reports. API: /api/reports/attendance and /api/reports/attendance.csv. Administrator authentication required; neither route is mounted on the device listener.

- Employee daily report: one row per person, terminal site and IST day, combining compatible terminal assignments for the same employee at that site.
- Contractor summary: period totals, identified employees, observed person-days and terminal count. Multiple terminals/sites do not multiply headcount for a mapped employee.
- Site summary: period totals by terminal site, rather than employee home site.
- All views include total/IN/OUT/unknown punches, first/last punch time and unresolved-punch count. Unknown users remain separate by terminal/raw user identity, which is included in employee detail and CSV.
- Matrix reference-only events resolve through the actual event reference. Numeric user IDs are not guessed as references. Simulator IDs resolve separately. No raw event or punch history is rewritten.
- Inclusive Asia/Kolkata dates, at most 93 days per request, exact employee/contractor/site filters, optional no-contractor filter. Real Matrix traffic is the default; simulator/all-source selections are explicit.
- JSON uses paged rows. CSV API exposes the next-page offset; browser export fetches all matching pages and does not silently stop at 5,000 rows.
- as_of fixes the received-at upper bound for pagination/export, excluding later arrivals/backfills from an existing report. Profile/assignment/site metadata remain current, not historically snapshotted. Profile edits during a multi-page export can still change grouping; generate exports while profile maintenance is quiet.
- Names/contractors and terminal sites use current saved metadata, including for historical punches. Changing them can reclassify older report rows. Historical contractor/site assignment periods are not implemented.
- First/last punch spans are not working or paid hours. Person-days mean observed identity/day combinations (including unmapped identities); there is no absence, shift, overtime, payroll or employment eligibility calculation.

CSV first/last timestamps are UTC with offsets; the day column is IST. Spreadsheet formula escaping applies to text cells.

## Verification and deployment

Two independent agents reviewed reporting correctness and exact wire fields. Fixes include central-only metadata version separation, explicit unmapped identifiers and reliable report refresh.

Full Docker verification on the Ubuntu VM: 98 tests passed, no skips, including PostgreSQL and SQLite/API suites. Added coverage checks contractor create/edit/search/preservation, exact wire field isolation, unaffected queued enrolment after contractor changes, same-user/multiple-terminal headcount, IST midnight, filters/pagination/CSV, fixed punch-set cutoff, Matrix reference fallback and numeric-ID collisions. JavaScript syntax passed.

Browser checks used the deployed static UI with synthetic API responses confined to the agent tab: report rendering, explicit refresh, contractor submit/editor roundtrip and logout clearing passed. No production employee was created by browser testing. Live authenticated HTTPS/API checks used real reads only: all three views reconciled to 12 real Matrix punches for 1 October–18 November 2026; original older timestamp records remain preserved and fall outside that period. Full database counts stayed 5 employees, 12,016 punches, 102 deliveries and 5 assignments (simulator records included in the database total).

Pre-change database backup: omnis-20261118T094221-4004515.dump. Post-change backup: omnis-20261118T095147-4013398.dump. The post-change archive was restored into a separate disposable database; all 13 public-table digests/counts and identity sequences matched. Source and original volumes were preserved; the test database was removed.

App and Matrix service were rebuilt/recreated to share migration-004-aware code and device_version behavior. Both are healthy; the real terminal remains offline. No terminal command, capture, clock, network setting or credential change was initiated. This is functional verification, not a production-capacity certification.
