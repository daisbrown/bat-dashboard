<div align="center">

# Bat Dashboard

**Keep the important things in view.**

A local-first home for bills, inbox notices, deals and the emails you don't want to miss.

[Get started](docs/SETUP.md) · [How it works](#how-it-works) · [Privacy & security](#privacy-and-security) · [Troubleshooting](docs/SETUP.md#troubleshooting)

![Illustrated Bat Dashboard preview using fictional data](docs/images/overview.svg)

</div>

> **Project status:** A fresh clone was built and started on a Mac with an isolated PostgreSQL database. Setup on a separate factory-fresh Mac, Gmail sign-in and scheduled jobs still need verification. Email classification and payment matching are fallible; verify important bills with the provider.

## Your inbox has a lot going on

Bat Dashboard brings useful signals into one place. Connect up to three Gmail accounts, review possible bills, track AutoPay and payment confirmations, and create lookouts for the messages that matter to you.

| Feature | What it helps with |
| --- | --- |
| **Bills & notices** | See possible bills, due dates, amounts, payment confirmations and items needing review. |
| **AutoPay & feedback** | Flag AutoPay, mark a bill paid or dismiss a non-bill. Feedback patterns can inform later scans. AutoPay alone does not confirm payment. |
| **15-day deep scan** | Recheck the last 15 days across connected inboxes without changing the regular schedule. It uses the existing bill rules and does not run Email Lookout profiles. |
| **Email Lookout** | Save reusable named searches for messages you want to find, beyond bills. |
| **Deals** | Keep a separate lookout for Slickdeals alerts, with a structured JSON example. |
| **Optional AI** | Use local Ollama and, if enabled, bounded TypeSafe Jev assistance for uncertain cases. |

## How it works

![Diagram of the flow from Gmail to local scanning, PostgreSQL and the dashboard](docs/images/how-it-works.svg)

Gmail messages are read by the scanner on your Mac. Extracted information and feedback are stored in PostgreSQL. The dashboard presents items for review and links back to source emails in Gmail. If Jev is enabled, selected summaries or excerpts may be sent to that service.

## Get started

You need a Mac, Python 3.11 or newer, Node.js and npm, a local PostgreSQL database, and a Google App Password for each Gmail account. **You do not need a Google Cloud project for the App Password connection.** Ollama and Jev are optional.

```bash
git clone https://github.com/daisbrown/bat-dashboard.git
cd bat-dashboard
cp settings.example.toml settings.toml
```

Create and configure the PostgreSQL database as described in the guide, then start the app:

```bash
./start-local.sh
```

Open [http://127.0.0.1:8767](http://127.0.0.1:8767) on the Mac running the app. The terminal must stay open unless you set up a separate web service.

**[Follow the complete build and setup guide →](docs/SETUP.md)**

The guide walks through PostgreSQL, Gmail App Passwords, your first scan, scheduling, optional AI and local HTTPS. It also explains what to check if something does not work.

## Privacy and security

- Gmail App Passwords and the optional Jev key are stored in the host Mac's Keychain. The scanner opens mail read-only, although an App Password grants broader account access.
- Parsed email details and feedback are stored in PostgreSQL. Treat database backups as sensitive.
- The optional HTTPS gateway uses a local CA and HTTP Basic authentication. A backend HTTP port reachable on the LAN can bypass the gateway; bind the backend to loopback before relying on gateway authentication.
- Never commit personal mail, account settings, database backups, App Passwords, API keys, certificates or private keys. Use fictional data in examples.
- A scan cannot guarantee it finds every bill. AutoPay is not proof of a completed payment. Some statements do not include an amount or due date and need review.

See the [security and HTTPS notes](docs/SETUP.md#optional-https-for-your-local-network) before exposing the app beyond the host Mac. This project has not had a complete security audit and is not ready for public internet exposure without further hardening.

## For Claude, Codex and other coding agents

Start with [AGENTS.md](AGENTS.md) for a concise project handoff, requirements, local run instructions, privacy boundaries and verification commands. Claude can also use [CLAUDE.md](CLAUDE.md). The application can run locally on a Mac; Gmail and optional Jev still require network access.

## Repository map

| Path | Purpose |
| --- | --- |
| `src/` | React dashboard |
| `backend/` | Gmail scanning, classification, feedback, PostgreSQL and HTTPS gateway |
| `settings.example.toml` | Safe starting configuration |
| `deal-search.schema.json` | Deal-search JSON schema; see `deal-search-example.json` for an example |
| `install_schedule.py` | macOS scan schedules |
| `setup_https.py` | Optional local certificate setup |

Built for personal use, with room to fork, experiment and improve.
