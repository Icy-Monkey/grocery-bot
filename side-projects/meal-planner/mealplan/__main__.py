"""Start the app: python3 -m mealplan [--db FILE] [--port N]"""

import argparse
import ipaddress
import logging

from mealplan.services.planner import Planner
from mealplan.storage.store import Storage
from mealplan.web.server import make_server


def main() -> None:
    parser = argparse.ArgumentParser(description="Meal planner: recipes, a weekly plan, one shopping list.")
    parser.add_argument("--db", default="mealplan.db", help="database file (default: mealplan.db)")
    parser.add_argument("--port", type=int, default=8770, help="port (default: 8770)")
    parser.add_argument("--host", default="127.0.0.1", help="address to listen on (default: this computer only)")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

    storage = Storage.open(args.db, threaded=True)
    server = make_server(Planner(storage), args.host, args.port)
    print(f"Meal planner running at http://{args.host}:{server.server_port}  (database: {args.db})")
    if not _is_loopback(args.host):
        print("Warning: other devices on your network can open it, and there's no login.")
    print("Press Ctrl-C to stop.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        server.server_close()
        storage.close()


def _is_loopback(host: str) -> bool:
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return host == "localhost"


if __name__ == "__main__":
    main()
