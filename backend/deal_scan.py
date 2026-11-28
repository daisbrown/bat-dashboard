"""Entry point for the independently scheduled Slickdeals label scan."""
import json
from datetime import datetime
from . import deals, store

def main():
    store.initialize()
    result = deals.run_scheduled_scan()
    print(json.dumps({"finished_at": datetime.now().astimezone().isoformat(), "result": result}))

if __name__ == "__main__":
    main()
