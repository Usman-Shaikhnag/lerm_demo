## Agent skills

### Issue tracker

Issues and specs live as local markdown files under `.scratch/<feature>/`. See `docs/agents/issue-tracker.md`.

### Triage labels

Default five-role vocabulary (needs-triage, needs-info, ready-for-agent, ready-for-human, wontfix), recorded as a `Status:` line. See `docs/agents/triage-labels.md`.

### Local lab server

Before deploying `server/lerm_mobile` to knack17 on this machine, or reading, creating or deleting any record on its database: see `docs/agents/local-lab-server.md`.

### Releasing the app

Before building an APK or a Play Store bundle, or changing `app.json`: see `docs/agents/release.md`.

### Checks

`npm run check` (types, lint, server tests) runs before every commit.

### Domain docs

Single-context: `GLOSSARY.md` and `docs/adr/` at the repo root. See `docs/agents/domain.md`.
