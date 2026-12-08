def test_registration_returns_tokens_and_created_account_can_log_in(client):
    registration = client.post(
        "/api/auth/register",
        json={
            "full_name": "New Requestor",
            "email": "new.requestor@example.com",
            "password": "secure-password",
            "phone": None,
            "department": None
        }
    )

    assert registration.status_code == 200
    registration_data = registration.json()
    assert registration_data["access_token"]
    assert registration_data["refresh_token"]
    assert registration_data["token_type"] == "bearer"
    assert registration_data["user"]["email"] == "new.requestor@example.com"

    login = client.post(
        "/api/auth/login",
        data={"username": "new.requestor@example.com", "password": "secure-password"}
    )

    assert login.status_code == 200
    assert login.json()["user"]["email"] == "new.requestor@example.com"
