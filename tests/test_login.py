"""Personal logins: who can get in, for how long, and what the trail says."""

from datetime import timedelta

import pytest
from sqlalchemy import select, update

from backend.app import passwords
from backend.app.database import utcnow
from backend.app.models import ApiKey, User

K = "/api/v1/authorities/kampala"
SECRET = "a long enough phrase"


def add(client, keys, username="kc-041", role="editor"):
    r = client.post(f"{K}/users", headers=keys["admin"], json={"username": username, "role": role})
    assert r.status_code == 201, r.text
    return r.json()


def activate(client, code, username="kc-041", password=SECRET, council=K):
    return client.post(f"{council}/login/activate", json={"username": username, "code": code, "password": password})


def login(client, username="kc-041", password=SECRET, council=K):
    return client.post(f"{council}/login", json={"username": username, "password": password})


def auth(r):
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['key']}"}


SITE = [{"name": "A", "reference_group": "signal", "lat": 0.3, "lon": 32.5}]


def test_from_code_to_a_named_change_in_the_trail(client, keys):
    code = add(client, keys)["code"]
    assert login(client).status_code == 401  # no password yet
    activate(client, code.lower())
    me = auth(login(client, "KC-041"))
    assert client.post(f"{K}/sites", headers=me, json=SITE).status_code == 201
    assert client.get(f"{K}/users", headers=me).status_code == 403  # an editor, not an admin
    log = client.get(f"{K}/audit", headers=keys["admin"]).json()
    assert log["chain"]["intact"]
    assert [(e["who"], e["action"]) for e in log["events"]][:3] == [
        ("kc-041", "sites.added"), ("kc-041", "login"), ("kc-041", "login.password_set")]


def test_the_code_works_once_and_not_for_ever(client, keys, sessions):
    code = add(client, keys)["code"]
    assert activate(client, "WRONG-CODE").status_code == 401
    assert activate(client, code).status_code == 200
    assert activate(client, code, password="another long phrase").status_code == 401
    late = add(client, keys, "late")["code"]
    with sessions() as db:
        db.execute(update(User).where(User.username == "late").values(code_expires_at=utcnow() - timedelta(seconds=1)))
        db.commit()
    assert activate(client, late, "late").status_code == 401


@pytest.mark.parametrize("password", ["short", "xx-kc-041-xx-long"])
def test_weak_passwords_are_refused_and_the_code_still_works(client, keys, password):
    code = add(client, keys)["code"]
    assert activate(client, code, password=password).status_code == 422
    assert activate(client, code).status_code == 200


@pytest.mark.parametrize("username", ["a@b.org", "Jane Doe", "x", "é1"])
def test_names_and_addresses_are_not_accepted_as_usernames(client, keys, username):
    r = client.post(f"{K}/users", headers=keys["admin"], json={"username": username, "role": "viewer"})
    assert r.status_code == 422


def test_guessing_is_stopped_for_one_account_only(client, keys):
    activate(client, add(client, keys)["code"])
    activate(client, add(client, keys, "other")["code"], "other")
    answers = [login(client, password=f"guess {i}").status_code for i in range(12)]
    assert answers[0] == 401 and answers[-1] == 429
    assert login(client).status_code == 429  # the right password too, until the wait is over
    assert login(client, "other").status_code == 200


def test_right_passwords_never_lock_anyone_out(client, keys):
    activate(client, add(client, keys)["code"])
    assert {login(client).status_code for _ in range(15)} == {200}


def test_every_wrong_answer_looks_the_same(client, keys):
    activate(client, add(client, keys)["code"])
    wrong = [login(client, password="no"), login(client, "nobody"),
             login(client, council="/api/v1/authorities/nairobi"), login(client, council="/api/v1/authorities/none")]
    assert {(r.status_code, r.text) for r in wrong} == {(401, wrong[0].text)}


def test_a_login_ends(client, keys, sessions):
    me = auth(activate(client, add(client, keys)["code"]))
    assert client.delete(f"{K}/session", headers=me).status_code == 204
    assert client.get(K, headers=me).status_code == 401
    me = auth(login(client))
    with sessions() as db:
        db.execute(update(ApiKey).where(ApiKey.user_id.is_not(None)).values(expires_at=utcnow()))
        db.commit()
    assert client.get(K, headers=me).status_code == 401
    # Signing out with a machine's key does not break the machine.
    client.delete(f"{K}/session", headers=keys["editor"])
    assert client.get(K, headers=keys["editor"]).status_code == 200


@pytest.mark.parametrize("change", [{"role": "viewer"}, {"active": False}])
def test_a_change_of_access_takes_effect_at_once(client, keys, change):
    user = add(client, keys)
    me = auth(activate(client, user["code"]))
    assert client.patch(f"{K}/users/{user['id']}", headers=keys["admin"], json=change).status_code == 200
    assert client.get(K, headers=me).status_code == 401
    assert login(client).status_code == (401 if change.get("active") is False else 200)


def test_a_stopped_person_returns_with_a_new_code(client, keys):
    user = add(client, keys)
    activate(client, user["code"])
    url = f"{K}/users/{user['id']}"
    client.patch(url, headers=keys["admin"], json={"active": False})
    assert client.post(f"{url}/reset", headers=keys["admin"]).status_code == 409
    client.patch(url, headers=keys["admin"], json={"active": True})
    assert login(client).status_code == 401
    code = client.post(f"{url}/reset", headers=keys["admin"]).json()["code"]
    assert activate(client, code, password="a brand new phrase").status_code == 200


def test_a_reset_ends_the_old_password_and_logins(client, keys):
    user = add(client, keys)
    me = auth(activate(client, user["code"]))
    client.post(f"{K}/users/{user['id']}/reset", headers=keys["admin"])
    assert client.get(K, headers=me).status_code == 401
    assert login(client).status_code == 401


def test_councils_and_roles_stay_apart(client, keys):
    user = add(client, keys)
    other = "/api/v1/authorities/nairobi"
    theirs = f"{other}/users/{user['id']}"
    assert client.patch(theirs, headers=keys["nairobi"], json={"active": False}).status_code == 404
    assert client.post(f"{theirs}/reset", headers=keys["nairobi"]).status_code == 404
    mine = {"username": "me", "role": "admin"}
    assert client.post(f"{K}/users", headers=keys["editor"], json=mine).status_code == 403
    me = auth(activate(client, user["code"]))
    assert client.get(other, headers=me).status_code == 404
    r = client.post(f"{K}/users", headers=keys["admin"], json={"username": "KC-041", "role": "viewer"})
    assert r.status_code == 409
    # Another council may use the same username.
    assert client.post(f"{other}/users", headers=keys["nairobi"],
                       json={"username": "kc-041", "role": "viewer"}).status_code == 201


def test_an_admin_cannot_lock_themselves_out(client, keys):
    user = add(client, keys, role="admin")
    me = auth(activate(client, user["code"]))
    assert client.patch(f"{K}/users/{user['id']}", headers=me, json={"active": False}).status_code == 409


def test_logins_are_not_listed_or_revoked_as_keys(client, keys, sessions):
    activate(client, add(client, keys)["code"])
    assert "kc-041" not in client.get(f"{K}/keys", headers=keys["admin"]).text
    with sessions() as db:
        key_id = db.scalar(select(ApiKey.id).where(ApiKey.user_id.is_not(None)))
    assert client.delete(f"{K}/keys/{key_id}", headers=keys["admin"]).status_code == 404


def test_no_secret_is_stored_as_given(client, keys, sessions):
    code = add(client, keys)["code"]
    with sessions() as db:
        assert code not in str(db.scalar(select(User)).__dict__)
    activate(client, code)
    with sessions() as db:
        assert SECRET not in str(db.scalar(select(User)).__dict__)


def test_password_hashing():
    a, b = passwords.hash_password("same"), passwords.hash_password("same")
    assert a != b and passwords.password_matches("same", a)
    assert not passwords.password_matches("other", a) and not passwords.password_matches("same", None)
