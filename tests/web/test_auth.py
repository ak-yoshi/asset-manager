from fastapi.testclient import TestClient

from tests.web.conftest import get_login_csrf


def test_login_redirects_to_ui(client: TestClient):
    csrf = get_login_csrf(client)
    resp = client.post(
        "/auth/login",
        data={"auth_id": "tester", "__csrf_token__": csrf},
        follow_redirects=False,
    )
    assert resp.status_code == 303
    assert resp.headers["location"] == "/ui"


def test_login_sets_session(client: TestClient):
    csrf = get_login_csrf(client)
    client.post(
        "/auth/login",
        data={"auth_id": "tester", "__csrf_token__": csrf},
        follow_redirects=False,
    )
    resp = client.get("/ui", follow_redirects=False)
    assert resp.status_code == 200


def test_access_ui_without_login(client: TestClient):
    # Use a fresh client with no session
    from fastapi.testclient import TestClient
    from web_app import app

    with TestClient(app, raise_server_exceptions=False) as fresh:
        resp = fresh.get("/ui", follow_redirects=False)
        assert resp.status_code in (307, 302, 303)


def test_logout_clears_session(client: TestClient):
    csrf = get_login_csrf(client)
    client.post(
        "/auth/login",
        data={"auth_id": "tester", "__csrf_token__": csrf},
        follow_redirects=False,
    )
    resp = client.get("/ui", follow_redirects=False)
    assert resp.status_code == 200

    # Logout
    logout_csrf = get_login_csrf(client)
    client.post(
        "/auth/logout",
        data={"__csrf_token__": logout_csrf},
        follow_redirects=False,
    )
    resp2 = client.get("/ui", follow_redirects=False)
    assert resp2.status_code in (307, 302, 303)


def test_logout_csrf_rejected(client: TestClient):
    """Logout without valid CSRF token should return 403."""
    csrf = get_login_csrf(client)
    client.post(
        "/auth/login",
        data={"auth_id": "tester", "__csrf_token__": csrf},
        follow_redirects=False,
    )

    resp = client.post(
        "/auth/logout",
        data={"__csrf_token__": "wrong-token"},
        follow_redirects=False,
    )
    assert resp.status_code == 403
