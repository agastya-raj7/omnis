# Omnis → PeoplePro punch feed (specification, v1 draft)

Status: **design agreed 2026-12-14, nothing built yet.** Both sides build against this page.

PeoplePro (in-house HRMS, on the company network) keeps pulling from the old Matrix COSEC server
and gains Omnis as a **second** API source. Omnis answers in the COSEC "event-ta" text format that
PeoplePro already parses, plus one extra column for the terminal (the punch source).

## 1. Request (PeoplePro → Omnis)

```
GET https://omnis.parason.io/hrms/cosec/api.svc/v2/event-ta?action=get;date-range=<from>-<to>;index=<n>;count=<n>
Authorization: Basic <feed user : feed password>
```

| Argument | Values | Notes |
|---|---|---|
| `action` | `get` | Required. Anything else → error. |
| `date-range` | `ddMMyyyy-ddMMyyyy` or `ddMMyyyyHHmmss-ddMMyyyyHHmmss` | Punch time, **IST**. Without a time: start 00:00:00, end 23:59:59. Max span 93 days. |
| `date` | `ddMMyyyy` | One day; same as a one-day `date-range`. |
| `index` | integer ≥ 0, default 0 | Return punches whose `IndexNo` is **greater than or equal to** this. |
| `count` | 1–999, default 999 | Maximum rows in this reply. |
| `userid` | Emp ID(s), comma separated | Optional filter. |

Arguments are separated by `;` (COSEC style); `&` is accepted as well.
No `date-range`/`date` → everything from `index` onward (lets PeoplePro follow by index alone).

**Paging:** if a reply holds `count` rows, ask again with `index = last IndexNo + 1` and the same
dates, until a reply holds fewer rows. (To be confirmed against what PeoplePro actually sends;
see §6.)

## 2. Reply (Omnis → PeoplePro)

`200 OK`, `Content-Type: text/plain; charset=utf-8`, pipe-delimited, header row first, `<EOT>` last:

```
IndexNo|UserID|UserName|EventDateTime|EntryExitType|MasterControllerID|DoorControllerID|SpecialFunctionID|LeaveDT|IDateTime|DeviceCode|DeviceName
1042|PMI-1698|Agastya Raj|10/12/2026 13:29:22|0|0|0|0||12/10/2026 13:29:22|matrix-argo-face-04|LC- 2
<EOT>
```

| Column | Meaning in Omnis |
|---|---|
| `IndexNo` | Omnis punch number. Permanent, unique, increases in the order punches **arrive** (a late upload from an offline terminal gets a new, higher number). |
| `UserID` | **Emp ID** (the Omnis employee ID, e.g. `PMI-1698`). Never the terminal's internal user number. |
| `UserName` | Employee name in Omnis. |
| `EventDateTime` | Punch time on the terminal, IST, `dd/MM/yyyy HH:mm:ss`. |
| `EntryExitType` | Always `0`. Omnis terminals do **not** tell entry from exit (see §4). |
| `MasterControllerID`, `DoorControllerID`, `SpecialFunctionID`, `LeaveDT` | `0`, `0`, `0`, empty. Present only so the column positions match COSEC. |
| `IDateTime` | When Omnis received the punch, IST, `MM/dd/yyyy HH:mm:ss` (COSEC's own quirk: month first). |
| `DeviceCode` | **Source.** Omnis terminal ID, e.g. `matrix-argo-face-02`. Stable; use it as the Device code in PeoplePro. |
| `DeviceName` | Terminal's display name in Omnis, e.g. `OFBA - 1`. Informational; may be renamed. |

The two extra columns are at the **end**, so a reader that only takes the COSEC columns still works.
Names and other text never contain `|`, CR or LF (Omnis replaces them with a space).

No rows: `success : 0 : No records found` (as COSEC does).
Errors: `401` wrong login; `429` too many requests; `400` with `failed : <code> : <reason>` for a bad argument.

**Not in the feed:** punches Omnis cannot match to an employee (the terminal user is not assigned
to anyone). They stay visible in Omnis under Punches. Once the person is assigned in Omnis, those
punches appear in the feed under their original `IndexNo` and punch time, and PeoplePro's 36-day
look-back picks them up.

## 3. Sign-in and transport

- One dedicated feed account, created in Omnis by an Owner (Settings). The password is generated
  by Omnis (≥ 32 random characters), shown once, stored only as a hash, replaceable at any time.
- The account can read this feed and nothing else. It cannot sign in to the portal.
- HTTPS only. Optional allow-list of source addresses.
- Every call is written to the Omnis audit log (who, date range, rows returned).
- Limit: 60 requests a minute for the feed account.

Route: PeoplePro → `https://omnis.parason.io` (Cloudflare → tunnel → Omnis). If the firewall's
HTTPS inspection breaks this from the PeoplePro server, the fallback is a firewall rule from that
server to the Omnis server and a dedicated internal listener; decide after the first connection test.

## 4. PeoplePro changes

1. **More than one API source.** Each source has a name; the existing COSEC source is untouched.
2. **Per-source "Biometric ID is":** `COSEC ID` (old server) or `Emp ID` (Omnis). Match each
   source's `UserID` only against its own ID type.
3. **Per-source optional "Device field":** for Omnis = `DeviceCode`. Store it on the punch and link
   it to the device with that Device code.
4. **Devices tab:** add the four Omnis terminals as labels only (Device code = Omnis terminal ID,
   branch = their site; no IP, sign-in or API URL).

   | Device code | Name | Site |
   |---|---|---|
   | `matrix-argo-face-01` | OFBA -2 | Corporate Office |
   | `matrix-argo-face-02` | OFBA - 1 | Corporate Office |
   | `matrix-argo-face-03` | LC - 1 | Corporate Office |
   | `matrix-argo-face-04` | LC- 2 | Corporate Office |
5. **Entry/exit for the Omnis source:** ignore `EntryExitType`; treat the terminals as
   "Both IN/OUT" (first punch of the day = in, last = out, as PeoplePro does for such devices).
6. **De-duplication key:** `(source, IndexNo)`. The same person punching on an Omnis terminal and a
   COSEC terminal produces two different punches, which is correct.

## 5. Omnis changes

1. Feed endpoint in the portal service, read-only, own permission (`hrms.feed`).
2. Feed account (hash, rotate, disable, optional address allow-list) + Owner page to manage it.
3. nginx location `/hrms/` with its own rate limit; added to the Cloudflare-facing listener only.
4. Tests: format, paging, date edges (IST day boundaries), late arrivals, unmatched punches
   excluded, wrong login/lockout, nothing but the feed reachable with the feed login.

## 6. Open points

- Confirm PeoplePro's real request shape (how it pages, whether it sends `index`/`count`): point
  PeoplePro's **Test connection** at a temporary capture address on Omnis, or read its sync code.
- One real reply from the old COSEC server, to match spacing/line endings exactly.
- The last sync on 11 Dec showed "Errors: 74997" for the old source — find out what those are
  before adding a second source, so the two are not confused.
