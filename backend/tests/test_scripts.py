"""The demo data and the connection helper."""
import base64
import os
import sqlite3
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from backend.scripts import connect

ROOT = Path(__file__).resolve().parents[2]


def _seed(db, *args):
    return subprocess.run(
        [sys.executable, "-m", "backend.scripts.seed_demo", "--offline", *args],
        cwd=ROOT, env={**os.environ, "FINANCE_DB_PATH": str(db)},
        capture_output=True, text=True, timeout=120)


def test_demo_household_adds_up(tmp_path):
    db = tmp_path / "demo.db"
    for _ in range(2):  # a second run starts over
        run = _seed(db)
        assert run.returncode == 0, run.stderr
    con = sqlite3.connect(db)
    one = lambda sql: con.execute(sql).fetchone()[0]  # noqa: E731
    assert one("select count(*) from accounts") == 4
    assert one("select count(*) from simplefin_accounts") == 4
    assert one("select min(cash) from snapshots") >= 0
    assert one("select min(s.balance) from simplefin_snapshots s join simplefin_accounts a"
               " on a.id = s.simplefin_account_id where a.kind = 'bank'") > 0
    # Every card payment found its other leg.
    assert one("select count(*) from simplefin_transactions where transfer_pair_id is null"
               " and (description like '%AUTOPAY' or description like 'CITI CARD%'"
               " or description like '%PAYMENT - THANK' or description like 'ONLINE PAYMENT%')"
               " and description not like 'T-MOBILE%'") == 0
    assert one("select count(*) from simplefin_transactions where category is null") >= 4


def test_demo_leaves_other_peoples_data_alone(tmp_path):
    db = tmp_path / "real.db"
    assert _seed(db).returncode == 0
    con = sqlite3.connect(db)
    con.execute("update simplefin_accounts set simplefin_id = 'ACT-1' where name like 'Savings%'")
    con.commit()
    run = _seed(db)
    assert run.returncode != 0 and "--force" in run.stderr
    assert con.execute("select count(*) from simplefin_accounts").fetchone()[0] == 4
    assert _seed(db, "--force").returncode == 0


def test_simplefin_token_is_claimed_once(monkeypatch, capsys):
    asked = []

    def post(url, **_):
        asked.append(url)
        return SimpleNamespace(status_code=200, text="https://u:p@bridge.example.com/simplefin")

    monkeypatch.setattr(connect.httpx, "post", post)
    connect.simplefin(base64.b64encode(b"https://bridge.example.com/claim/abc").decode())
    assert asked == ["https://bridge.example.com/claim/abc"]
    assert capsys.readouterr().out == "SIMPLEFIN_ACCESS_URL='https://u:p@bridge.example.com/simplefin'\n"


@pytest.mark.parametrize("token", ["not base64!", base64.b64encode(b"http://example.com").decode()])
def test_a_wrong_token_is_never_sent(monkeypatch, token):
    monkeypatch.setattr(connect.httpx, "post", lambda *a, **k: pytest.fail("sent"))
    with pytest.raises(SystemExit):
        connect.simplefin(token)


def test_snaptrade_user_is_made_once_and_linked(monkeypatch, capsys):
    import snaptrade_client
    made = []

    class Auth:
        def register_snap_trade_user(self, user_id):
            made.append(user_id)
            return SimpleNamespace(body={"userId": user_id, "userSecret": "s3"})

        def login_snap_trade_user(self, user_id, user_secret, **_):
            assert (user_id, user_secret) == ("me", "s3")
            return SimpleNamespace(body={"redirectURI": "https://portal.example.com/x"})

    monkeypatch.setattr(snaptrade_client, "SnapTrade", lambda **_: SimpleNamespace(authentication=Auth()))
    monkeypatch.setenv("SNAPTRADE_CLIENT_ID", "id")
    monkeypatch.setenv("SNAPTRADE_CONSUMER_KEY", "key")
    monkeypatch.delenv("SNAPTRADE_USER_ID", raising=False)
    monkeypatch.delenv("SNAPTRADE_USER_SECRET", raising=False)
    connect.snaptrade("me")
    out = capsys.readouterr().out
    assert "SNAPTRADE_USER_ID='me'\nSNAPTRADE_USER_SECRET='s3'\n" in out
    assert "https://portal.example.com/x" in out

    monkeypatch.setenv("SNAPTRADE_USER_ID", "me")
    monkeypatch.setenv("SNAPTRADE_USER_SECRET", "s3")
    connect.snaptrade("other")
    out = capsys.readouterr().out
    assert made == ["me"]
    assert "SECRET" not in out and "https://portal.example.com/x" in out
