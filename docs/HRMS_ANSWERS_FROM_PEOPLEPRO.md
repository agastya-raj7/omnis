# Omnis as a second punch source: answers from the PeoplePro code

Read-only research, 14 Dec 2026. Every reference is `path:line` at commit **6a1436e2d** (release 13s, the line that matches live),
read with `git -C /home/it/hrms-rel13s show 6a1436e2d:<path>`. Nothing was built, run or queried.

## 0. Corrections to the Omnis brief (short list)

- **"Unmapped: 2075" is not a count.** It is the first of up to five unmapped IDs. The message lists `slice(0, 5)` of the distinct IDs (`src/services/database-api-sync.ts:229-231`). `SMS0276/288` is one ID plus its COSEC alternate.
- **"Sync every 10 minutes" is not a setting.** The interval field is tagged *Not used yet* (`src/components/settings/biometric-devices/api-config/sections/sync-settings-section.tsx:46`). The real cadence is the fixed pm2 cron `*/10 * * * *` (`src/lib/scheduled-jobs/catalogue.ts:26`).
- **The sync never sends `index`, and it asks for `count=999999` in a single call.** The date range carries a time of day: `ddMMyyyy000000-ddMMyyyy235959` (`src/services/sync/cosec-api.ts:502-505,514`).
- **`EntryExitType` does not affect attendance.** The engine already takes the first punch of the day as in and the last as out, whatever the punch type (see Q5).
- **The "Devices" sync is not a working path.** The cron's device step is a placeholder that returns `[]` (`src/lib/services/automation/biometric-sync.ts:19-30`). The manual device sync guesses at five endpoints (`src/services/cosec-client.ts:183-226`).
- **In the proposed text feed, the source would be lost.** The parser reads the device only from `MasterControllerID`/`MID` (`src/services/sync/punch-parser.ts:98`). With a filler `0` there, every Omnis punch would be stored with device `"0"`.

---

## 1. Punch storage

**Model.** `AttendancePunch` (`prisma/schema.prisma:1907-1947`) has these columns:
- who and when: `companyId`, `employeeId` (FK, required), `punchTime` (timestamptz)
- what kind: `punchType` (IN/OUT/AUTO, `:2708`) and `punchSource` (enum BIOMETRIC/MOBILE_APP/WEB_PORTAL/MANUAL/IMPORT/FACE_RECOGNITION, `:2714`, default BIOMETRIC)
- the raw row: `rawData` (Json, `:1915`)
- device: `deviceId` (FK to BiometricDevice, nullable, `:1911`) and `deviceUserId` (string, `:1916`)
- geo: lat/long/zone
- mobile only: `idempotencyKey` (`:1925-1926`)
- review: `reviewOutcome`/`reviewedAt`/`reviewedBy` (`:1927-1931`). A punch is never deleted.
- `createdById` (`:1932-1933`)

**Device and source columns already exist.** They are used differently by each path:
- **API source (COSEC).** `punchSource = BIOMETRIC`. `deviceId` is never set. `deviceUserId` holds the COSEC controller ID (`MasterControllerID`/`MID`), not the user (`src/services/database-api-sync.ts:198-207`, `src/services/sync/punch-parser.ts:98`). The whole feed row is kept in `rawData` (`database-api-sync.ts:205`), so any extra column (IndexNo, DeviceCode, DeviceName) is already stored without a code change.
- **Device sync.** `deviceId` is set, and `deviceUserId` holds the *user's* ID (`src/services/biometric-sync.ts:264-276`). The same column means different things on different paths.
- **CompreFace.** `punchSource = FACE_RECOGNITION` and `deviceId` is the camera (`src/app/api/attendance/cctv-punch/route.ts:186-196`).

**What makes a duplicate today** (three different rules):
- **Database:** `@@unique([employeeId, punchTime])` (`schema.prisma:1941`). The API path inserts with `createMany({ skipDuplicates: true })`. "Duplicates" is the number of rows the database skipped (`database-api-sync.ts:211-218`). Times are cut to the whole second (`punch-parser.ts:24-28`). A second unique key, `(employeeId, idempotencyKey)` (`:1942`), is for mobile only.
- **Device sync:** any punch of the same employee within ±60 s, from any source (`biometric-sync.ts:240-254`).
- **CompreFace:** a 300 s cooldown against FACE_RECOGNITION punches (`cctv-punch/route.ts:161-177`), plus the unique key (`:205-213`).

No key uses a source plus an external event number. None is needed for re-fetches: the same person at the same second dedupes on its own.

## 2. "One API source": how deep it goes

The limit is **structural, and the COSEC-only features rely on it:**
- **Schema.** `BiometricApiConfig.companyId @unique` (`schema.prisma:1866`): one row per company.
- **Every reader looks it up by company.** `findUnique({ where: { companyId } })` or an upsert on companyId appears in:
  - `src/services/database-api-sync.ts:289`
  - `src/lib/services/automation/api-sync.ts:29`
  - `src/app/api/settings/biometric-api-config/route.ts:51,93,98,134`
  - `.../sync/route.ts:26`, `.../test/route.ts:22`, `.../cosec-user-sync/route.ts:25`
  - `src/app/api/attendance/historical-sync/route.ts:37`
  - `src/lib/services/historical-sync.ts:247`
  - `src/lib/services/employee-biometric.ts:37`
- **`findFirst` callers would pick an arbitrary row once there are two.** These are `src/app/api/employees/[id]/cosec/route.ts:35` and `src/app/api/dashboard/hr/_lib/fix-load.ts:67`. The COSEC user-management calls, such as activating or deactivating a user on a status change (`employee-biometric.ts:37-49`) and setting cards and devices (`cosec-api.ts:295-336`), assume the config *is* COSEC. With two rows they could send COSEC `/User` commands to Omnis.
- **Sync service.**
  - A single process-wide lock `syncInProgress` covers every sync (`database-api-sync.ts:24-26,116-129`). A second source run in parallel would be skipped with "Sync already in progress".
  - The last-sync fields are written to the one row (`:233-244`).
  - After every sync it recomputes the whole window (`:249`).
- **Scheduler.** The cron runs `runAttendanceAutomationPerCompany` (`src/app/api/cron/attendance/route.ts:51`). Its steps are employees, then devices, then the API source, then process (`src/lib/services/attendance-automation.ts:48-57`). Step 3 reads the single config (`api-sync.ts:26-35`). The company list includes companies with an enabled config (`attendance-automation.ts:107-109`).
- **Recompute.** `processPunchesIntoDailyAttendance` re-judges **every employee-day that has any punch in the window**, not just new ones (`src/services/sync/punch-processor.ts:32-76`). Running it once per source doubles the heaviest step.

**Two ways to add a second named source:**
- **(a) Turn the config into many rows.** Drop the unique key, add name, match-by and kind fields, and change every call site above. That means ~15-20 files, including the settings UI (`src/components/settings/biometric-devices/api-config/*`), the historical-sync page and scripts. Estimate: about **4-5 dev days** plus review. It carries risk to the COSEC user features.
- **(b) Recommended: an additive "punch feed".** One new table and one new service of roughly 150-200 lines, split per the 200-line rule. It reuses `parsePunchTime` and `parsePipeDelimitedResponse`, or plain JSON. One step is added after `syncApiSourceData` (`attendance-automation.ts:54`), plus a small settings card and tests. **COSEC code untouched.** Estimate: about **2 dev days** plus review. Files:
  - `prisma/schema.prisma` and a reviewed SQL file (additive)
  - new `src/services/punch-feed-sync.ts` (plus a parser helper)
  - `src/lib/services/attendance-automation.ts` (one step, and the company list)
  - a settings route and card
  - tests

## 3. ID matching

- **The only key is `Employee.biometricId`.** It is a nullable string with no unique constraint (`schema.prisma:1207`, Zod `max(50)` at `src/lib/validations/employee.ts:185,206`).
- **The map holds active employees of the config's company only** (`isActive: true`, `database-api-sync.ts:150-166`). If two employees share an ID, the last one wins (`Map.set`).
- **The feed's `UserID` (`biometricIdField`) is tried first, then COSEC alternates.** The alternates come from the COSEC `/User` list: id ↔ reference-code (`punch-parser.ts:95,104-117`; `cosec-api.ts:120-166`). That list is fetched only when `paramStyle = cosec` and the format is pipe (`database-api-sync.ts:139-143`).
- **One ID per employee.** An employee can still match both feeds, because Omnis would match a different field: `Employee.employeeCode`. It is **`@unique` across the whole table** (`schema.prisma:1126`).
- **Precedent:** CompreFace punches already match by `employeeCode` (`cctv-punch/route.ts:82-84`). So "COSEC via biometricId, Omnis via employeeCode" lands both on the same employeeId with no schema change for matching.
- **Collision risk is real if fields are mixed.** COSEC UserIDs are "often the Employee Code" without the dash, e.g. `PMI0142` (`scripts/backfill-biometric-ids.ts:4-8`). The backfill normalises `PMI-0142 == PMI0142` (`:22`). The Omnis source must use an **exact `employeeCode` match within the company, with no normalising and no fall-back to biometricId**. The match field belongs to the source, as the Omnis brief proposed.
- **Unmapped IDs:**
  - Each unmapped *row* adds 1 to `errorCount`, and its tried IDs go into a set. The row is dropped; nothing is stored (`database-api-sync.ts:188-195`).
  - It is fetched again on every run while inside the window, and stored once the employee gets the ID.
  - Older rows need Settings › Historical sync › date range (`src/lib/services/historical-sync.ts:62-69`).
  - Leavers (`isActive = false`) are unmapped by design.

## 4. Paging and look-back

- **One GET per sync, whole range:** `?action=get;date-range=<from>000000-<to>235959;count=999999`.
  - No `index`, no loop. The comment says "COSEC API pagination doesn't work - we fetch all at once" (`cosec-api.ts:490-531`).
  - Only the "Test" button sends `index=0;count=10` (`src/lib/services/settings/biometric-api-probe.ts:31-34`).
- **A reply of 999 rows is not checked.** If a server capped replies at 999, the rest would be missing on every run: a silent, permanent gap.
- **COSEC does not cap at 999 here.** One run handled 2 + 1189 + 74997 ≈ 76k rows. The fetch limits are a 256 MB body, 3 min idle and 9 min total (`src/lib/services/settings/device-host.ts:118-133`).
- **Look-back:** `from = today 00:00 − syncLookbackDays × 24 h` and `to = today` (`api-sync.ts:38-44`, with `date = startOfDay(now)` at `attendance-automation.ts:31,54`). So each 10-minute run **fetches the whole 36-day window again**.
- **"From joining date" never widens the window in the cron.** It only looks at joiners whose joining date is already ≥ the window start (`api-sync.ts:49-61`), so `earliestJoining < syncFromDate` (`:66`) can never be true.
- **Where the real "from joining date" is:** the manual Historical sync modes `employee`, `new_employees` and `all_pending` (`historical-sync.ts:23-41,91-120,139-180`; route `src/app/api/attendance/historical-sync/route.ts:21-90`).

## 5. Entry and exit

- **The canonical engine.** `calculateAttendance` (`src/lib/services/attendance-calculator.ts:160-168`) is a pure function. It takes `firstIn`/`lastOut` only and pairs no punches.
- **Both callers pass earliest and latest.** `firstIn` is the earliest countable punch of the local midnight-to-midnight day. `lastOut` is the latest one, when there are at least two punches. **`punchType` is ignored.**
  - Realtime: `src/lib/services/realtime-attendance.ts:78-85,134-137`
  - Batch: `src/lib/services/attendance/batch/batch-day.ts:92-93`
- **All sources merge into one list.** A COSEC morning punch and an Omnis evening punch already make one in/out day.
- **What `punchType` does affect:**
  - **Display:** IN/OUT as stored; AUTO alternates by position (`src/lib/services/attendance/day/day-punches.ts:62`).
  - **The mobile app's next direction** (`src/lib/services/attendance/mobile-punch-parts.ts:80-87`).
- **Mapping of `EntryExitType`:** `0` becomes IN and `1` becomes OUT. An empty value or anything else becomes AUTO (`punch-parser.ts:97,136-145`).
- **Device "Direction" (BOTH/IN/OUT)** is a select (`src/components/settings/biometric-devices/device-dialog/sections/connection-section.tsx:61-80`). Only the device sync and CCTV paths use it to set `punchType` (`biometric-sync.ts:257-261`, `cctv-punch/route.ts:180-182`, `src/lib/services/cctv-recovery-face.ts:22-23`). The API source never reads it.
- **Conclusion: first-in/last-out per day is already the rule for every source.** Ask Omnis to send `EntryExitType` **empty**, which stores AUTO and shows alternating In/Out. A `0` stores every Omnis punch as "In".

## 6. Late punches

**Yes, inside the window.** Every run fetches the window again (Q4) and inserts new rows. It then re-judges every employee-day with a punch in the window through `updateAttendanceStatusRealtime`:
- `database-api-sync.ts:249`
- `punch-processor.ts:64-76`
- `realtime-attendance.ts:125-151`

When the result changes a day, `processedAt` moves, so payroll refuses a run calculated before it (`src/lib/services/attendance/realtime-day-write.ts:1-7,49-57`).

**Exceptions (days kept as they are):** `isLocked`, `isRegularized` and HR-edited (`manualEditAt`) days. They are checked before the work and again inside the write transaction (`realtime-attendance.ts:115-119,129`; `realtime-day-write.ts:39`).

**Gap:**
- **What this path does not check.** It does **not** check `processStatus = SALARY_PROCESSED` or the paid-month gate `lockedDays` (`src/lib/attendance/locked-days.ts:1-35`).
- **The batch processor does skip SALARY_PROCESSED days** (`src/lib/services/payroll/attendance-status.ts:39-41`).
- **Payroll finalise stamps SALARY_PROCESSED but does not set `isLocked`** (`attendance-status.ts:51-66`).
- **Result:** a late punch on an already-paid day can rewrite that day's status and times, keeping `SALARY_PROCESSED`. This applies to COSEC today.

Punches older than the window are never fetched by the cron; HR must run Historical sync › date range.

## 7. Devices

**What a device record does today:**
- **Labels for readers.** A punch maps to a device by `deviceId`. Failing that, it maps by `deviceUserId` (the COSEC controller ID) matched to `BiometricDevice.code` or `serialNumber`, trimmed and case-insensitive (`src/lib/attendance/readers.ts:1-6,24-51`). This drives:
  - the day panel's source words (`day-punches.ts:53-59`)
  - the Punch sources page's per-reader "No punches since…" health (`src/lib/services/attendance/punch-sources/summary-readers.ts:16-42,51-70`)
- **The CompreFace camera record:** its name and direction (`cctv-punch/route.ts:86-93`).
- **The manual "Sync now", "Sync all" and "Test" buttons** run through the guessing `CosecClient` (`biometric-sync.ts:37-184`). A device sync stores punches but **never recomputes attendance**.

**The "Not used yet" fields** (the test expects exactly 3 tags, `src/components/settings/attendance/devices/__tests__/devices.test.tsx:69-77`):
- **API URL:** "Not saved yet: the server ignores this field" (`connection-section.tsx:90`). Confirmed: create never reads `apiUrl` (`src/app/api/settings/biometric-devices/route.ts:58-76,96-116`).
- **Sync every (minutes):** "Saved, but no scheduled job reads it yet" (`sync-section.tsx:38`). Confirmed: no scheduler reads it.
- **Include in Sync all:** "Not saved yet" (`sync-section.tsx:81`). Create never saves `syncEnabled`, so it stays at its default `true` (`schema.prisma:1835`). "Sync all" filters on it (`biometric-sync.ts:114-119`).

**Linking by device code is reasonable, and it is already the design** for COSEC punches (readers.ts above). For Omnis, the four terminals become `BiometricDevice` rows with `code = matrix-argo-face-0N` and the Corporate Office branch, as labels only. The day panel and Punch sources page then show them with no new display code. Caveats:
- `code` is nullable and **not unique**. Only `[companyId, name]` is unique (`schema.prisma:1826,1860`). `readerMap` takes the first device per code (`readers.ts:34`), so add a uniqueness check for codes.
- Label-only devices will show FAILED on "Sync all" and "Test" (`CosecClient` with no address, `src/services/cosec-client.ts:70-81`). Either accept that or leave them out.
- Store them as `punchSource = BIOMETRIC`, not FACE_RECOGNITION:
  - A face punch with no `deviceId` reads "Face camera (not identified)" (`readers.ts:48`).
  - It would trip the CCTV cooldown (`cctv-punch/route.ts:163-168`).
  - The reader health view counts BIOMETRIC only (`summary-readers.ts:17`).
- The wording says "<name> card reader" (`day-punches.ts:57`). This is cosmetic.

## 8. The sync summary's "Errors"

What each counter counts (`src/services/database-api-sync.ts`):
- **Errors:**
  - +1 for every row whose `UserID` is empty or whose time doesn't parse (`:172-177`; `punch-parser.ts:100-102,119-122`)
  - **+1 for every unmapped row** (`:188-195`)
  - + all mapped rows if the batch insert throws (`:219-222`)
- **Unmapped:** the distinct tried IDs of those unmapped rows, with only the first 5 printed (`:192-193,229-231`). It is not a count.
- **Duplicates:** mapped rows the unique key skipped (`:217-218`).
- **Synced:** rows inserted.
- **Rows outside the window are not errors.** PeoplePro does not filter by date after fetching.

**Reading the numbers:**
- Errors are **mostly the same unmapped rows counted again on every 10-minute run** over the 36-day window. They are not new losses each time.
- Mapped 1,191 (2 synced + 1,189 duplicates) against 74,997 errors means ~98% of the feed matched nobody in *this* company. Likely causes, most likely first:
  1. **The COSEC server is group-wide.** Its device list includes PAPL, SMS, SSU, PIPL and Delhi Office (`src/lib/cosec-devices.ts:7-40`). The map holds only `config.companyId`'s active employees (`database-api-sync.ts:150-157`). Staff of other PeoplePro companies, contractors, visitors and leavers all count as Errors. **Nothing is lost** for anyone who is not an active employee of this company.
  2. **Active employees with a missing, wrong or duplicate `biometricId`.** Their punches are **not stored** while the ID is wrong. That is a real loss, recoverable only while inside the window or through Historical sync.
  3. Times that don't parse. These cannot be told apart from (1) or (2) in the message.

**What would confirm it (lead-run, read-only; not run):**
- **Log:** in the `peoplespro` pm2 out log, find `[CosecApi] Fetched N records`, `[CosecApi] Loaded N user mappings`, `[DatabaseApiSync] Syncing from … to …` and `[DatabaseApiSync] Synced …`. Check that N = synced + duplicates + errors, and note the date span.
- **SQL on prod (read-only):**
  - `SELECT company_id, is_enabled, sync_lookback_days, date_range_param, date_format, param_style, response_format, biometric_id_field, last_sync_at, last_sync_message FROM biometric_api_configs;` (no secret columns)
  - `SELECT c.name, count(*) FILTER (WHERE e.is_active) AS active, count(*) FILTER (WHERE e.is_active AND e.biometric_id IS NOT NULL) AS active_with_bio FROM employees e JOIN companies c ON c.id = e.company_id WHERE e.deleted_at IS NULL GROUP BY 1;`
  - `SELECT company_id, employee_code, biometric_id, is_active, status FROM employees WHERE biometric_id IN ('2075','7396','6260','SMS0276','288','SMS0262','276') OR employee_code IN ('SMS-0276','SMS-0262');` This shows whether the shown unmapped IDs are leavers, another company or missing.
  - `SELECT biometric_id, count(*) FROM employees WHERE biometric_id IS NOT NULL AND deleted_at IS NULL AND is_active GROUP BY 1 HAVING count(*) > 1;`
  - `SELECT (punch_time AT TIME ZONE 'Asia/Kolkata')::date AS d, count(*), count(DISTINCT employee_id) FROM attendance_punches WHERE punch_source = 'BIOMETRIC' AND punch_time > now() - interval '36 days' GROUP BY 1 ORDER BY 1;` Compare against `active_with_bio`.
- **Existing read-only diagnostics** (they hit COSEC and the DB, so the lead decides whether to run them): `scripts/inspect-cosec-events.ts`, `scripts/verify-biometric-ids.ts`.

## 9. Other ways in: push or pull

**Existing inbound endpoints:**
- **`POST /api/attendance/cctv-punch`** (machine-to-machine): `X-API-Key`, rate limited, exempt from the origin check. **Unsuitable for Omnis:**
  - It **rejects frames older than `frameFreshnessSeconds` (300 s)** (`cctv-punch/route.ts:119-143`; `schema.prisma:6405`), so offline-days-late punches would be refused.
  - It forces FACE_RECOGNITION with a 300 s cooldown.
  - It matches the device by **name**, not code (`:87,93`).
  - The key is stored in plain text and found by equality (`:37-38`; `schema.prisma:6406`).
- **Mobile punch** (`src/app/api/attendance/mobile-punch/route.ts`, `src/app/api/mobile/punch/route.ts`): the employee's own session.
- **Manual punch** `POST /api/attendance/punches`: an HR session, with a 62-day window (`src/app/api/attendance/punches/route.ts:107-192`).
- **No punch import exists.** `PunchSource.IMPORT` is never written.

**A push endpoint would need:**
- a new route
- an entry in `ORIGIN_EXEMPT_PATHS` (`src/lib/api-origin-check.ts:26-42`)
- a hashed key and a rate-limit bucket (`src/lib/rate-limit.ts:52-55` is the CCTV model)
- idempotency (the unique key covers re-sends)
- a DMZ → app inbound path
- a retry queue on Omnis, behind a firewall that intercepts its outbound HTTPS

**Pull already has:**
- self-healing re-reads of the window
- timeouts and body caps (`device-host.ts:118-133`)
- the SSRF guard
- stored credentials, never returned (`src/lib/services/settings/biometric-secrets.ts:1-38`)
- the summary
- the recompute

**Pull has one blocker to check.** The outbound guard refuses any host that resolves to **any IPv6 address**, and refuses 100.64/10 (`device-host.ts:44-55,74-79`). This applies both at save time (`biometric-api-config/route.ts:83-88`) and at fetch time.
- A Cloudflare-proxied name usually has AAAA records, so `https://omnis.parason.io` will likely fail with "The device host is not allowed".
- Pull from Omnis's **DMZ IPv4 or an internal A-record-only name**, over HTTPS with a certificate valid for that name. TLS uses the hostname for SNI and verification (`device-host.ts:168-169`).
- This also avoids the Cloudflare and firewall internet path.
- The lead should check, without the app: `getent ahosts omnis.parason.io`, then the DMZ name, and `curl -sS -o /dev/null -w '%{http_code} %{ssl_verify_result}\n' https://<name>/`. Not run here.

## 10. Format: JSON or the COSEC pipe format

- **JSON is supported** with `paramStyle = standard` and `responseFormat = json`:
  - a single GET with `from`/`to` query params formatted by `dateFormat`, and basic, api-key or bearer auth (`database-api-sync.ts:50-91`)
  - an array found at `dataPath`, with fields chosen by `biometricIdField`, `punchTimeField` and `eventTypeField` (`punch-parser.ts:95-97`)
  - ISO-8601 times with an offset, parsed exactly (`punch-parser.ts:56-57`)
- **The device field is not configurable.** It is hard-coded to `MasterControllerID`/`MID` (`punch-parser.ts:98`). The `device_id_field` column (`schema.prisma:1895`) is read nowhere.
- **The pipe parser keys by header name** (`cosec-api.ts:75-99`). Column order and filler columns don't matter; the needed headers are `UserID`, `EventDateTime`, `EntryExitType` and `MasterControllerID`.
  - It does not escape anything: a `|` or newline in `UserName` shifts the columns, and the row becomes an Error.
  - `EventDateTime` must be exactly `dd/MM/yyyy HH:mm:ss`, IST wall clock. The server runs `TZ=Asia/Kolkata` (`package.json:9`; regex at `punch-parser.ts:40-53`).
  - The URL uses `;` separators: `?action=get;date-range=…;count=999999`. FastAPI/Starlette will not split those, so Omnis must parse the raw query string.
- **In design (b) we write a small fetcher anyway, so JSON is easier and safer:**
  - native in FastAPI
  - no escaping
  - unambiguous timestamps
  - an explicit device field
  - real HTTP errors
- **Watch for:** in the standard path `to` is **today's date at 00:00** (`api-sync.ts:38-39`). Omnis must treat `from`/`to` as **inclusive dates**, not instants.

## 11. The stack, in plain terms

- **Languages and frameworks:** TypeScript on Next.js 16.4.5 (App Router; API = route handlers under `src/app/api/**/route.ts`), React 19, Prisma 7 on PostgreSQL, Zod 4, Better Auth, BullMQ (`package.json:27,50,51,67,77,87,107`; `prisma/schema.prisma:1-8`).
- **Runtime:** pm2 with `TZ=Asia/Kolkata` (`package.json:9`). Crons are pm2 jobs that call `/api/cron/*` with a Bearer secret.
- **Biometric sync code:**
  - the pull engine: `src/services/database-api-sync.ts`
  - COSEC URL, fetch and pipe parser: `src/services/sync/cosec-api.ts`
  - field mapping, time parsing, IN/OUT: `src/services/sync/punch-parser.ts`
  - the recompute: `src/services/sync/punch-processor.ts`
  - the cron step: `src/lib/services/automation/api-sync.ts`
  - the orchestrator: `src/lib/services/attendance-automation.ts`
  - the cron route: `src/app/api/cron/attendance/route.ts`
  - outbound guard: `src/lib/services/settings/device-host.ts`
  - manual and historical sync: `src/app/api/settings/biometric-api-config/**`, `src/lib/services/historical-sync.ts`
  - device-sync scaffold: `src/services/biometric-sync.ts`, `src/services/cosec-client.ts`
  - engine: `src/lib/services/attendance-calculator.ts`, `src/lib/services/realtime-attendance.ts`, `src/lib/services/attendance/batch/`
  - reader labels: `src/lib/attendance/readers.ts`
  - schema: `prisma/schema.prisma:1822-1947`

## Also: CompreFace camera punches

They arrive at `/api/attendance/cctv-punch` and are stored as `AttendancePunch` with:
- `punchSource = FACE_RECOGNITION`
- `deviceId` = the camera's BiometricDevice
- `punchType` from the device's direction (`cctv-punch/route.ts:179-196`)

Every attempt, including skipped ones, is also logged in `CctvRecognitionLog` with device, direction and skip reason (`schema.prisma:6437-6457`). The employee is matched by **employeeCode**. So **a per-punch source pattern already exists**:
- an enum for the broad kind, plus a device link (FK) for the exact terminal
- for COSEC: BIOMETRIC plus the controller ID in `deviceUserId`, resolved to a device by code when displayed

Omnis fits the COSEC variant with no new enum value.

---

## Our recommendation

**Pull, as an additive "punch feed" beside the untouched COSEC config.** Omnis offers a read-only feed and PeoplePro pulls it.
- Do **not** generalise `BiometricApiConfig` (Q2): too many single-row assumptions, and the COSEC `/User` commands could end up aimed at Omnis.
- Pushing would need a new inbound path, origin exemption, key and rate limit, and it fights the firewall.

**Network.** Use Omnis's DMZ IPv4 or an internal A-record-only name over HTTPS, not the Cloudflare hostname (Q9).

**Format.** JSON, since we write the fetcher. Contract:
- **Request:** `GET /hrms/punches?from=YYYY-MM-DD&to=YYYY-MM-DD` with Basic auth, using the read-only feed login. `from`/`to` are **inclusive IST dates on punch time, not arrival time**, so a punch that arrives late but falls in the window is served.
- **Paging:** optional `limit` plus `after_index`, answered with `next_index`, which **we loop on**. With no `limit`, return everything in the window. **No silent 999 cap.**
- **Reply:** `{ "punches": [ { "index": 1042, "emp_id": "PMI-1698", "punch_time": "2026-12-10T13:29:22+05:30", "terminal_id": "matrix-argo-face-04", "terminal_name": "LC- 2", "received_at": "…" } ], "next_index": null }`
- **Errors:** proper 401/403/5xx on failure, never a 200 with an error line.
- **Immutable once served:** never change a served punch's emp_id or time. Our only correction path is HR marking a punch *Not counted*.
- **Fallback format:** if Omnis prefers the COSEC text format, it must:
  - put the terminal ID in **`MasterControllerID`**
  - leave `EntryExitType` **empty**
  - strip `|` and newlines from names
  - accept `;`-separated `action=get;date-range=ddMMyyyyHHmmss-ddMMyyyyHHmmss;count=999999` and `index=0;count=10` for the Test button
  - not cap replies at 999

**Minimal safe design on the PeoplePro side:**
1. **Schema.** One new table, e.g. `PunchFeed`, holding company, name, URL, Basic user and password (redacted like the others), lookback days, enabled flag and last-sync fields. It ships as a reviewed **additive** SQL file. No enum change and no change to `AttendancePunch` or `BiometricApiConfig`.
2. **Matching.** An **exact `employeeCode`** within the company, active employees only. No normalising and no biometricId fall-back. The summary keeps **Unmapped separate from Errors** and lists the IDs.
3. **Storing.** `createManyAndReturn({ skipDuplicates: true })` into `AttendancePunch` with:
   - `punchSource = BIOMETRIC` and `punchType = AUTO`
   - `deviceUserId = terminal_id`
   - `deviceId` resolved from `BiometricDevice.code` when found
   - `rawData` = the row, which keeps the index for audit

   Dedupe stays the existing `(employeeId, punchTime)` key; no source-plus-index key is needed.
4. **Recompute.** Re-judge only the employee-days that got a new row, and skip days that are locked, regularized, hand-edited, **SALARY_PROCESSED or in a paid month** (`REWRITABLE_DAY` at `src/lib/attendance/rewritable-day.ts:10-15`, plus `lockedDays`). Do not add a second whole-window recompute.
5. **Scheduling.** A step right after `syncApiSourceData` in `runAttendanceAutomation` (`attendance-automation.ts:54`), with its own lock and error isolation: an Omnis failure must never fail the COSEC step. Add companies with an enabled feed to `automationCompanies` (`:100-119`).
6. **Devices.** Four `BiometricDevice` rows, type MATRIX, `code` = terminal ID, branch Corporate Office, no address, as labels. Add an app-level unique check on `code` per company.

## Open risks

- **Reachability.** The IPv6 rule, the TLS name and the firewall path to the DMZ must be checked first (Q9).
- **Already true for COSEC today:**
  - Paid days can be rewritten by late punches: the realtime path doesn't check SALARY_PROCESSED or `lockedDays` (Q6). Worth its own fix.
  - The "Errors" figure mixes unmapped and unparseable rows and is recounted every run, so it hides real losses (Q8). The read-only checks above should be run before assuming COSEC is healthy.
  - "Sync from joining date" does nothing in the cron (Q4). Joiners with punches older than the window need a manual Historical sync. The same holds for punches Omnis withholds while unmapped if their punch time falls outside the window.
- **Same-second punches collapse** into one row: benign, but corrections need *Not counted*, because no punch is updated or deleted.
- **Exact `employeeCode` match.** Omnis Emp IDs must be PeoplePro's codes exactly (case and dashes). Anything else shows as Unmapped, never as a wrong person.
- **Secrets.** Config and device secrets are stored as plain column values, redacted only in responses (`biometric-secrets.ts`). The Omnis feed login must be read-only and feed-only, as the Omnis side plans.
- **Recompute cost.** The existing whole-window recompute every 10 minutes is heavy; the new step must not add another.
- **Night shifts.** Days are bucketed midnight to midnight (`realtime-attendance.ts:78-85`), the same as COSEC. Nothing new, but Omnis does not change it.
