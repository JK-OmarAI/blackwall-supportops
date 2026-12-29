import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import json
import uuid

import pytest
from fastapi.testclient import TestClient
from psycopg.conninfo import conninfo_to_dict

from core import connect
from main import app

HEADERS = {"X-Ops-Key": os.environ["OPS_KEY"]}


@pytest.fixture()
def client(monkeypatch):
    assert conninfo_to_dict(os.environ["DATABASE_URL"])["dbname"].endswith("_test")
    monkeypatch.setenv("SEED_DEMO", "0")
    monkeypatch.setenv("RUN_WORKER", "0")
    with TestClient(app) as test:
        with connect() as db:
            db.execute("TRUNCATE events,audit,tickets,mailbox RESTART IDENTITY CASCADE")
        test.headers.update(HEADERS)
        yield test


def event():
    return uuid.uuid4().hex


def count(table):
    assert table in "events audit tickets,mailbox".replace(",", " ").split()
    with connect() as db:
        return db.execute("SELECT count(*) AS n FROM " + table).fetchone()["n"]


def test_workflow_contract():
    wf = json.loads(Path("n8n/intake.json").read_text())
    assert wf["active"] is False
    assert [n["type"].split(".")[-1] for n in wf["nodes"]] == ["webhook","httpRequest","respondToWebhook"]
    assert wf["nodes"][0]["parameters"]["authentication"] == "headerAuth"
    assert wf["nodes"][1]["parameters"]["genericAuthType"] == "httpHeaderAuth"
    assert wf["nodes"][1]["parameters"]["url"] == "http://api:8000/events"
    assert not any(n.get("credentials") for n in wf["nodes"])
    assert wf["settings"]["saveDataErrorExecution"] == "none"


def test_unauthorized(client):
    assert client.get("/board", headers={"X-Ops-Key":"bad"}).status_code == 403
    assert client.post("/events", json={}, headers={"X-Ops-Key":"bad"}).status_code == 403
    assert client.get("/health").status_code == 200
    assert "no-store" in client.get("/").headers["cache-control"]

def post(c,text="Need a refund",customer="AC-4500",**kw):
    payload=dict({"message":text,"channel":"email","customer":customer,"event_id":event()},**kw)
    return c.post("/events",json=payload)


def decide(c,action,ticket,revision=1,review=False,key=None):
    headers={"X-Approval-Key":os.environ["APPROVAL_KEY"]} if review else {}
    return c.post("/"+action,json={"ticket_id":ticket,"revision":revision,"event_id":key or event()},
                  headers=headers)


def test_sensitive_approval_and_replay(client):
    ticket=post(client).json()["id"]
    assert decide(client,"send",ticket).status_code==409 and count("mailbox")==0
    assert decide(client,"approve",ticket).status_code==403
    assert decide(client,"approve",ticket,review=True).status_code==200
    assert decide(client,"send",ticket).status_code==409
    k=event()
    for _ in range(2):
        assert decide(client,"send",ticket,2,key=k).json()["status"]=="sent"
    assert count("mailbox")==1
    assert client.get("/board").json()["metrics"]["on_time"]==1


def test_private_text_never_persisted_or_echoed(client):
    msg="Track delivery user@example.test 123456 secret-canary"
    r=post(client,msg)
    assert r.json()["status"]=="review"
    for body in (r.text,client.get("/board").text,post(client,msg,customer="not-a-demo").text):
        assert "secret-canary" not in body and "user@example" not in body
    with connect() as db:
        for table in ["events","tickets","audit"]:
            content=str(db.execute("SELECT * FROM "+table).fetchall())
            assert "secret-canary" not in content and "user@example" not in content


def test_semantic_duplicates_and_parallel_intake(client):
    with ThreadPoolExecutor(8) as pool:
        results=list(pool.map(lambda i:post(client,"Order  tracking" if i%2 else "order tracking",
                                            channel="email" if i%2 else "webhook"),range(8)))
    assert len({r.json()["id"] for r in results})==1
    assert sum(r.status_code==201 for r in results)==1
    assert count("tickets")==1
    assert post(client,"order tracking","AC-9999").status_code==201


def test_event_reuse_payload_change(client):
    k=event()
    assert post(client,event_id=k).status_code==201
    assert post(client,event_id=k).headers["X-Replay"]=="true"
    assert post(client,"Other question",event_id=k).status_code==409


def test_fallback_and_source(client,monkeypatch):
    monkeypatch.setenv("MODEL_MODE","offline")
    post(client,"login trouble")
    row=client.get("/board").json()["items"][0]
    assert row["classifier"]=="Rule fallback" and row["team"]=="Identity"
    assert row["priority"]=="Urgent" and row["status"]=="review"
    kb=json.loads(Path("knowledge.json").read_text())
    assert row["draft"]==next(a["reply"] for a in kb if a["id"]==row["article"])
    assert row["version"]=="1.0"


def test_model_cannot_override_review(client,monkeypatch):
    monkeypatch.setenv("MODEL_MODE","mock")
    monkeypatch.setattr("main.model_adapter",lambda features:"KB-407")
    for msg in ("refund for delivery","private question","service down","delete my data"):
        assert post(client,msg).json()["status"]=="review"
    assert count("mailbox")==0


def test_changed_knowledge_blocks_send(client):
    tid=post(client,"setup").json()["id"]
    with connect() as db:
        db.execute("UPDATE tickets SET draft='changed' WHERE id=%s",(tid,))
    assert decide(client,"send",tid).status_code==409 and count("mailbox")==0


def test_mailbox_outage_and_retry(client,monkeypatch):
    tid=post(client,"setup").json()["id"]
    key=event()
    monkeypatch.setenv("MAIL_MODE","offline")
    assert decide(client,"send",tid,key=key).status_code==503
    assert count("mailbox")==0
    monkeypatch.setenv("MAIL_MODE","mock")
    assert decide(client,"send",tid,key=key).status_code==200
    assert count("mailbox")==1


def test_concurrent_send_and_sla(client):
    ticket=post(client,"track delivery").json()["id"]
    with connect() as db:
        db.execute("UPDATE tickets SET due=now()-interval '10 minutes',opened=now()-interval '250 minutes'")
    assert client.get("/board").json()["metrics"]["overdue"]==1
    with ThreadPoolExecutor(6) as pool:
        results=list(pool.map(lambda _:decide(client,"send",ticket),range(6)))
    assert sum(r.status_code==200 for r in results)==1
    metrics=client.get("/board").json()["metrics"]
    assert metrics["overdue"]==0 and metrics["on_time"]==0 and metrics["average"]==250
    assert count("mailbox")==1
