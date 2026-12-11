# Black-box attack harness

Attacks a THROWAWAY copy of Omnis (never production): isolated Docker network with no internet,
in-memory PostgreSQL, the `omnis-app` image, and nginx with the production rules.

Not part of `unittest discover` (files are not named `test_*`). First run 2026-12-11; see AGENTS.md
for the stack commands (network `omnis-bb`, containers `bb-pg`, `bb-app`, `bb-matrix`, `bb-nginx`
at 172.31.99.10 as the only trusted proxy, memory-capped).

Order: `setup.py <owner-setup-token>` (creates users for every role, 2 sites, 2 terminals, 6 employees
and writes /work/state.json), then `p1_outsider.py`, `p2_sessions.py`, `p3_authz.py`, `p4_fuzz.py`,
`p5_terminal.py`. Run each phase from a different container IP: the sign-in and terminal lockouts
are real and will lock the attacking address. Each script prints PASS/FAIL lines and a findings count.
