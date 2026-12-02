from __future__ import annotations

import asyncio
import logging
import smtplib
import ssl
from email.message import EmailMessage
from typing import Any

from agent.clients.user import UserClient
from agent.store import strategies as store
from shared.db import Connectable
from shared.settings import settings

log = logging.getLogger(__name__)


def send(to: str, title: str, body: str, identity: int) -> None:
    message = EmailMessage()
    message["From"], message["To"], message["Subject"] = settings.smtp_from, to, title
    message["Message-ID"] = f"<strategy-{identity}@super-trading>"
    message.set_content(body)
    context = ssl.create_default_context()
    if settings.smtp_port == 465:
        client: Any = smtplib.SMTP_SSL(
            settings.smtp_host, settings.smtp_port, timeout=10, context=context
        )
    else:
        client = smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=10)
        client.starttls(context=context)
    with client:
        if settings.smtp_username:
            client.login(settings.smtp_username, settings.smtp_password)
        client.send_message(message)


async def deliver_one(pool: Connectable, user: UserClient) -> bool:
    delivery = await store.one(
        pool,
        "UPDATE trade_agent_delivery SET attempts=attempts+1,"
        "next_attempt_at=now()+interval '2 minutes' WHERE id=(SELECT id "
        "FROM trade_agent_delivery WHERE status='pending' AND next_attempt_at<=now() "
        "AND attempts<5 AND created_at>now()-interval '24 hours' "
        "ORDER BY id LIMIT 1 FOR UPDATE SKIP LOCKED) RETURNING *",
        (),
    )
    if not delivery:
        return False
    did = delivery["id"]
    try:
        row = await store.one(
            pool,
            "SELECT e.strategy_id,e.result,s.name,s.email_enabled,s.status "
            "FROM trade_agent_strategy_execution e "
            "JOIN trade_agent_strategy s ON s.id=e.strategy_id "
            "WHERE e.id=%s",
            (delivery["execution_id"],),
        )
        contact = await user.notification_contact(delivery["user_id"], f"delivery-{did}")
        if (
            not row
            or not row["email_enabled"]
            or row["status"] == "archived"
            or not contact.get("emailVerified")
            or contact.get("emailVersion") != delivery["contact_version"]
        ):
            await store.one(
                pool,
                "UPDATE trade_agent_delivery SET status='cancelled' WHERE id=%s RETURNING id",
                (did,),
            )
            return True
        if not settings.mail_available:
            raise ValueError("mail unavailable")
        report = row["result"] or {}
        body = report.get("summary", "分析运行状态更新") + "\n\n" + report.get("answer", "")
        body += (
            f"\n\n{settings.public_url.rstrip('/')}/strategies/{row['strategy_id']}"
            f"/runs/{delivery['execution_id']}"
        )
        await asyncio.to_thread(send, contact["email"], row["name"], body, did)
        await store.one(
            pool,
            "UPDATE trade_agent_delivery SET status='sent',error=NULL WHERE id=%s RETURNING id",
            (did,),
        )
    except Exception:
        terminal = delivery["attempts"] >= 5
        await store.one(
            pool,
            "UPDATE trade_agent_delivery SET status=%s,error=%s,"
            "next_attempt_at=now()+(%s * interval '1 minute') WHERE id=%s RETURNING id",
            (
                "failed" if terminal else "pending",
                "邮件投递失败",
                min(120, 2 ** delivery["attempts"]),
                did,
            ),
        )
    return True


async def mail_worker(pool: Connectable, user: UserClient) -> None:
    while True:
        try:
            await store.many(
                pool,
                "UPDATE trade_agent_delivery SET status='failed',"
                "error='邮件投递超过重试期限' WHERE status='pending' "
                "AND (attempts>=5 OR created_at<=now()-interval '24 hours') RETURNING id",
                (),
            )
            if await deliver_one(pool, user):
                continue
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            log.error("mail worker failed: %s", type(exc).__name__)
        await asyncio.sleep(5)
