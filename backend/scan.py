"""Entry point used by the manual scan button and the local LaunchAgent."""
import json
from datetime import datetime

from . import gmail, reminders, store


def main():
    store.initialize()
    result = gmail.run_scan()
    reminders.dispatch_due_notifications()
    print(json.dumps({"finished_at": datetime.now().astimezone().isoformat(), "result": result}))


if __name__ == "__main__":
    main()
