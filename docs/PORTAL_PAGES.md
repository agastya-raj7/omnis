# Portal pages and employee editing — 27 October 2026

Replaced the original long dashboard with separate workspace URLs:

| Page | URL |
| --- | --- |
| Overview | `/` |
| Employees | `/employees` |
| Add employee | `/employees/new` |
| Edit employee | `/employees/{employee_id}/edit` |
| Terminals | `/terminals` |
| Enrolment | `/enrolment` |
| Punch history | `/punches` |

Each route displays only its own view. Navigation works with browser back/forward, mobile navigation and direct URL loading. In-tab navigation keeps the administrator token in memory. Reloading or opening a new tab requires signing in again; the token is not stored in localStorage/sessionStorage.

The previous inline editor opened for the pilot employee during read-only reproduction, but it was embedded above the directory on a crowded page. The new editor fetches an authenticated employee detail endpoint, opens at a dedicated URL and provides labelled fields, permanent-ID protection, save confirmation and inline errors. Concurrent modifications show a conflict and an explicit **Reload saved values** action. Status refreshes do not replace unsaved form input. Existing employee IDs cannot be renamed; name, site and active status can be edited. Changes still require a terminal sync to update assigned devices.

## Registering a face

1. Open **Employees** and create an employee or open an existing profile.
2. Choose **Face enrolment** on the profile (or beside the employee in the directory).
3. Select the terminal. Step 1 shows an existing assignment or lets you enter an unused terminal user ID and numeric reference ID.
4. In step 2, choose **Sync user to terminal**. Wait for `succeeded`; provide a short ASCII display name if needed by the terminal.
5. Be at the terminal. In step 3 select **Face**, then **Start face enrolment** and follow its screen prompts. Capture requires an active employee, an online terminal, enabled commands, a confirmed user sync and no unfinished terminal operation.
6. Wait for the terminal's result in Operation history. Queued/sent is not a successful face registration. After success, make a test punch to verify recognition.

**Physical-device limitation remains:** the earlier remote face-enrolment command on the actual ARGO FACEE returned failure. These page changes do not resolve that hardware/command issue. The UI displays the latest failure and verification warning, and its expandable fallback instructions link to the selected terminal's web interface. For the workaround, sign in there and choose **Manage → Enrollment → Enroll User → Face**, using the same terminal user ID and one face. Follow the terminal prompts. No photos/templates are uploaded or retained by this portal, and no fresh enrolment was triggered on the physical terminal during this change.

## Verification

- Full backend suite: 54 tests passed, zero skips, including PostgreSQL and API checks. Added coverage within existing API cases for authenticated employee detail, missing-record responses, direct page URLs and absence of admin pages on the device-only service. See [pages-backend-check.log](verification/pages-backend-check.log).
- JavaScript syntax and Python compilation passed.
- Chromium tests against a temporary, isolated PostgreSQL schema passed: create/edit/save/reopen, direct editor URL login/reload, unsaved draft preservation, concurrent-edit conflict/reload, URL/back navigation, mobile layout, guided assignment/sync/capture gates, failure/success feedback from a controlled protocol client, and logout clearing data/one-time credentials. No uncaught JavaScript errors. See [pages-browser.json](verification/pages-browser.json).
- Test employee, terminal and capture operations existed only in that temporary schema; no physical capture command was sent. Removed the temporary test container/schema after verification.
- Screenshots contain synthetic test data: [employee editor](verification/pages-employee-editor.png), [mobile editor](verification/pages-mobile-editor.png), [enrolment](verification/pages-enrolment.png).
- After deployment, normal HTTPS testing at omnis.parason.com passed: direct pilot-employee edit URL, unsaved draft preservation on status refresh, employee-linked enrolment, separate punch history and logout. The browser issued no POST/PUT/PATCH/DELETE requests during this live check. All three application/database/device services remained healthy and zero temporary test schemas remained. Source hashes: [pages-source-sha256.txt](verification/pages-source-sha256.txt).

Deployment rebuilds the application service only. The physical device listener stays running, and Nginx/TLS settings are preserved. No database migration or production employee update is part of this UI deployment.
