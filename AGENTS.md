# Instructions for coding agents

Read this file first, then read [README.md](README.md) and [docs/SETUP.md](docs/SETUP.md). These instructions apply to Codex, Claude and other coding assistants working in this repository.

## Project in one minute

Bat Dashboard is a local-first personal dashboard for Gmail-derived bills, payment notices, purchases, Slickdeals and named Email Lookouts. The intended host is a Mac. The interface is React/Vite; the API is Python/FastAPI; records and feedback are stored in PostgreSQL. Gmail App Passwords and the optional Jev API key are stored in the host Keychain. A fresh clone was built and started against an isolated PostgreSQL database on a Mac; setup on a separate factory-fresh Mac and live integrations remain unverified.

The application can run locally without a cloud deployment or Google Cloud project. Gmail connections require network access and a separate Google App Password for each connected account. Ollama is optional and runs locally; TypeSafe Jev is optional and sends selected summaries or excerpts to an external service when enabled. Do not claim the app is fully offline if Gmail or Jev is in use.

## Requirements and local run

- macOS, Python 3.11+ (3.12 recommended), Node.js/npm, Git, and a running local PostgreSQL database and role with permission to create tables.
- Copy `settings.example.toml` to ignored `settings.toml`, then configure the PostgreSQL database, user, socket and port. The application does not supply a database password in its connection parameters.
- Run `./start-local.sh` and open `http://127.0.0.1:8767` on the host Mac. The script creates a Python virtual environment, installs dependencies, builds the frontend and starts the API. It does not install PostgreSQL.
- Gmail App Passwords require Google 2-Step Verification and are configured individually in Settings. Do not ask the user to paste them into chat. A Google Cloud project is not needed for the App Password flow.
- For full setup, scheduled jobs and optional HTTPS, follow [docs/SETUP.md](docs/SETUP.md). The scheduled jobs do not start the web server.

## Where to look

- `src/App.jsx`, `src/styles.css`: interface and user flows.
- `backend/main.py`: API endpoints; `backend/store.py`: PostgreSQL schema and queries.
- `backend/gmail.py`, `backend/imap_gmail.py`: inbox scans and Gmail connections.
- `backend/bill_ai.py`, `backend/jev.py`, `backend/feedback.py`: classification, optional Jev and feedback patterns.
- `backend/lookout.py`, `backend/deals.py`: named lookouts and deal search.
- `backend/reminders.py`, `backend/scan.py`, `install_schedule.py`: reminder dispatch and scheduled scans.
- `backend/secure_proxy.py`, `setup_https.py`: optional local HTTPS gateway.

## Safety and behavior

- Do not commit or display real mail, account addresses, App Passwords, API keys, Keychain contents, local settings, database backups, certificates or private keys. Use synthetic data for examples and tests.
- Live mail scans and changes to user data need an explicit user request. Do not silently mark bills paid, dismiss items or change security/network settings.
- The scanner uses read-only mailbox access, but a Gmail App Password grants broader account access. Do not describe it as a narrowly scoped read-only credential.
- AutoPay or a scheduled payment does not prove a bill is paid. Keep uncertain or conflicting results available for review; do not promise a scan catches every bill.
- The 15-day deep scan rechecks connected inboxes using the existing bill rules. It does not run Email Lookout profiles or change the schedule.
- Selected email summaries or excerpts may leave the machine if Jev is enabled. Keep documentation accurate about that boundary.
- An HTTPS gateway does not protect a backend HTTP port exposed directly to the network. Preserve local access and do not expose the service publicly without an explicit request and appropriate hardening.

## Verify changes

Run checks appropriate to the change. For a basic source check:

```bash
python3 -m compileall -q backend run.py install_schedule.py setup_https.py
npm ci
npm run build
git diff --check
```

These checks do not prove that a fresh PostgreSQL installation, Gmail connection, scheduled scan, HTTPS trust or live AI integration works. State which checks actually ran, use isolated synthetic data for integration tests, and document blockers instead of claiming unverified behavior. Consult the user before touching a live installation or real account when the requested change does not authorize it.
