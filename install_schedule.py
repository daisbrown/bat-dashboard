"""Install or remove the user's twice-daily macOS LaunchAgent."""
import getpass
import plistlib
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PYTHON = ROOT / ".venv" / "bin" / "python"
PLIST = Path.home() / "Library" / "LaunchAgents" / "com.local.billsdashboard.scan.plist"
LABEL = "com.local.billsdashboard.scan"
DEAL_PLIST = Path.home() / "Library" / "LaunchAgents" / "com.local.billsdashboard.deals.plist"
DEAL_LABEL = "com.local.billsdashboard.deals"
LOG_DIR = Path.home() / "Library" / "Application Support" / "BillsDashboard"


def install():
    if not PYTHON.exists():
        raise SystemExit("Run start-local.sh once first so the local Python environment is ready.")
    PLIST.parent.mkdir(parents=True, exist_ok=True)
    LOG_DIR.mkdir(parents=True, exist_ok=True, mode=0o700)
    payload = {
        "Label": LABEL,
        "ProgramArguments": [str(PYTHON), "-m", "backend.scan"],
        "WorkingDirectory": str(ROOT),
        "StartCalendarInterval": [
            {"Hour": 9, "Minute": 0},
            {"Hour": 15, "Minute": 0},
        ],
        "RunAtLoad": False,
        "StandardOutPath": str(Path.home() / "Library" / "Application Support" / "BillsDashboard" / "scan.log"),
        "StandardErrorPath": str(Path.home() / "Library" / "Application Support" / "BillsDashboard" / "scan-error.log"),
    }
    PLIST.write_bytes(plistlib.dumps(payload))
    uid = subprocess.check_output(["id", "-u"], text=True).strip()
    domain = f"gui/{uid}"
    subprocess.run(["launchctl", "bootout", domain, str(PLIST)], check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    subprocess.run(["launchctl", "bootout", domain, str(DEAL_PLIST)], check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    subprocess.run(["launchctl", "bootstrap", domain, str(PLIST)], check=True)
    deal_payload = {
        "Label": DEAL_LABEL,
        "ProgramArguments": [str(PYTHON), "-m", "backend.deal_scan"],
        "WorkingDirectory": str(ROOT),
        "StartInterval": 3600,
        "RunAtLoad": False,
        "StandardOutPath": str(Path.home() / "Library" / "Application Support" / "BillsDashboard" / "deal-scan.log"),
        "StandardErrorPath": str(Path.home() / "Library" / "Application Support" / "BillsDashboard" / "deal-scan-error.log"),
    }
    DEAL_PLIST.write_bytes(plistlib.dumps(deal_payload))
    subprocess.run(["launchctl", "bootstrap", domain, str(DEAL_PLIST)], check=True)
    print(f"Installed bill scans at 9 AM and 3 PM and an hourly lightweight deal-schedule check for {getpass.getuser()}. The deal setting controls whether it scans and how often (1–4 hours).")


def uninstall():
    uid = subprocess.check_output(["id", "-u"], text=True).strip()
    subprocess.run(["launchctl", "bootout", f"gui/{uid}", str(PLIST)], check=False)
    subprocess.run(["launchctl", "bootout", f"gui/{uid}", str(DEAL_PLIST)], check=False)
    DEAL_PLIST.unlink(missing_ok=True)
    PLIST.unlink(missing_ok=True)
    print("Removed the Bills Dashboard schedules.")


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in {"install", "uninstall"}:
        raise SystemExit("Usage: python install_schedule.py install|uninstall")
    install() if sys.argv[1] == "install" else uninstall()
