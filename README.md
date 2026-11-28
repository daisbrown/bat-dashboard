# Bat Dashboard

A local-first dashboard for bills, notices, purchases, Slickdeals alerts and reusable email lookouts. It uses React, Python/FastAPI and PostgreSQL. This snapshot comes from a working personal installation; a fresh installation has not yet been independently verified.

## Features

- Connect up to three Gmail accounts using individual App Passwords. The scanner opens mail read-only; an App Password itself grants broader account access.
- Find possible bills and payment confirmations, review uncertain results, mark bills paid, dismiss non-bills and remember AutoPay patterns. A scheduled AutoPay is not proof of payment. Feedback helps identify future patterns; verify important information with the original provider.
- Run **Deep scan: last 15 days** on demand. It checks connected accounts with existing bill detection and leaves the regular schedule unchanged. This scan does not run Email Lookout profiles.
- Save Email Lookout definitions separately from Slickdeals searches. A deal-search JSON schema and example are included. Open source messages in Gmail after signing into the appropriate account.
- Optionally use local Ollama and TypeSafe Jev for uncertain cases. When Jev is enabled, selected summaries or excerpts may be sent to Jev. Credentials are stored in the Mac Keychain.

## Requirements

macOS, Python 3.11+ (3.12 recommended), Node.js and npm, and a running local PostgreSQL installation. The app does not install PostgreSQL or create the database or role. Gmail App Passwords require Google account 2-Step Verification; no Google Cloud project is required for this connection. Ollama and Jev are optional.

## Setup on another Mac

1. Clone the repository. Install and start PostgreSQL, and create a database and role that can connect and create tables. Copy `settings.example.toml` to `settings.toml` and adjust its database name, user, socket and port to match your installation. The app connects without specifying a database password; configure local PostgreSQL authentication accordingly.
2. Check the app timezone and other settings. Keep `settings.toml` private and out of Git.
3. Run `./start-local.sh`. It creates a virtual environment, installs dependencies, builds the frontend and starts the backend. Open `http://127.0.0.1:8767` on that Mac. Keep the terminal running or configure a separate service for the web process.
4. In **Settings → Gmail accounts**, save the addresses. Create a Google App Password for each account in Google Account security, then enter it in that account's field on the host Mac and connect. Never commit passwords or post them in chat. They are saved in Keychain.
5. Run a scan and inspect its results. The default lookback is 60 days; the manual deep scan rechecks 15 days. Results are email-derived estimates, not a bank ledger.
6. For scheduled macOS jobs, run `.venv/bin/python install_schedule.py install`. Bill scans are scheduled for 9 AM and 3 PM in the Mac's local timezone. A separate hourly job checks whether a deal scan is enabled and due. The Mac and user session must be available. Use `uninstall` to remove the schedules.

Initial setup and background scheduling need independent testing on a new Mac. Back up PostgreSQL with `pg_dump` and protect the backup as personal data.

## Optional local HTTPS

The included HTTPS gateway uses a locally generated CA and HTTP Basic authentication. Set `BAT_DASHBOARD_USER` when starting the gateway (default `dashboard`). Run `.venv/bin/python setup_https.py YOUR_LOCAL_IPV4` and choose a password, start the backend on loopback, then run `.venv/bin/python -m backend.secure_proxy` with the same username environment variable. The gateway listens on port 8768. Trust only the CA certificate on devices that need access; keep private keys on the host. The certificate is tied to the IP supplied during setup.

The gateway is not a complete security audit. Any backend HTTP port reachable on the network can bypass it. Bind the backend to `127.0.0.1` and verify it is not directly reachable from another device before relying on gateway authentication. Do not expose the service to the public internet without further hardening.

## Data and limitations

Extracted message details and feedback are stored in PostgreSQL. Gmail and Jev credentials are stored in Keychain. AI decisions can be wrong, and a scan cannot guarantee every bill was found. Some statements contain no amount or due date and need review. Disconnect accounts in Settings or revoke their App Passwords in Google Account security. Never commit personal mail, real account settings, database backups, certificates, keys or credentials. Use synthetic examples when contributing.

## Source

- `backend/`: scanning, classification, feedback, PostgreSQL and optional HTTPS gateway.
- `src/`: React interface.
- `settings.example.toml`: configuration template.
- `deal-search.schema.json` and `deal-search-example.json`: structured deal-search example.
- `install_schedule.py` and `setup_https.py`: macOS schedule and optional local TLS setup.
