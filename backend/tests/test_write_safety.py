"""Writes that can be repeated and undone exactly: receipts for lost answers, category
runs limited to some rows, rules that keep their place, batches of categories."""
from datetime import timedelta
from uuid import uuid4

import pytest
from sqlmodel import select

from backend.app.db.models import (
    AccountRow, ActivityRow, CategoryRuleRow, FlowRuleRow,
    ManualAssetRow, SimpleFINAccountRow, SimpleFINTransactionRow,
    WriteReceiptRow,
)
from backend.app.util.time import now_local, today_local
from backend.app.util.locks import sync_lock


@pytest.fixture(autouse=True)
def clean(session):
    """Rows of these tests only; the shipped rules stay."""
    yield
    session.rollback()
    for model in (SimpleFINTransactionRow, SimpleFINAccountRow, ManualAssetRow,
                  ActivityRow, AccountRow, WriteReceiptRow):
        for row in session.exec(select(model)).all():
            session.delete(row)
        session.commit()
    for model in (CategoryRuleRow, FlowRuleRow):
        for row in session.exec(select(model).where(model.source == "user")).all():
            session.delete(row)
    session.commit()


def key():
    return {"Idempotency-Key": uuid4().hex}


def spend(session, *rows):
    """(description, category, manual) → transactions."""
    acct = SimpleFINAccountRow(
        simplefin_id=uuid4().hex, name="Card", org="Bank", kind="credit_card",
        balance=0, currency="USD",
    )
    session.add(acct)
    session.commit()
    out = []
    for desc, category, manual in rows:
        tx = SimpleFINTransactionRow(
            simplefin_id=uuid4().hex, account_id=acct.id, posted=now_local().replace(tzinfo=None),
            amount=-10.0, description=desc, category=category, category_manual=manual,
        )
        session.add(tx)
        out.append(tx)
    session.commit()
    return [t.id for t in out]


def state(session, ids):
    session.expire_all()
    return [(session.get(SimpleFINTransactionRow, i).category,
             session.get(SimpleFINTransactionRow, i).category_manual) for i in ids]


# ------------------------------------------------------------------ receipts

ASSET = {"name": "Boat", "type": "other", "value": 9000, "as_of": str(today_local())}


def test_a_repeated_create_answers_the_same_and_adds_nothing(client, session):
    k = key()
    a = client.post("/api/manual-assets", json=ASSET, headers=k)
    b = client.post("/api/manual-assets", json=ASSET, headers=k)
    assert (a.status_code, b.status_code) == (201, 201)
    assert a.json() == b.json()
    assert len(session.exec(select(ManualAssetRow)).all()) == 1
    # without the header, or with another, it is another one
    client.post("/api/manual-assets", json=ASSET)
    client.post("/api/manual-assets", json=ASSET, headers=key())
    session.expire_all()
    assert len(session.exec(select(ManualAssetRow)).all()) == 3


def test_the_same_request_twice_at_once_is_saved_once(client, session):
    from concurrent.futures import ThreadPoolExecutor
    k = key()
    with ThreadPoolExecutor(4) as pool:
        answers = list(pool.map(
            lambda _: client.post("/api/manual-assets", json=ASSET, headers=k), range(4)))
    assert {a.status_code for a in answers} == {201}
    assert len({a.json()["id"] for a in answers}) == 1
    assert len(session.exec(select(ManualAssetRow)).all()) == 1


def test_every_row_with_an_id_tells_its_age(client):
    made = client.post("/api/manual-assets", json=ASSET).json()
    listed = client.get("/api/manual-assets").json()[0]
    assert made["created_at"] and made["created_at"] == listed["created_at"]
    rule = client.post("/api/flow-rules", json={"pattern": "zz", "flow": "transfer"}).json()
    assert rule["created_at"] in [r["created_at"] for r in client.get("/api/flow-rules").json()]
    cat = client.post("/api/simplefin/category-rules", json={"pattern": "zz", "category": "kids"}).json()
    assert cat["created_at"] in [r["created_at"] for r in client.get("/api/simplefin/category-rules").json()]


def test_a_repeat_says_so_and_never_names_a_row_made_later(client):
    k = key()
    first = client.post("/api/manual-assets", json=ASSET, headers=k)
    again = client.post("/api/manual-assets", json=ASSET, headers=k)
    assert "x-replayed" not in first.headers and again.headers["x-replayed"] == "1"
    client.delete(f"/api/manual-assets/{first.json()['id']}")
    other = client.post("/api/manual-assets", json={**ASSET, "name": "Other"}).json()
    assert other["id"] == first.json()["id"]  # SQLite gives the id away again
    assert client.post("/api/manual-assets", json=ASSET, headers=k).status_code == 410


def test_a_refused_write_leaves_no_receipt(client, session):
    k = key()
    bad = {"pattern": "(", "category": "kids"}
    assert client.post("/api/simplefin/category-rules", json=bad, headers=k).status_code == 400
    assert session.get(WriteReceiptRow, k["Idempotency-Key"]) is None
    good = client.post("/api/simplefin/category-rules", json={**bad, "pattern": "zz"}, headers=k)
    assert good.status_code == 201


def test_a_key_belongs_to_one_request(client):
    k = key()
    assert client.post("/api/manual-assets", json=ASSET, headers=k).status_code == 201
    r = client.post("/api/flow-rules", json={"pattern": "zz", "flow": "transfer"}, headers=k)
    assert r.status_code == 422


def test_a_repeated_exclude_gives_the_pair_id_also_during_a_sync(client, session):
    acct = AccountRow(snaptrade_id=uuid4().hex, name="B")
    session.add(acct)
    session.commit()
    act = ActivityRow(
        snaptrade_id=uuid4().hex, account_id=acct.id, trade_date=today_local(),
        type="WITHDRAWAL", amount=-5.0, description="x",
    )
    session.add(act)
    session.commit()
    k = key()
    first = client.post(f"/api/activities/{act.id}/exclude", headers=k)
    assert first.status_code == 200
    with sync_lock:
        again = client.post(f"/api/activities/{act.id}/exclude", headers=k)
    assert again.json() == first.json()
    assert client.post(f"/api/activities/{act.id}/exclude", headers=key()).status_code == 409


# ------------------------------------------------------------------ categories in a batch

def test_batch_sets_all_or_none_and_can_put_back_a_rules_choice(client, session):
    ids = spend(session, ("A", "dining", False), ("B", None, False), ("C", "kids", True))
    r = client.post("/api/simplefin/transactions/categories", json={
        "rows": [{"id": i, "category": " Gifts "} for i in ids]})
    assert [x["applied"] for x in r.json()["rows"]] == [True] * 3
    assert state(session, ids) == [("gifts", True)] * 3
    missing = client.post("/api/simplefin/transactions/categories", json={
        "rows": [{"id": ids[0], "category": "pets"}, {"id": 10**9, "category": "pets"}]})
    assert missing.status_code == 404
    assert state(session, ids) == [("gifts", True)] * 3
    mine = {"category": "gifts", "manual": True}
    back = [{"id": ids[0], "category": "dining", "manual": False, "expect": mine},
            {"id": ids[1], "category": None, "manual": False, "expect": mine},
            {"id": ids[2], "category": "kids", "manual": True, "expect": mine}]
    client.post("/api/simplefin/transactions/categories", json={"rows": back})
    assert state(session, ids) == [("dining", False), (None, False), ("kids", True)]
    # nothing is as expected any more: a repeat changes nothing
    r = client.post("/api/simplefin/transactions/categories", json={"rows": back})
    assert [x["applied"] for x in r.json()["rows"]] == [False] * 3
    assert state(session, ids) == [("dining", False), (None, False), ("kids", True)]


def test_an_undo_skips_rows_changed_since_or_gone(client, session):
    ids = spend(session, ("A", "pets", True), ("B", "gifts", True))
    r = client.post("/api/simplefin/transactions/categories", json={"rows": [
        {"id": i, "category": None, "manual": False,
         "expect": {"category": "gifts", "manual": True}} for i in [*ids, 10**9]]})
    assert r.status_code == 200
    assert state(session, ids) == [("pets", True), (None, False)]


# ------------------------------------------------------------------ rules

def test_a_limited_run_leaves_other_rows_alone(client, session):
    ids = spend(session, ("zzgrocer 1", "kids", False), ("zzmobile", None, False), ("zzmobile", "pets", True))
    client.post("/api/simplefin/category-rules", json={"pattern": "zzmobile", "category": "gifts"})
    k = key()
    r = client.post("/api/simplefin/categorize", json={"tx_ids": ids[1:]}, headers=k).json()
    assert r["rows"] == [{"id": ids[1], "was": None, "category": "gifts"}]
    assert state(session, ids) == [("kids", False), ("gifts", False), ("pets", True)]
    # asked again after a lost answer: what it changed, not "nothing"
    assert client.post("/api/simplefin/categorize", json={"tx_ids": ids[1:]}, headers=k).json() == r
    # a run over everything still clears what no rule explains
    client.post("/api/simplefin/categorize")
    assert state(session, ids)[0] == (None, False)


def test_a_rule_put_back_keeps_its_place(client, session):
    make = lambda p, c, **o: client.post("/api/simplefin/category-rules", json={"pattern": p, "category": c, **o}).json()  # noqa: E731
    a, b = make("zzgreen zzgrocer", "kids"), make("zzgrocer", "gifts")
    (tx,) = spend(session, ("zzgreen zzgrocer", "kids", False))
    client.delete(f"/api/simplefin/category-rules/{a['id']}")
    # the newest is deleted as well, so ids are reused
    client.delete(f"/api/simplefin/category-rules/{b['id']}")
    back_b = make("zzgrocer", "gifts", created_at=b["created_at"])
    back_a = make("zzgreen zzgrocer", "kids", created_at=a["created_at"])
    assert back_b["id"] == a["id"] and back_a["id"] == b["id"]
    client.post("/api/simplefin/categorize")
    assert state(session, [tx]) == [("kids", False)]
    mine = [r["pattern"] for r in client.get("/api/simplefin/category-rules").json() if r["source"] == "user"]
    assert mine == ["zzgreen zzgrocer", "zzgrocer"]


def test_a_new_rule_cannot_date_itself_ahead_nor_call_itself_shipped(client):
    r = client.post("/api/simplefin/category-rules", json={
        "pattern": "zz", "category": "kids", "created_at": "2999-01-01T00:00:00", "source": "default"}).json()
    assert r["source"] == "user" and r["created_at"] < "2900"


def test_a_shipped_rule_deleted_and_put_back_is_shipped_once(client, session):
    old = client.get("/api/simplefin/category-rules").json()[0]
    assert old["source"] == "default"
    client.delete(f"/api/simplefin/category-rules/{old['id']}")
    body = {k: old[k] for k in ("pattern", "category", "priority", "created_at", "source")}
    one = client.post("/api/simplefin/category-rules", json=body).json()
    two = client.post("/api/simplefin/category-rules", json=body).json()
    assert one["id"] == two["id"] and one["source"] == "default"
    assert one["created_at"] == old["created_at"]


def test_editing_a_rule_keeps_id_and_age_and_a_bad_pattern_changes_nothing(client):
    a = client.post("/api/simplefin/category-rules", json={"pattern": "zza", "category": "kids"}).json()
    bad = client.patch(f"/api/simplefin/category-rules/{a['id']}", json={"pattern": "(?<shop>zz)", "category": "kids"})
    assert bad.status_code == 400
    ok = client.patch(f"/api/simplefin/category-rules/{a['id']}", json={"pattern": "zzb", "category": "Pets", "priority": 7}).json()
    assert (ok["id"], ok["created_at"], ok["pattern"], ok["category"], ok["priority"]) == (a["id"], a["created_at"], "zzb", "pets", 7)
    assert client.patch("/api/simplefin/category-rules/999999", json={"pattern": "z", "category": "z"}).status_code == 404


def test_a_flow_rule_put_back_keeps_its_place(client, session):
    make = lambda p, f, **o: client.post("/api/flow-rules", json={"pattern": p, "flow": f, **o}).json()  # noqa: E731
    a, b = make("zzgreen grocer", "transfer"), make("grocer", "fees")
    client.delete(f"/api/flow-rules/{a['id']}")
    back = make("zzgreen grocer", "transfer", created_at=a["created_at"])
    assert back["created_at"] == a["created_at"]
    order = [r["pattern"] for r in client.get("/api/flow-rules").json() if r["source"] == "user"]
    assert order == ["zzgreen grocer", "grocer"]
    from backend.app.engine.cashclass import compile_flow_rules, match_flow_rule
    session.expire_all()
    compiled = compile_flow_rules(session.exec(select(FlowRuleRow)).all())
    assert match_flow_rule("ZZGREEN GROCER 12", -5.0, compiled) == "transfer"
    # an unsaved candidate of equal priority still comes last
    saved = session.exec(select(FlowRuleRow)).all()
    candidate = FlowRuleRow(pattern="zzgreen", flow="income", applies_to="any", priority=50)
    assert match_flow_rule("ZZGREEN GROCER 12", 5.0, compile_flow_rules([candidate, *saved])) == "transfer"


def test_undoing_an_edit_of_a_shipped_flow_rule_is_exact(client, session, monkeypatch):
    from backend.app.api import routes
    priority, pattern, flow, applies_to, note = shipped = (10, "acmeco payrun", "income", "inflow", "Pay")
    monkeypatch.setattr(routes, "DEFAULT_FLOW_RULES", [shipped])
    row = FlowRuleRow(pattern=pattern, flow=flow, applies_to=applies_to,
                      priority=priority, source="default", note=note)
    session.add(row)
    session.commit()
    old = next(r for r in client.get("/api/flow-rules").json() if r["id"] == row.id)
    body = {k: old[k] for k in ("pattern", "flow", "applies_to", "priority", "note")}
    path = f"/api/flow-rules/{old['id']}"
    assert client.patch(path, json={**body, "priority": 9}).json()["source"] == "user"
    assert client.patch(path, json={**body, "source": "default"}).json() == old
    client.delete(path)


# ------------------------------------------------------------------ merchant hints

def test_merchant_hints_come_from_a_private_file_or_not_at_all(client, tmp_path, monkeypatch):
    path = tmp_path / "hints.json"
    monkeypatch.setenv("FINANCE_MERCHANT_HINTS", str(path))
    assert client.get("/api/merchant-hints").json() == {}
    path.write_text('{"cities": ["Little Nowhere"]}')
    assert client.get("/api/merchant-hints").json() == {"cities": ["Little Nowhere"]}
    for bad in ("not json", "[1]", '{"a": "%s"}' % ("x" * 600_000)):
        path.write_text(bad)
        assert client.get("/api/merchant-hints").json() == {}


# ------------------------------------------------------------------
# A DELETE (or PATCH) meets only the row it is about: SQLite gives the id of a
# deleted newest row to the next one.
# ------------------------------------------------------------------

def made(client, session, kind, n):
    """(path, row) of a new thing of this kind."""
    path, body = {
        "asset": ("/api/manual-assets", {"name": f"A{n}", "type": "car", "value": n, "as_of": today_local().isoformat()}),
        "category": ("/api/simplefin/category-rules", {"pattern": f"zz{n}", "category": "kids"}),
        "flow": ("/api/flow-rules", {"pattern": f"zz{n}", "flow": "transfer"}),
    }[kind]
    r = client.post(path, json=body)
    assert r.status_code == 201, r.text
    return path, r.json()


EDIT = {
    "asset": {"value": 7},
    "category": {"pattern": "zz7", "category": "gifts"}, "flow": {"pattern": "zz7", "flow": "fees"},
}
KINDS = sorted(EDIT)


def rows_of(client, kind):
    return client.get({"asset": "/api/manual-assets", "category": "/api/simplefin/category-rules", "flow": "/api/flow-rules"}[kind]).json()


@pytest.mark.parametrize("kind", KINDS)
def test_a_delete_sent_twice_deletes_once(client, session, kind):
    path, a = made(client, session, kind, 11)
    k = key()
    assert client.delete(f"{path}/{a['id']}", headers=k).status_code == 204
    _, b = made(client, session, kind, 22)
    assert b["id"] == a["id"]
    again = client.delete(f"{path}/{a['id']}", headers=k)
    assert again.status_code == 204 and again.headers.get("X-Replayed") == "1"
    assert any(r["id"] == b["id"] for r in rows_of(client, kind))
    # without a key it is a request of its own
    assert client.delete(f"{path}/{b['id']}").status_code == 204
    assert not any(r["id"] == b["id"] for r in rows_of(client, kind))


@pytest.mark.parametrize("kind", KINDS)
def test_a_delete_of_something_gone_keeps_no_receipt(client, session, kind):
    path, a = made(client, session, kind, 11)
    client.delete(f"{path}/{a['id']}")
    k = key()
    assert client.delete(f"{path}/{a['id']}", headers=k).status_code == 404
    _, b = made(client, session, kind, 22)
    assert client.delete(f"{path}/{b['id']}", headers={**k, "X-Created-At": a["created_at"]}).status_code == 404
    assert any(r["id"] == b["id"] for r in rows_of(client, kind))


@pytest.mark.parametrize("kind", KINDS)
def test_a_key_is_for_one_request(client, session, kind):
    path, a = made(client, session, kind, 11)
    _, b = made(client, session, kind, 22)
    k = key()
    assert client.delete(f"{path}/{a['id']}", headers=k).status_code == 204
    assert client.delete(f"{path}/{b['id']}", headers=k).status_code == 422
    assert any(r["id"] == b["id"] for r in rows_of(client, kind))


@pytest.mark.parametrize("kind", KINDS)
def test_a_row_is_known_by_its_age_too(client, session, kind):
    path, a = made(client, session, kind, 11)
    born = {"X-Created-At": a["created_at"]}
    assert client.patch(f"{path}/{a['id']}", json=EDIT[kind], headers=born).status_code == 200
    client.delete(f"{path}/{a['id']}", headers=born)
    _, b = made(client, session, kind, 22)
    assert b["id"] == a["id"] and b["created_at"] != a["created_at"]
    before = [r for r in rows_of(client, kind) if r["id"] == b["id"]]
    assert client.patch(f"{path}/{a['id']}", json=EDIT[kind], headers=born).status_code == 404
    assert client.delete(f"{path}/{a['id']}", headers=born).status_code == 404
    if kind == "asset":
        assert client.post(f"{path}/{a['id']}/refresh", headers=born).status_code == 404
    assert [r for r in rows_of(client, kind) if r["id"] == b["id"]] == before
    # the age as another zone writes it is the same age
    at = b["created_at"] + "+00:00" if not b["created_at"].endswith("Z") else b["created_at"]
    assert client.delete(f"{path}/{b['id']}", headers={"X-Created-At": at}).status_code == 204


def test_an_age_that_is_none_is_refused(client):
    assert client.delete("/api/flow-rules/1", headers={"X-Created-At": "yesterday"}).status_code == 422


def test_a_delete_still_makes_the_first_answer_of_its_row_unusable(client):
    k = key()
    body = {"pattern": "zz11", "flow": "transfer"}
    a = client.post("/api/flow-rules", json=body, headers=k).json()
    client.delete(f"/api/flow-rules/{a['id']}", headers=key())
    assert client.post("/api/flow-rules", json=body, headers=k).status_code == 410
