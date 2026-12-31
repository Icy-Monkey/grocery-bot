"""Run the dashboard: python3 -m dashboard [--db PATH] [--bot-dir PATH] [--port 8765]"""

import argparse
import logging
import sys
from pathlib import Path

DEFAULT_BOT_DIR = Path(__file__).resolve().parents[3]  # the grocery-bot repo this folder lives in


def main() -> None:
    parser = argparse.ArgumentParser(description="Read-only web dashboard for grocery-bot.")
    parser.add_argument("--bot-dir", type=Path, default=DEFAULT_BOT_DIR,
                        help=f"grocery-bot's folder (default: {DEFAULT_BOT_DIR})")
    parser.add_argument("--db", type=Path, default=None,
                        help="the bot's database file (default: grocery.db in --bot-dir)")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--host", default="127.0.0.1",
                        help="127.0.0.1 (default) means only this computer can open the page")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="[%(asctime)s] %(levelname)s %(message)s")

    from dashboard.data import DashboardError, use_grocery_bot

    try:
        use_grocery_bot(args.bot_dir)
    except DashboardError as error:
        sys.exit(f"Error: {error}")
    from dashboard.server import serve  # needs grocery-bot importable first

    db_path = args.db or args.bot_dir / "grocery.db"
    if args.host not in ("127.0.0.1", "localhost"):
        logging.warning("Listening on %s: other devices on your network can open the dashboard.", args.host)
    server = serve(db_path, args.host, args.port)
    print(f"Grocery dashboard: http://{args.host}:{server.server_port}  (Ctrl+C to stop)", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
