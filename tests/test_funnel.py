"""The sales funnel (funnel.py): the WhatsApp and its consent at sign-up, what n8n reads about each client, the
emails it has the Mirror send, and the ways out (the email's link, SAIR on WhatsApp, the client's own settings)."""
import datetime
import os
import uuid

import pytest

os.environ["HUB_HEALTH_URL"] = "http://127.0.0.1:9/health"
os.environ["HUB_EVENTS_URL"] = "tcp://127.0.0.1:9"

from fastapi.testclient import TestClient  # noqa: E402

import database  # noqa: E402
import funnel  # noqa: E402
import mailer  # noqa: E402
import models  # noqa: E402
import server  # noqa: E402
from test_clients import fresh_limits  # noqa: E402,F401
from test_marketplace import published  # noqa: E402
from test_privacy import give_license, user_of  # noqa: E402

KEY = "chave-do-funil-para-testes"


@pytest.fixture(scope="module")
def client():
    with TestClient(server.app) as c:
        yield c


@pytest.fixture
def key(monkeypatch):
    monkeypatch.setenv("FUNNEL_API_KEY", KEY)
    return {"X-Funnel-Key": KEY}


@pytest.fixture
def outbox(monkeypatch):
    sent = []
    monkeypatch.setattr(mailer, "enabled", lambda: True)
    monkeypatch.setattr(mailer, "send", lambda to, subject, body: sent.append((to, subject, body)))
    return sent


def sign_up(client, **extra):
    email = f"{uuid.uuid4().hex[:10]}@funil.com"
    r = client.post("/register", json={"terms_accepted": True, "email": email, "password": "s3nha-forte",
                                       "name": "Maria Souza", **extra})
    assert r.status_code == 200, r.text
    return email, {"Authorization": f"Bearer {r.json()['access_token']}"}


def snapshot_of(client, key, email):
    r = client.get("/integrations/funnel/users", headers=key)
    assert r.status_code == 200, r.text
    return next(u for u in r.json()["users"] if u["email"] == email)


# --- The phone ---

@pytest.mark.parametrize("raw,digits", [
    ("(11) 91234-5678", "5511912345678"),
    ("11 3456-7890", "551134567890"),
    ("+55 11 91234-5678", "5511912345678"),
    ("+351 912 345 678", "351912345678"),
    ("", None), (None, None),
])
def test_clean_phone(raw, digits):
    assert funnel.clean_phone(raw) == digits


@pytest.mark.parametrize("raw", ["1234", "(11) 1234", "+55 11 1234-56", "abc"])
def test_clean_phone_refuses_what_is_not_a_phone(raw):
    with pytest.raises(ValueError):
        funnel.clean_phone(raw)


def test_phone_variants_cover_the_ninth_digit():
    assert funnel.phone_variants("5511912345678") == ["5511912345678", "551112345678"]
    assert funnel.phone_variants("551112345678") == ["551112345678", "5511912345678"]


# --- Sign-up ---

def test_sign_up_keeps_the_whatsapp_and_the_consent(client):
    email, headers = sign_up(client, phone="(11) 91234-5678", whatsapp_opt_in=True)
    user = user_of(email)
    assert user.phone == "5511912345678" and user.whatsapp_opt_in_at is not None
    me = client.get("/me", headers=headers).json()
    assert me["phone"] == "5511912345678" and me["whatsapp_opt_in"] is True and me["funnel_emails"] is True


def test_a_phone_without_the_box_is_no_consent(client):
    email, _ = sign_up(client, phone="11912345678")
    assert user_of(email).whatsapp_opt_in_at is None


def test_the_box_without_a_phone_is_no_consent(client):
    email, _ = sign_up(client, whatsapp_opt_in=True)
    assert user_of(email).whatsapp_opt_in_at is None


def test_sign_up_refuses_a_bad_phone(client):
    r = client.post("/register", json={"terms_accepted": True, "email": f"{uuid.uuid4().hex[:8]}@funil.com",
                                       "password": "s3nha-forte", "phone": "1234"})
    assert r.status_code == 422 and "DDD" in r.json()["detail"]


def test_the_client_changes_its_mind(client):
    email, headers = sign_up(client, phone="11912345678", whatsapp_opt_in=True)
    r = client.put("/me/contact", headers=headers, json={"phone": "11912345678", "whatsapp_opt_in": False, "funnel_emails": False})
    assert r.status_code == 200
    assert r.json()["whatsapp_opt_in"] is False and r.json()["funnel_emails"] is False
    user = user_of(email)
    assert user.whatsapp_opt_in_at is None and user.funnel_stopped_at is not None
    r = client.put("/me/contact", headers=headers, json={"phone": "(21) 98888-7777", "whatsapp_opt_in": True, "funnel_emails": True})
    assert r.json()["phone"] == "5521988887777" and r.json()["whatsapp_opt_in"] is True and r.json()["funnel_emails"] is True


# --- n8n's routes ---

def test_routes_do_not_exist_without_the_key(client, monkeypatch):
    monkeypatch.delenv("FUNNEL_API_KEY", raising=False)
    assert client.get("/integrations/funnel/users").status_code == 404


def test_a_wrong_key_is_refused(client, key):
    assert client.get("/integrations/funnel/users", headers={"X-Funnel-Key": "outra"}).status_code == 401
    assert client.get("/integrations/funnel/users").status_code == 401


def test_snapshot_of_a_new_lead(client, key):
    email, _ = sign_up(client, phone="11912345678")
    u = snapshot_of(client, key, email)
    assert u["stage"] == "lead" and u["first_name"] == "Maria"
    assert u["phone"] is None and u["whatsapp_opt_in"] is False  # No consent: the number does not go
    assert u["checkout_started_at"] is None and u["subscribed_at"] is None


def test_snapshot_gives_the_phone_with_consent(client, key):
    email, _ = sign_up(client, phone="11912345678", whatsapp_opt_in=True)
    u = snapshot_of(client, key, email)
    assert u["phone"] == "5511912345678" and u["whatsapp_opt_in"] is True


def test_snapshot_counts_the_official_lessons_watched(client, key):
    email, _ = sign_up(client)
    with database.SessionLocal() as db:
        module = models.EduModule(manager_id=None, title="Primeiros passos", audience="everyone", published=True, position=0)
        db.add(module)
        db.flush()
        lessons = [models.EduLesson(module_id=module.id, title=f"Aula {i}", published=True, position=i) for i in range(3)]
        db.add_all(lessons)
        db.flush()
        user = db.query(models.User).filter(models.User.email == email).one()
        db.add(models.EduProgress(user_id=user.id, lesson_id=lessons[0].id))
        db.commit()
    u = snapshot_of(client, key, email)
    assert u["lessons_done"] == 1 and u["lessons_total"] >= 3


def test_snapshot_of_a_subscriber_waiting_to_connect(client, key):
    email, _ = sign_up(client)
    lic_id, _ = give_license(email)
    with database.SessionLocal() as db:
        db.get(models.License, lic_id).client_mt5_login = None
        db.commit()
    u = snapshot_of(client, key, email)
    assert u["stage"] == "subscriber" and u["subscribed_at"] and u["pending_connection"] is True


def test_snapshot_of_a_client_whose_copy_ended(client, key):
    email, _ = sign_up(client)
    lic_id, _ = give_license(email)
    with database.SessionLocal() as db:
        lic = db.get(models.License, lic_id)
        lic.is_active, lic.revoked_at = False, datetime.datetime.utcnow()
        db.commit()
    u = snapshot_of(client, key, email)
    assert u["stage"] == "churned" and u["churned_at"]


def test_snapshot_sees_a_checkout_left_halfway(client, key):
    email, _ = sign_up(client)
    listing_id = published(client, title="Funil Teste")[3]["id"]
    with database.SessionLocal() as db:
        listing = db.get(models.Listing, listing_id)
        db.add(models.CheckoutLead(email=email, listing_id=listing.id, token=uuid.uuid4().hex, reminders=0,
                                   created_at=datetime.datetime.utcnow(), updated_at=datetime.datetime.utcnow()))
        db.commit()
        title = listing.title
    u = snapshot_of(client, key, email)
    assert u["checkout_started_at"] and u["checkout_listing"]["title"] == title


# --- Emails and the ways out ---

def test_email_goes_with_the_link_that_stops_it(client, key, outbox):
    email, _ = sign_up(client)
    uid = user_of(email).id
    r = client.post("/integrations/funnel/email", headers=key,
                    json={"user_id": uid, "subject": "Comece pelas aulas", "body": "Olá, Maria.\n\nAs aulas estão prontas."})
    assert r.json() == {"sent": True, "reason": "queued"}
    to, subject, body = outbox[-1]
    assert to == email and subject == "Comece pelas aulas"
    token = body.split("parar-emails?token=")[1].strip()
    assert client.post("/leads/stop", json={"token": token}).status_code == 200
    assert user_of(email).funnel_stopped_at is not None
    r = client.post("/integrations/funnel/email", headers=key, json={"user_id": uid, "subject": "De novo", "body": "x"})
    assert r.json() == {"sent": False, "reason": "stopped"}
    assert snapshot_of(client, key, email)["emails_stopped"] is True


def test_a_forged_stop_link_is_refused(client):
    email, _ = sign_up(client)
    uid = user_of(email).id
    assert client.post("/leads/stop", json={"token": f"f{uid}.{'0' * 32}"}).status_code == 404
    assert user_of(email).funnel_stopped_at is None


def test_no_email_to_who_is_not_a_client(client, key, outbox):
    r = client.post("/integrations/funnel/email", headers=key, json={"user_id": 999999, "subject": "x", "body": "x"})
    assert r.json() == {"sent": False, "reason": "no_user"} and not outbox


def test_subject_with_a_line_break_is_refused(client, key, outbox):
    email, _ = sign_up(client)
    before = len(outbox)  # The sign-up's own confirmation link
    r = client.post("/integrations/funnel/email", headers=key,
                    json={"user_id": user_of(email).id, "subject": "Oi\nBcc: x@y.com", "body": "x"})
    assert r.status_code == 422 and len(outbox) == before


def test_sair_on_whatsapp_takes_the_consent_back(client, key):
    email, _ = sign_up(client, phone="(11) 97777-6666", whatsapp_opt_in=True)
    # Meta's wa_id often comes without the ninth digit
    r = client.post("/integrations/funnel/whatsapp-optout", headers=key, json={"phone": "551177776666"})
    assert r.json() == {"accounts": 1}
    assert user_of(email).whatsapp_opt_in_at is None
    assert snapshot_of(client, key, email)["phone"] is None


def test_export_and_closure_cover_the_phone(client):
    email, headers = sign_up(client, phone="11912345678", whatsapp_opt_in=True)
    account = client.get("/me/export", headers=headers).json()["account"]
    assert account["phone"] == "5511912345678" and account["whatsapp_opt_in_at"]
    import privacy
    with database.SessionLocal() as db:
        user = db.query(models.User).filter(models.User.email == email).one()
        privacy.close(db, user, datetime.datetime.utcnow())
        assert user.phone is None and user.whatsapp_opt_in_at is None
        db.rollback()  # A closed account would count in the other suites' purge


def test_dates_with_a_zone_come_out_as_plain_utc():
    """Some production columns are timestamptz: the snapshot must still give n8n a date it can read."""
    aware = datetime.datetime(2026, 12, 9, 13, 12, 49, tzinfo=datetime.timezone(datetime.timedelta(hours=-3)))
    assert funnel._iso(aware) == "2026-12-09T16:12:49Z"
    assert funnel._iso(datetime.datetime(2026, 12, 9, 16, 12, 49, 123)) == "2026-12-09T16:12:49Z"
    assert funnel._utc(aware) < datetime.datetime(2026, 12, 9, 17)  # Compares with naive UTC without raising


def test_an_alert_goes_to_the_team_only(client, key, outbox):
    """A WhatsApp lead who asked for a person: the TDM_DEV accounts are told, clients are not."""
    dev_email, _ = sign_up(client)
    client_email, _ = sign_up(client)
    db = database.SessionLocal()
    try:
        db.query(models.User).filter(models.User.email == dev_email).update({"role": "TDM_DEV"})
        db.commit()
        team = db.query(models.User).filter(models.User.role == "TDM_DEV", models.User.status == "active",
                                            models.User.closed_at.is_(None)).count()
    finally:
        db.close()
    before = len(outbox)
    r = client.post("/integrations/funnel/alert", headers=key,
                    json={"subject": "Lead pediu atendimento", "body": "Telefone: 5511999999999"})
    assert r.status_code == 200 and r.json() == {"sent": team}
    to = [m[0] for m in outbox[before:]]
    assert dev_email in to and client_email not in to
    assert client.post("/integrations/funnel/alert", headers=key,
                       json={"subject": "Duas\nlinhas", "body": "x"}).status_code == 422
    assert client.post("/integrations/funnel/alert", json={"subject": "x", "body": "x"}).status_code == 401


# --- Where the client came from ---

def test_sign_up_keeps_the_campaign(client, key):
    email, _ = sign_up(client, origin={"source": "facebook", "medium": "paid", "campaign": "aulas-gratis",
                                       "fbclid": "IwAR0abc", "landing": "/cadastro", "referrer": "l.facebook.com",
                                       "unknown": "ignored", "content": "  video\n1  "})
    origin = snapshot_of(client, key, email)["origin"]
    assert origin == {"source": "facebook", "medium": "paid", "campaign": "aulas-gratis", "fbclid": "IwAR0abc",
                      "landing": "/cadastro", "referrer": "l.facebook.com", "content": "video 1"}


def test_sign_up_without_a_campaign(client, key):
    email, _ = sign_up(client)
    assert snapshot_of(client, key, email)["origin"] is None
    email, _ = sign_up(client, origin={"source": "", "medium": None, "campaign": True})
    assert snapshot_of(client, key, email)["origin"] is None


def test_origin_is_cut_to_size():
    out = funnel.clean_origin({"campaign": "x" * 500, "ad_id": 120211234567890123})
    assert out and '"ad_id": "120211234567890123"' in out and len(out) < 300
    assert funnel.clean_origin("not a dict") is None


# --- For the WhatsApp attendant ---

def test_contact_finds_the_account_by_its_whatsapp(client, key):
    email, _ = sign_up(client, phone="(11) 98765-4321")
    r = client.get("/integrations/funnel/contact", params={"phone": "5511987654321"}, headers=key)
    account = r.json()["account"]
    assert account["first_name"] == "Maria" and account["stage"] == "lead"
    assert "email" not in account and "phone" not in account
    # The number without the ninth digit, as WhatsApp sometimes sends it
    assert client.get("/integrations/funnel/contact", params={"phone": "551187654321"}, headers=key).json()["account"]
    assert client.get("/integrations/funnel/contact", params={"phone": "5511900000000"}, headers=key).json() == {"account": None}
    assert client.get("/integrations/funnel/contact", params={"phone": "5511987654321"}).status_code == 401


def test_knowledge_has_only_the_official_published_faq(client, key):
    db = database.SessionLocal()
    try:
        tag = uuid.uuid4().hex[:6]
        db.add_all([models.EduFaq(question=f"Oficial {tag}?", answer="Sim.", published=True, position=0),
                    models.EduFaq(question=f"Rascunho {tag}?", answer="Não.", published=False, position=1)])
        db.commit()
    finally:
        db.close()
    questions = [f["question"] for f in client.get("/integrations/funnel/knowledge", headers=key).json()["faq"]]
    assert f"Oficial {tag}?" in questions and f"Rascunho {tag}?" not in questions


def test_knowledge_lists_the_official_published_lessons(client, key):
    db = database.SessionLocal()
    try:
        tag = uuid.uuid4().hex[:6]
        module = models.EduModule(title=f"Módulo {tag}", published=True, position=9999)
        db.add(module)
        db.flush()
        module_id = module.id
        db.add_all([models.EduLesson(module_id=module.id, title=f"Aula {tag}", published=True, position=0),
                    models.EduLesson(module_id=module.id, title=f"Rascunho {tag}", published=False, position=1)])
        db.commit()
    finally:
        db.close()
    try:
        lessons = client.get("/integrations/funnel/knowledge", headers=key).json()["lessons"]
        titles = [l["title"] for l in lessons]
        assert f"Aula {tag}" in titles and f"Rascunho {tag}" not in titles
        assert all("/client/education/" in l["url"] for l in lessons)
    finally:  # Other tests expect their own official module first
        db = database.SessionLocal()
        try:
            db.query(models.EduLesson).filter(models.EduLesson.module_id == module_id).delete()
            db.query(models.EduModule).filter(models.EduModule.id == module_id).delete()
            db.commit()
        finally:
            db.close()
