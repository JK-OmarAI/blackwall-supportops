import hashlib
import hmac
import json
import os
import re
from datetime import datetime, timedelta, timezone
from typing import Literal

from fastapi import Depends, Header, HTTPException
from pydantic import Field

from core import ROOT, Event, application, connect, operator, require_key, transact

KB = {a["id"]: a for a in json.loads((ROOT / "knowledge.json").read_text("utf8"))}
RULES = [
    ("KB-501", r"\b(privacy|gdpr|personal data|data export|delete my|erasure)\b"),
    ("KB-101", r"\b(login|access|password|locked|compromised|security|hacked|reset|sign in|otp)\b"),
    ("KB-310", r"\b(outage|offline|unavailable|down|broken|503)\b"),
    ("KB-204", r"\b(refunds?|reimbursement|money back)\b"),
    ("KB-211", r"\b(billing|payment|card|invoice|charged?|dispute|cancel|bank|credit)\b"),
    ("KB-407", r"\b(track|tracking|order|shipping|delivery|shipment|parcel)\b"),
    ("KB-420", r"\b(setup|install|onboard|getting started)\b"),
]


class Intake(Event):
    customer: str = Field(pattern=r"^AC-[0-9]{4}$")
    channel: Literal["webhook", "email"] = "webhook"
    message: str = Field(min_length=3, max_length=3000)


class Decision(Event):
    ticket_id: int = Field(gt=0)
    revision: int = Field(gt=0)


def model_adapter(features):
    """Local simulation only. The adapter receives allowed article codes, never customer text."""
    mode = os.getenv("MODEL_MODE", "rules")
    if mode == "offline":
        raise TimeoutError
    if mode != "mock":
        raise ValueError
    return features[0] if features else "KB-900"


def classify(text):
    features = [code for code, pattern in RULES if re.search(pattern, text, re.I)]
    baseline = features[0] if features else "KB-900"
    source = "Rules"
    code = baseline
    if os.getenv("MODEL_MODE", "rules") != "rules":
        try:
            candidate = model_adapter(tuple(features))
            if not isinstance(candidate, str) or candidate not in features or candidate not in KB:
                raise ValueError
            code = baseline if KB[baseline]["sensitive"] else candidate
            source = "Model mock"
        except (TimeoutError, ConnectionError, ValueError, OSError):
            source = "Rule fallback"
    article = KB[code]
    # Unrecognized content, mixed intent, and sensitive indicators always require review.
    guard = bool(re.search(r"@|\d{5}|(?:token|fraud|legal|account|secret|urgent|delete|identity)", text, re.I))
    review = article["sensitive"] or len(features) != 1 or guard
    return article, source, review


def intake(db, c, opened=None):
    now = opened or datetime.now(timezone.utc)
    normalized = " ".join(c.message.casefold().split())
    fingerprint = hmac.new(os.environ["OPS_KEY"].encode(), (c.customer + ":" + normalized).encode(),
                           hashlib.sha256).hexdigest()
    db.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,3))", (fingerprint,))
    prior = db.execute("""SELECT id FROM tickets WHERE fingerprint=%s AND opened>=%s
                          ORDER BY opened DESC LIMIT 1""", (fingerprint, now - timedelta(minutes=30))).fetchone()
    if prior:
        return 200, {"id": prior["id"], "duplicate": True}
    a, method, review = classify(normalized)
    row = db.execute("""INSERT INTO tickets(customer,channel,fingerprint,category,priority,team,classifier,
               article,version,source,draft,opened,due,sensitive,status)
               VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id,status""",
                     (c.customer, c.channel, fingerprint, a["title"], a["priority"], a["team"], method,
                      a["id"], a["version"], a["policy"], a["reply"], now,
                      now + timedelta(minutes=a["minutes"]), review, "review" if review else "ready")).fetchone()
    return 201, row


def deliver(db, row):
    """Replace only with an adapter honoring a ticket-scoped idempotency key."""
    if os.getenv("MAIL_MODE", "mock") != "mock":
        raise HTTPException(503, "Mailbox unavailable. Retry the same event later.")
    db.execute("INSERT INTO mailbox(ticket,article,body) VALUES (%s,%s,%s)",
               (row["id"], row["article"], row["draft"]))


def transition(db, decision, approval):
    row = db.execute("SELECT * FROM tickets WHERE id=%s FOR UPDATE", (decision.ticket_id,)).fetchone()
    if not row:
        raise HTTPException(404, "Unknown ticket")
    if row["revision"] != decision.revision or row["status"] == "sent":
        return 409, {"id": row["id"], "detail": "Ticket changed. Refresh the queue."}
    article = KB.get(row["article"])
    if not article or (row["draft"], row["version"], row["source"]) != (
            article["reply"], article["version"], article["policy"]):
        return 409, {"id": row["id"], "detail": "Knowledge changed. Recheck the source."}
    if approval:
        if row["status"] != "review":
            return 409, {"id": row["id"], "detail": "No review pending"}
        sql = "UPDATE tickets SET status='ready',approved=now(),revision=revision+1 WHERE id=%s"
    else:
        if row["status"] != "ready" or ((row["sensitive"] or article["sensitive"]) and not row["approved"]):
            return 409, {"id": row["id"], "detail": "Human approval required"}
        deliver(db, row)
        sql = "UPDATE tickets SET status='sent',sent=now(),revision=revision+1 WHERE id=%s"
    return 200, db.execute(sql+" RETURNING id,status,revision", (row["id"],)).fetchone()


def seed(db):
    if db.execute("SELECT 1 FROM tickets LIMIT 1").fetchone():
        return
    now = datetime.now(timezone.utc)
    examples = [("My account is locked", 42), ("I need a refund", 73), ("Service is down", 9),
                ("Duplicate payment", 41), ("Privacy request", 4), ("Track my shipment", 135),
                ("How do I install?", 76), ("Need guidance", 18), ("Order tracking", 180),
                ("Setup checklist", 123), ("Delivery tracking", 360)]
    for i, (text, age) in enumerate(examples):
        _, data = intake(db, Intake(event_id=f"fixture-{i}", customer=f"AC-{2148+37*i}",
                            channel="email" if i % 2 else "webhook", message=text),
                         now - timedelta(minutes=age))
        if i >= 8:
            ticket = data["id"]
            db.execute("""INSERT INTO mailbox(ticket,article,body,delivered)
                     SELECT id,article,draft,opened+interval '25 minutes' FROM tickets WHERE id=%s""", (ticket,))
            db.execute("""UPDATE tickets SET status='sent',sent=opened+interval '25 minutes',
                          revision=2 WHERE id=%s""", (ticket,))


app = application("SupportOps", seed)


@app.post("/events", dependencies=[Depends(operator)])
def create(item: Intake):
    return transact(item, intake)


@app.post("/approve", dependencies=[Depends(operator)])
def approve(item: Decision, x_approval_key: str = Header("")):
    require_key("APPROVAL_KEY", x_approval_key)
    if os.environ["APPROVAL_KEY"] == os.environ["OPS_KEY"]:
        raise HTTPException(403, "Configure a separate reviewer key")
    return transact(item, lambda db, c: transition(db, c, True), "approve")


@app.post("/send", dependencies=[Depends(operator)])
def send(item: Decision):
    return transact(item, lambda db, c: transition(db, c, False), "send")


@app.get("/board", dependencies=[Depends(operator)])
def board():
    with connect() as db:
        items = db.execute("""SELECT id,customer,channel,team,priority,category,status,article,version,source,
            draft,opened,due,approved,sent,revision,classifier,sensitive,
            ceil(extract(epoch FROM (due-coalesce(sent,now())))/60)::int AS remaining,
            due<coalesce(sent,now()) AS late FROM tickets ORDER BY sent IS NOT NULL,due,id""").fetchall()
        metrics = db.execute("""SELECT count(*) FILTER (WHERE sent IS NULL) AS pending,
            count(*) FILTER(WHERE sent IS NULL AND due<now()) AS overdue,
            count(*) FILTER(WHERE status='review') AS reviews,
            count(sent) AS replied,
            count(*) FILTER (WHERE sent<=due) AS on_time,
            round(avg(extract(epoch FROM (sent-opened))/60))::int AS average FROM tickets""").fetchone()
        return {"items": items, "metrics": metrics}
