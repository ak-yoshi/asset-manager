from fastapi.testclient import TestClient


def test_list_groups_unauthenticated(client: TestClient):
    from fastapi.testclient import TestClient as TC
    from web_app import app
    import src.api.dependencies as deps

    deps._engine = None
    with TC(app, raise_server_exceptions=False) as fresh:
        resp = fresh.get("/api/groups", follow_redirects=False)
        # Should be 307 or 401 (not authenticated)
        assert resp.status_code in (307, 401, 403)


def test_groups_crud(authenticated_client):
    client, csrf = authenticated_client
    # Create
    resp = client.post(
        "/api/groups", json={"name": "TestGroup1"}, headers={"X-CSRF-Token": csrf}
    )
    assert resp.status_code == 201
    gid = resp.json()["id"]

    # List
    resp = client.get("/api/groups")
    assert resp.status_code == 200
    names = [g["name"] for g in resp.json()]
    assert "TestGroup1" in names

    # Update
    resp = client.put(
        f"/api/groups/{gid}",
        json={"name": "TestGroup1Renamed"},
        headers={"X-CSRF-Token": csrf},
    )
    assert resp.status_code == 200
    assert resp.json()["name"] == "TestGroup1Renamed"

    # Delete
    resp = client.delete(f"/api/groups/{gid}", headers={"X-CSRF-Token": csrf})
    assert resp.status_code == 204


def test_positions_crud(authenticated_client):
    client, csrf = authenticated_client
    resp = client.post(
        "/api/positions",
        json={"name": "Engineer", "is_admin": False},
        headers={"X-CSRF-Token": csrf},
    )
    assert resp.status_code == 201
    pid = resp.json()["id"]

    resp = client.put(
        f"/api/positions/{pid}",
        json={"name": "Senior Engineer", "is_admin": False},
        headers={"X-CSRF-Token": csrf},
    )
    assert resp.status_code == 200

    resp = client.delete(f"/api/positions/{pid}", headers={"X-CSRF-Token": csrf})
    assert resp.status_code == 204


def test_members_crud(authenticated_client):
    client, csrf = authenticated_client

    # Need a group and position first
    g = client.post(
        "/api/groups", json={"name": "MemberTestGroup"}, headers={"X-CSRF-Token": csrf}
    ).json()
    p = client.post(
        "/api/positions",
        json={"name": "AdminPos", "is_admin": True},
        headers={"X-CSRF-Token": csrf},
    ).json()

    resp = client.post(
        "/api/members",
        json={
            "auth_id": "testuser1",
            "last_name": "Test",
            "first_name": "User",
            "email": "test@example.com",
            "group_name": g["name"],
            "position_name": p["name"],
            "supervisor_auth_id": None,
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert resp.status_code == 201

    resp = client.get("/api/members")
    assert resp.status_code == 200
    auth_ids = [m["auth_id"] for m in resp.json()]
    assert "testuser1" in auth_ids

    resp = client.put(
        "/api/members/testuser1",
        json={"last_name": "Updated"},
        headers={"X-CSRF-Token": csrf},
    )
    assert resp.status_code == 200
    assert resp.json()["last_name"] == "Updated"

    resp = client.delete("/api/members/testuser1", headers={"X-CSRF-Token": csrf})
    assert resp.status_code == 204


def test_asset_tables_crud(authenticated_client):
    client, csrf = authenticated_client

    resp = client.post(
        "/api/asset-tables",
        json={"table_name": "laptops", "description": "Laptop assets"},
        headers={"X-CSRF-Token": csrf},
    )
    assert resp.status_code == 201

    resp = client.get("/api/asset-tables")
    assert resp.status_code == 200
    names = [t["table_name"] for t in resp.json()]
    assert "laptops" in names

    resp = client.get("/api/assets/laptops")
    assert resp.status_code == 200
    assert isinstance(resp.json(), list)


def test_csrf_rejected_on_post(authenticated_client):
    client, csrf = authenticated_client
    # POST without CSRF token header
    resp = client.post("/api/groups", json={"name": "ShouldFail"})
    assert resp.status_code == 403


def test_duplicate_group_returns_409(authenticated_client):
    client, csrf = authenticated_client
    client.post(
        "/api/groups", json={"name": "UniqueGroup999"}, headers={"X-CSRF-Token": csrf}
    )
    resp = client.post(
        "/api/groups", json={"name": "UniqueGroup999"}, headers={"X-CSRF-Token": csrf}
    )
    assert resp.status_code == 409


def test_not_found_returns_404(authenticated_client):
    client, csrf = authenticated_client
    resp = client.delete(
        "/api/members/nonexistent_user_xyz", headers={"X-CSRF-Token": csrf}
    )
    assert resp.status_code == 404


def test_reference_constraint_returns_409(authenticated_client):
    client, csrf = authenticated_client
    # Create group with a member, then try to delete group
    g = client.post(
        "/api/groups", json={"name": "RefTestGroup"}, headers={"X-CSRF-Token": csrf}
    ).json()
    p = client.post(
        "/api/positions",
        json={"name": "RefTestPos", "is_admin": True},
        headers={"X-CSRF-Token": csrf},
    ).json()
    client.post(
        "/api/members",
        json={
            "auth_id": "reftestuser",
            "last_name": "Ref",
            "first_name": "Test",
            "email": "ref@example.com",
            "group_name": g["name"],
            "position_name": p["name"],
            "supervisor_auth_id": None,
        },
        headers={"X-CSRF-Token": csrf},
    )

    resp = client.delete(f"/api/groups/{g['id']}", headers={"X-CSRF-Token": csrf})
    assert resp.status_code == 409


def test_asset_update(authenticated_client):
    """PUT /api/assets/{table_name}/{asset_id} updates an asset."""
    client, csrf = authenticated_client

    tables_resp = client.get("/api/asset-tables")
    table_names = [t["table_name"] for t in tables_resp.json()]
    if "laptops" not in table_names:
        client.post(
            "/api/asset-tables",
            json={"table_name": "laptops"},
            headers={"X-CSRF-Token": csrf},
        )

    g = client.post(
        "/api/groups",
        json={"name": "AssetUpdateGroup"},
        headers={"X-CSRF-Token": csrf},
    ).json()
    p = client.post(
        "/api/positions",
        json={"name": "AssetUpdatePos", "is_admin": True},
        headers={"X-CSRF-Token": csrf},
    ).json()
    m = client.post(
        "/api/members",
        json={
            "auth_id": "assetupdateuser",
            "last_name": "Asset",
            "first_name": "Update",
            "email": "assetupdate@example.com",
            "group_name": g["name"],
            "position_name": p["name"],
            "supervisor_auth_id": None,
        },
        headers={"X-CSRF-Token": csrf},
    )
    if m.status_code not in (201, 409):
        assert False, f"Could not create member: {m.json()}"

    create_resp = client.post(
        "/api/assets/laptops",
        json={
            "asset_name": "TestLaptop",
            "auth_id": "assetupdateuser",
            "identification_number": "SN-UPDATE-001",
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert create_resp.status_code == 201
    asset_id = create_resp.json()["id"]

    update_resp = client.put(
        f"/api/assets/laptops/{asset_id}",
        json={"asset_name": "UpdatedLaptop"},
        headers={"X-CSRF-Token": csrf},
    )
    assert update_resp.status_code == 200
    assert update_resp.json()["asset_name"] == "UpdatedLaptop"
