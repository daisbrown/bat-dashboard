# Build and setup guide

This guide explains how to set up Bat Dashboard on a Mac. A fresh GitHub clone was built and started on a Mac against a newly created, isolated PostgreSQL database. That test used existing system prerequisites, not a second factory-fresh Mac; Gmail sign-in, live scans, HTTPS and actual LaunchAgent scheduling were not tested in that isolated setup. Commands assume a local PostgreSQL setup. Your PostgreSQL installation and authentication may differ.

## 1. Install the prerequisites

Install Python 3.11 or newer, Node.js and npm, Git and PostgreSQL. Start the PostgreSQL server before proceeding. Python 3.12 is a reasonable choice. You can check the tools in Terminal:

```bash
python3 --version
node --version
npm --version
git --version
psql --version
```

You will also need a Google account with 2-Step Verification and an App Password for each Gmail inbox you choose to connect. Ollama and a TypeSafe Jev account are optional.

## 2. Download the project

```bash
git clone https://github.com/daisbrown/bat-dashboard.git
cd bat-dashboard
cp settings.example.toml settings.toml
```

`settings.toml` belongs to your installation and is ignored by Git. Do not commit it or put passwords into it.

## 3. Prepare PostgreSQL

Create a local database and choose an existing PostgreSQL role that can connect and create tables. For a local server on which your macOS user already has permission to create databases, this is one possible starting point:

```bash
createdb bills_dashboard
whoami
psql -d bills_dashboard -c 'SELECT current_user, current_database()'
psql -d bills_dashboard -c 'SHOW unix_socket_directories'
```

Use the username returned by the `psql` command as `[database].user` in `settings.toml`. Set `name` to `bills_dashboard`, `port` to your server's port and `host` to the socket directory reported by PostgreSQL (the example uses `/tmp`). If your server requires different credentials or authentication, configure PostgreSQL accordingly. The application does not supply a database password in its connection parameters. `createdb` can fail if your PostgreSQL role lacks permission; consult your database administrator or PostgreSQL installation documentation.

The application creates its tables on startup once it can connect. PostgreSQL contains extracted personal information, so protect access and backups.

## 4. Build and run

From the project directory:

```bash
./start-local.sh
```

The script creates `.venv`, installs Python dependencies, installs frontend dependencies if needed, builds the UI, and starts the application. Open [http://127.0.0.1:8767](http://127.0.0.1:8767) on that Mac. Leave the terminal open while using the app. To stop it, press **Control-C** in that terminal.

For frontend development, `npm run dev` starts Vite; `npm run build` produces the production frontend. The backend and its database must also be available for live app functions.
The Vite development proxy targets the default backend at `127.0.0.1:8767`; if you change the backend port, update `vite.config.js` to match.

## 5. Connect Gmail — repeat for each account

1. Sign in to the Google account you want to connect. Enable 2-Step Verification if it is not already enabled.
2. In Google Account security, find **App passwords**, create one for this dashboard and copy it privately. Availability depends on account settings.
3. In Bat Dashboard, open **Settings → Gmail accounts**, enter the address and save it.
4. Enter that account's App Password on the Mac hosting the app, then select **Connect**. The app checks the connection and stores the password in macOS Keychain.
5. Repeat with a separate App Password for each of the other accounts, up to three. Never share the passwords in chat or commit them to Git.

The scanner opens the mailbox read-only, but the App Password grants broader access to the Google account. If an App Password is unavailable or connection fails, check the account's security settings and any organizational restrictions. This flow does not require creating a Google Cloud project.

## 6. Scan and review

Run a scan from the dashboard. The configured initial lookback defaults to **60 days**. Use **Deep scan: last 15 days** for an on-demand recheck of bills across connected inboxes; it does not run Email Lookout profiles or change the normal schedule. The app prevents another dashboard scan from starting while its current scan is running. Inspect results and open the original email when needed.

Use **Not a bill**, **Mark paid** and **Remember AutoPay** when applicable. Feedback patterns can affect future scans. AutoPay means a payment is scheduled or expected, not necessarily completed. Due dates and amounts are only as reliable as the source and extraction; some statements require review in the provider's portal.

## 7. Optional: scheduled scans

After the app has started successfully at least once, install the macOS LaunchAgents:

These commands use fixed LaunchAgent names and will replace an existing Bat Dashboard schedule for the same macOS user. Do not run them on a Mac where another installation's schedule must be preserved.

```bash
.venv/bin/python install_schedule.py install
```

Bill scans are scheduled at **9:00 AM and 3:00 PM in the Mac's local timezone**. A separate hourly job checks whether a deal scan is enabled and due. Scheduling does not start the dashboard web server, and the Mac/user session must be available. To remove the jobs:

```bash
.venv/bin/python install_schedule.py uninstall
```

## 8. Optional: AI and search profiles

The app supports a local Ollama model and optional Jev assistance. Configure these from Settings. The default local model name in the code is `qwen3.5:4b`; Ollama must be running and the model available for local classification. If Jev is enabled, selected summaries or excerpts can be sent to TypeSafe; review its terms and privacy practices before enabling it. AI can be unavailable or uncertain, in which case review items yourself.

Email Lookout is separate from Deals. For a structured deal-search example, see [`deal-search-example.json`](../deal-search-example.json) and [`deal-search.schema.json`](../deal-search.schema.json). These are deal-search formats; do not assume they are the schema for every Email Lookout definition.

## Optional HTTPS for your local network

The included gateway is a local CA-based HTTPS proxy with HTTP Basic authentication. This is optional and is **not a complete security audit**. Configure the backend to bind to `127.0.0.1`, and verify another device cannot reach its HTTP port directly; otherwise the gateway can be bypassed. Do not expose the app to the public internet without further hardening.

On the host Mac, substitute its actual local IPv4 address and choose your own username:

```bash
export BAT_DASHBOARD_USER=dashboard
.venv/bin/python setup_https.py YOUR_LOCAL_IPV4
.venv/bin/python -m backend.secure_proxy
```

The setup script prompts you to choose a password and generates a CA and server certificate under `~/Library/Application Support/BillsDashboard/tls`. Start the backend separately; the gateway listens on port 8768. Use the same `BAT_DASHBOARD_USER` when starting the gateway later. Trust only the CA certificate on devices that need access; never distribute the CA private key. The certificate is tied to the supplied IP address, so an IP change requires a new certificate. The script refuses to overwrite existing TLS material. Trusting a private CA requires care; only install the CA on devices you control.

## Troubleshooting

- **Database connection error:** confirm PostgreSQL is running and the database, role, socket, port and local authentication match `settings.toml`. Test using `psql` with the same parameters.
- **Gmail won't connect:** verify the saved address, 2-Step Verification and the App Password for that exact account. Enter the password on the host Mac. Revoke and recreate it in Google Account security if needed.
- **The dashboard doesn't load:** check the terminal running `start-local.sh` for errors, then open `http://127.0.0.1:8767` on the host Mac. If another service owns the port, select an available port in local settings.
- **No results or uncertain bills:** check connection status and scan completion, then inspect the source email. A missing amount, date or payment confirmation may require a manual review. Local AI or Jev can be unavailable.
- **HTTPS certificate warning:** verify the address matches the certificate and the local CA is trusted on that device. Do not copy the CA private key to a client.
- **Slow scans:** local model review and large inboxes can take time. The 15-day scan is a smaller on-demand recheck, not a guarantee that all bills are detected.

To revoke Gmail access, disconnect the account in Settings and revoke its App Password through Google Account security. Back up the PostgreSQL database with `pg_dump` and store the backup securely; it contains personal data.
