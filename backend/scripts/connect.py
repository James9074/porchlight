"""Turn what SimpleFIN and SnapTrade hand out into the settings the app reads.

    python -m backend.scripts.connect simplefin <setup token>
    python -m backend.scripts.connect snaptrade

Each prints the lines to put in .env and stores nothing. They are secrets:
whoever has them can read your accounts. The second also prints a link to
connect a brokerage; run it again for a new link.
"""
import argparse
import base64
import os
import sys
import uuid

import httpx


def simplefin(setup_token: str) -> None:
    """A setup token is the base64 of a URL that gives the access URL once."""
    try:
        claim_url = base64.b64decode(setup_token.strip(), validate=True).decode()
    except ValueError:
        sys.exit("That isn't a setup token: it should be one long base64 string.")
    if not claim_url.startswith("https://"):
        sys.exit("That isn't a setup token: it doesn't hold an https address.")
    answer = httpx.post(claim_url, headers={"Content-Length": "0"}, timeout=30)
    if answer.status_code != 200 or not answer.text.startswith("https://"):
        sys.exit(f"SimpleFIN refused the token ({answer.status_code}). Each one works once; "
                 "make a new one and try again.")
    print(f"SIMPLEFIN_ACCESS_URL='{answer.text.strip()}'")


def snaptrade(user_id: str) -> None:
    """Registers the one user that the app reads as, unless there is one, and
    prints a link where that user signs in to a brokerage."""
    from snaptrade_client import ApiException, SnapTrade

    from backend.app.engine.snaptrade_sync import SnapTradeClient

    client_id = os.environ.get("SNAPTRADE_CLIENT_ID")
    consumer_key = os.environ.get("SNAPTRADE_CONSUMER_KEY")
    if not (client_id and consumer_key):
        sys.exit("Set SNAPTRADE_CLIENT_ID and SNAPTRADE_CONSUMER_KEY first.")
    known = os.environ.get("SNAPTRADE_USER_ID"), os.environ.get("SNAPTRADE_USER_SECRET")
    try:
        if not all(known):
            user = SnapTrade(client_id=client_id, consumer_key=consumer_key) \
                .authentication.register_snap_trade_user(user_id=user_id).body
            known = user["userId"], user["userSecret"]
            print(f"SNAPTRADE_USER_ID='{known[0]}'")
            print(f"SNAPTRADE_USER_SECRET='{known[1]}'")
        link = SnapTradeClient(user_id=known[0], user_secret=known[1]).get_login_url()
    except ApiException as e:
        sys.exit(f"SnapTrade refused ({e.status}): {e.body}")
    print(f"\nOpen this within a few minutes to connect a brokerage:\n{link}")


def main() -> None:
    args = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    source = args.add_subparsers(dest="source", required=True)
    source.add_parser("simplefin").add_argument("setup_token")
    source.add_parser("snaptrade").add_argument("--user-id", default=f"porchlight-{uuid.uuid4().hex[:12]}")
    opts = args.parse_args()
    if opts.source == "simplefin":
        simplefin(opts.setup_token)
    else:
        snaptrade(opts.user_id)


if __name__ == "__main__":
    main()
