"""Конкурирующие клиентские переходы на SQLite не восстанавливают отменённое предложение."""
from concurrent.futures import ThreadPoolExecutor, TimeoutError
from threading import Event

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

import app.main as main
from app.portfolio import lock_borrower
from helpers import auth, submit


def test_accept_and_decline_cannot_restore_cancelled_offer(settings, monkeypatch):
    with TestClient(main.create_app(settings)) as client:
        headers = auth(client)
        url, _ = submit(client, headers)
        entered, release = Event(), Event()
        original = main.lock_borrower

        def pause_before_capacity(session, inn):
            entered.set()
            assert release.wait(5)
            return original(session, inn)

        monkeypatch.setattr(main, "lock_borrower", pause_before_capacity)
        with ThreadPoolExecutor(max_workers=2) as pool:
            accept = pool.submit(client.post, url + "/accept", headers=headers)
            try:
                assert entered.wait(5)
                decline = pool.submit(client.post, url + "/decline", headers=headers)
                try:
                    # До исправления отмена завершается, пока accept держит устаревший approved.
                    # После исправления она ждёт транзакцию accept и затем читает signing.
                    decline.result(timeout=0.5)
                except TimeoutError:
                    pass
            finally:
                release.set()
            assert accept.result(timeout=5).status_code in (200, 409)
            assert decline.result(timeout=5).status_code == 200
        saved = client.get(url, headers=headers).json()
        assert saved["status"] == "cancelled"
        assert saved["events"][-1]["status"] == "cancelled"


def test_busy_database_does_not_silently_skip_borrower_lock(settings):
    engine = create_engine(settings.database_url, connect_args={"timeout": 0.01})
    try:
        with Session(engine) as first, Session(engine) as second:
            lock_borrower(first, "1699900019")
            lock_borrower(first, "1699900019")  # повтор в той же транзакции разрешён
            with pytest.raises(OperationalError, match="locked"):
                lock_borrower(second, "1699900019")
    finally:
        engine.dispose()
