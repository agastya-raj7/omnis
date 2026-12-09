# Omnis heritage interface — 28 October 2026

## Reference analysis and design

The user supplied two visual references:

- https://i.pinimg.com/736x/36/40/dc/3640dc432f0ef79722a5a6a0d0977977.jpg — aged maps and books, engraved compasses, brass, leather and candlelight.
- https://www.poojn.in/wp-content/uploads/2025/04/Ancient-India-A-Journey-Through-Time-History-and-Civilization.jpeg.jpg — carved Indian architecture, manuscript borders, deep indigo, warm stone and sunset gold.

Both were downloaded and visually inspected. Their shared material palette and ornament informed the redesign; the reference images themselves are not shipped in the app. The portal uses walnut navigation, parchment panels, brass borders, compass motifs and a single original architectural illustration. Data-heavy pages retain restrained surfaces and readable controls. No religious claim or historical authenticity claim is made about the generated artwork.

Typography: Cormorant Garamond variable for editorial headings and numerical summaries; Manrope variable for forms, navigation and records. Both are self-hosted WOFF2 conversions of the Google Fonts repository's variable TTFs. Original SIL Open Font License texts are included in `static/theme/cormorant-OFL.txt` and `static/theme/manrope-OFL.txt`. No runtime Google Fonts/CDN request is required.

Sources:
- https://github.com/google/fonts/tree/main/ofl/cormorantgaramond
- https://github.com/google/fonts/tree/main/ofl/manrope

## Implementation

`static/index.html`, `static/style.css`, `static/app.js` define the redesigned login, overview, directory, employee editor, terminals, enrolment, offline users and punch history. Existing form IDs, routes and workflows are preserved. The overview additionally loads five recent punches and up to five terminals from authenticated existing APIs; values are real server responses, not decorative sample metrics. Offline terminals are listed before communicating ones. New overview data clears on logout, and stale route responses do not update the view.

Theme assets use a fixed allowlist at `/theme/{name}` in the portal service only. The device-only listener still excludes portal routes/assets. Background illustration and fonts are local; the content security policy is unchanged. The private laptop/VPN setup text now reflects the selected gateway workflow instead of requiring public DNS for all remote sites.

Responsive checks covered 1440, 768, 390 and 320 px widths. Tables scroll within labelled keyboard-focusable regions, rather than overflowing the page. Skip link, visible focus outlines, semantic navigation and reduced-motion handling are included. Status labels carry text as well as color. Token handling remains in tab memory.

## Original artwork

Built-in image-generation mode via `/home/it/.codex/skills/.system/imagegen/SKILL.md` was used; no API/CLI fallback.

Workspace asset: `static/theme/observatory.png` (2,313,902 bytes), an original panoramic illustration. Original generated output is also preserved at `/home/it/.codex/generated_images/01a17d0e-4ff6-7661-b01a-47b826b487d8/exec-ca1a581e-1230-4448-85ed-0c0aedffdffb.png`.

Exact generation prompt:

> Create one original landscape illustration asset for the Omnis attendance web application's hero banner. Wide composition approximately 2.5:1. Theme: an exquisite antique Indian observatory and archive at dusk, carved sandstone arches and a small brass astronomical armillary sphere, faint ancient cartographic compass engravings, illuminated by warm amber sunlight. Architectural detail concentrated on the right two thirds, left third fades into deep dark walnut-brown shadow with very little detail to support overlaid HTML text. Palette aged parchment, burnished brass, sepia, muted terracotta, dark indigo twilight, subdued olive. Painterly engraved realism with tactile old manuscript texture, sophisticated museum editorial atmosphere. No modern objects, no people, no words, no text, no logos, no lettering, no border around entire image, no UI elements. This is an atmospheric background, not a UI screenshot. Wide panoramic aspect, generous negative space on left. Original artwork inspired by antique maps and Indian architectural heritage, not a copy of any existing photograph.

## Verification

- Full suite: 90 tests without skips; PostgreSQL and SQLite/API included (15.874 seconds).
- Existing browser workflows passed against isolated PostgreSQL: direct URL login, employee creation/editing/version conflicts, unsaved edits, simulated assignment/sync/capture acknowledgements, browser history, mobile navigation and logout.
- Offline browser workflow passed independently against a fresh isolated schema: local configuration acknowledgement, intake pause/resume, replay, review/import and logout. No real device capture/command was triggered by these browser tests.
- axe-core 4.10.3: 15 desktop/mobile views, zero reported violations in WCAG 2 A/AA, WCAG 2.1 AA and best-practice checks. Keyboard skip, reduced motion and four viewport widths were also checked. This automated result is not a complete manual accessibility certification; image contrast and other incomplete axe checks still need human judgment. See `verification/heritage/accessibility.json`.
- Initial audit found four mobile scrolling table regions without keyboard focus; fixed with labelled focusable regions. Initial browser test found an ornamental CSS marker included in a navigation accessible name; replaced with an empty CSS shape.
- Axe injection used CSP bypass only in the isolated test browser context. Application/server CSP was not changed. Separate workflow tests run with normal CSP.
- Screenshots under `docs/verification/heritage` use synthetic test records only. Production data and credentials were not used in these screenshots.

Only the app service is rebuilt for publication. The Matrix listener is not restarted and no database schema, biometric data or terminal setting changes are part of this redesign.

Live trusted-HTTPS checks passed after deployment: both local fonts and the artwork load, displayed punch total matches the authenticated summary API, desktop/mobile navigation works, no external asset requests or JavaScript errors occurred, and logout leaves no persistent token storage. A 1024×600 short-screen navigation check also passed; the sidebar scrolls instead of overlapping its footer.
