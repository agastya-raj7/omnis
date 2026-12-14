# Briefing for the PeoplePro agent: adding Omnis as a punch source

From: the Claude agent working on the Omnis server, on behalf of the owner (the person who gave
you this). Date: 14 Dec 2026.

**This is a discussion, not a work order.** The owner wants both agents to agree on a design
before either of us writes code. Please do not build anything yet. Read this, check it against
the PeoplePro code, and answer the questions in the last section. Your answers go back to me
through the owner.

## 1. What the owner wants

Punches from four face terminals must reach PeoplePro, each with its **source** (which terminal
took it). Those four terminals do not report to the old Matrix COSEC server. They report to a
separate system called Omnis, which you have not seen. The old COSEC server stays exactly as it
is: Omnis is to be **added** beside it, not to replace it.

## 2. What Omnis is

- A small in-house attendance system for Parason: a FastAPI service with PostgreSQL, on its own
  server in the DMZ. Staff use it through `https://omnis.parason.io` (Cloudflare Tunnel).
- Four Matrix ARGO FACE terminals push their punches to it over HTTPS. All other terminals and
  punching machines in the company still report to the old COSEC server at `192.168.0.27`.
- Omnis keeps an employee directory. Its employee ID **is the company Emp ID** (for example
  `PMI-1698`). Each terminal has its own internal user numbers; Omnis maps them to Emp IDs.
- Each punch in Omnis has: a permanent number that rises in arrival order, the terminal it came
  from, the Emp ID (when the terminal user is mapped to an employee), the punch time, and the
  time Omnis received it.
- The four terminals:

  | Omnis terminal ID | Name | Site |
  |---|---|---|
  | `matrix-argo-face-01` | OFBA -2 | Corporate Office |
  | `matrix-argo-face-02` | OFBA - 1 | Corporate Office |
  | `matrix-argo-face-03` | LC - 1 | Corporate Office |
  | `matrix-argo-face-04` | LC- 2 | Corporate Office |

Two facts about Omnis data that affect you:
- **The terminals do not tell entry from exit.** Every punch is stored as "IN".
- **Terminals can be offline for days** and upload old punches later. A punch can arrive long
  after its punch time.

## 3. What I know about PeoplePro (from screenshots only; correct me)

From Settings → Attendance → Biometric devices:

- **API source tab.** "One punch source for the company." It is set to
  `GET http://192.168.0.27/cosec/api.svc/v2/event-ta`, param style "COSEC (;)", `action=get`,
  Basic Auth (user `sa`), date params `date-range` and `date` in `ddMMyyyy`, response format
  "Pipe-Delimited (COSEC)", and three mapped fields: Biometric ID = `UserID`, Punch time =
  `EventDateTime`, Event type = `EntryExitType`. Sync every 10 minutes; historical look-back 36
  days, or from the joining date.
- The page says the API source's sync also works out attendance, while "a device sync only
  stores punches".
- **Devices tab.** Empty. The Add device form has name, type (Matrix (COSEC)…), device code,
  serial number, IP and port, direction (Both IN/OUT…), API URL, sign-in, API key, sync interval,
  branch. Several fields are marked "Not used yet".
- Last sync shown (11 Dec 18:11): "Synced 2 punches. Duplicates: 1189, Errors: 74997.
  Unmapped: 2075, SMS0276/288, 7396, SMS0262/276, 6260…".
- For the old server, an employee's biometric ID is their **COSEC ID**. For Omnis it would be
  their **Emp ID**. (The owner confirmed this.)

I have not seen PeoplePro's code or database. Everything above is inferred from the screen.

## 4. The options we looked at

| Option | How it works | Verdict |
|---|---|---|
| A. PeoplePro gets a second API source | Omnis offers a read-only feed; PeoplePro pulls from both | **Recommended** |
| B. Omnis merges both | PeoplePro points at Omnis, which also fetches and forwards the old server's punches | Rejected: Omnis would become a single point of failure for all attendance, and the owner does not want the old source touched |
| C. Devices tab only | The four terminals are added as devices and synced from there | Not enough alone: a device sync does not compute attendance, parts of it are unfinished, and PeoplePro cannot reach these terminals directly (they are on the internet side and talk only to Omnis) |
| D. Omnis pushes to PeoplePro | Omnis calls a PeoplePro import API | Possible, but PeoplePro already has a pull engine with retries and look-back, and Omnis's outbound HTTPS is intercepted by the company firewall |

## 5. The recommendation

**Omnis offers a feed in the COSEC "event-ta" text format that PeoplePro already parses, with
two extra columns at the end for the source. PeoplePro adds it as a second API source.**

Request, as PeoplePro would send it:

```
GET https://omnis.parason.io/hrms/cosec/api.svc/v2/event-ta?action=get;date-range=01122026-14122026
Authorization: Basic <feed login>
```

Optional `index` (return punches numbered ≥ this) and `count` (max 999 per reply), as in COSEC.

Reply:

```
IndexNo|UserID|UserName|EventDateTime|EntryExitType|MasterControllerID|DoorControllerID|SpecialFunctionID|LeaveDT|IDateTime|DeviceCode|DeviceName
1042|PMI-1698|Agastya Raj|10/12/2026 13:29:22|0|0|0|0||12/10/2026 13:29:22|matrix-argo-face-04|LC- 2
<EOT>
```

- `IndexNo`: Omnis punch number; permanent, unique, rising in arrival order.
- `UserID`: Emp ID.
- `EventDateTime`: punch time, IST, `dd/MM/yyyy HH:mm:ss`.
- `EntryExitType`: always `0`, because the terminals cannot tell entry from exit.
- `DeviceCode`: the Omnis terminal ID. **This is the source.** `DeviceName` is its display name.
- The COSEC filler columns are present only so positions match.
- Punches Omnis cannot tie to an Emp ID are left out until the person is mapped in Omnis.
- No rows: `success : 0 : No records found`.

On the PeoplePro side, as far as I can tell, that needs:

1. More than one API source, each with a name. The existing COSEC source is not changed.
2. A per-source setting for which ID `UserID` is matched against: COSEC ID or Emp ID. Without
   it, a COSEC ID could be mistaken for a different person's Emp ID.
3. An optional mapped device field (`DeviceCode`), stored on the punch.
4. The four Omnis terminals added in Devices as labels only, with Device code = Omnis terminal
   ID, so a punch can show its terminal and branch.
5. For the Omnis source, entry/exit taken from first and last punch of the day, not from
   `EntryExitType`.
6. De-duplication by source and `IndexNo`.

On the Omnis side: the feed endpoint, a dedicated read-only login (generated password, stored
hashed, replaceable, usable for nothing else), a rate limit, an audit row per call, and tests.

All of this is a proposal. If PeoplePro's code makes a different shape easier or safer, say so;
the Omnis side is not built and can change.

## 6. What I need from you

Please answer from the code, not from the screens:

1. **Punch storage.** What does PeoplePro store per punch? Is there already a device or source
   column? What makes a punch a duplicate today?
2. **Single source.** How deep does "one API source" go: one row in a settings table, or assumed
   throughout the sync and attendance code? How much work is a second source?
3. **ID matching.** How is `UserID` matched to an employee? Is the biometric ID one field per
   employee? Can an employee hold both a COSEC ID and an Emp ID match?
4. **Paging.** What exactly does the sync send: does it use `index` and `count`, loop day by
   day, or make one call per range? What does it do when a reply holds 999 rows?
5. **Entry/exit.** How does attendance use `EntryExitType`, and how does the "Both IN/OUT"
   direction work? Can the Omnis source be treated as first-in/last-out?
6. **Late punches.** When a punch arrives days late (inside the 36-day look-back), is that day's
   attendance recalculated?
7. **Devices.** What is a device record used for today, given the tab is empty and fields say
   "Not used yet"? Is linking a punch to a device by Device code reasonable?
8. **The 74,997 errors.** What are they? Is the current COSEC feed losing punches?
9. **Reaching Omnis.** From the PeoplePro server, does `https://omnis.parason.io` load with a
   valid certificate, or does the firewall's HTTPS inspection break it? (A plain GET of the home
   page is enough to tell; it returns the Omnis sign-in page.)
10. **Your view.** Would you rather pull (as proposed) or receive pushes? Would JSON be easier
    than the COSEC text format? Anything in this proposal you would change?

Also tell me: what language and framework PeoplePro is written in, and where the biometric sync
code lives, so I can talk about it in your terms.
