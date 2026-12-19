from __future__ import annotations

from fastapi.testclient import TestClient

from tests.conftest import register_user


def test_register_login_refresh_rotation_and_logout(client: TestClient) -> None:
    alice = register_user(client, "alice", "alice@example.com", "Alice Dev")
    assert alice["access_token"]
    assert alice["refresh_token"]
    assert alice["user"]["username"] == "alice"

    # Duplicate email -> 409
    dup = client.post(
        "/api/v1/auth/register",
        json={
            "username": "alice2",
            "email": "alice@example.com",
            "display_name": "Alice 2",
            "password": "Password123!",
        },
    )
    assert dup.status_code == 409

    # Login
    login = client.post("/api/v1/auth/login", json={"email": "alice@example.com", "password": "StrongPass123!"})
    assert login.status_code == 200
    old_refresh = login.json()["refresh_token"]

    # Rotate refresh token
    refreshed = client.post("/api/v1/auth/refresh", json={"refresh_token": old_refresh})
    assert refreshed.status_code == 200
    new_access = refreshed.json()["access_token"]
    new_refresh = refreshed.json()["refresh_token"]
    assert new_refresh != old_refresh

    # Reusing revoked refresh token must fail (and revoke all sessions!)
    reuse = client.post("/api/v1/auth/refresh", json={"refresh_token": old_refresh})
    assert reuse.status_code == 401

    # New refresh token should now also be revoked after reuse detection
    after_reuse = client.post("/api/v1/auth/refresh", json={"refresh_token": new_refresh})
    assert after_reuse.status_code == 401

    # /me with valid access token
    me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {new_access}"})
    assert me.status_code == 200
    assert me.json()["email"] == "alice@example.com"

    # Update profile
    upd = client.put(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {new_access}"},
        json={"display_name": "Alice Updated", "bio": "Backend Engineer"},
    )
    assert upd.status_code == 200
    assert upd.json()["display_name"] == "Alice Updated"
    assert upd.json()["bio"] == "Backend Engineer"

    # Logout
    out = client.post("/api/v1/auth/logout", headers={"Authorization": f"Bearer {new_access}"})
    assert out.status_code == 200


def test_direct_group_messages_permissions_and_uploads(client: TestClient) -> None:
    alice = register_user(client, "alice", "alice@example.com", "Alice")
    bob = register_user(client, "bob", "bob@example.com", "Bob")
    eve = register_user(client, "eve", "eve@example.com", "Eve")
    a_hdr = {"Authorization": f"Bearer {alice['access_token']}"}
    b_hdr = {"Authorization": f"Bearer {bob['access_token']}"}
    e_hdr = {"Authorization": f"Bearer {eve['access_token']}"}

    # User search
    found = client.get("/api/v1/users/search?q=bob", headers=a_hdr)
    assert found.status_code == 200
    assert any(u["username"] == "bob" for u in found.json())

    # Create DM (idempotent)
    dm1 = client.post("/api/v1/conversations/direct", headers=a_hdr, json={"user_id": bob["user"]["id"]})
    dm2 = client.post("/api/v1/conversations/direct", headers=b_hdr, json={"user_id": alice["user"]["id"]})
    assert dm1.status_code == 201
    assert dm1.json()["id"] == dm2.json()["id"]
    conv_id = dm1.json()["id"]

    # Eve cannot read Alice & Bob's DM
    assert client.get(f"/api/v1/conversations/{conv_id}/messages", headers=e_hdr).status_code == 403

    # Upload attachment & send message with reply
    bad_upload = client.post(
        "/api/v1/uploads",
        headers=a_hdr,
        files={"file": ("exploit.svg", b"<svg></svg>", "image/svg+xml")},
    )
    assert bad_upload.status_code == 400

    good_upload = client.post(
        "/api/v1/uploads",
        headers=a_hdr,
        files={"file": ("notes.txt", b"hello pulsechat", "text/plain")},
    )
    assert good_upload.status_code == 201
    att_id = good_upload.json()["id"]

    m1 = client.post(
        f"/api/v1/conversations/{conv_id}/messages",
        headers=a_hdr,
        json={"content": "Hey Bob, check this file!", "attachment_ids": [att_id]},
    )
    assert m1.status_code == 201
    m1_id = m1.json()["id"]
    assert len(m1.json()["attachments"]) == 1

    # Bob sees unread_count == 1
    b_convs = client.get("/api/v1/conversations", headers=b_hdr)
    assert b_convs.json()[0]["unread_count"] == 1

    # Bob replies and marks read
    m2 = client.post(
        f"/api/v1/conversations/{conv_id}/messages",
        headers=b_hdr,
        json={"content": "Got it!", "reply_to_id": m1_id},
    )
    assert m2.status_code == 201
    assert m2.json()["reply_to"]["id"] == m1_id

    read_res = client.post(
        f"/api/v1/conversations/{conv_id}/read",
        headers=b_hdr,
        json={"last_read_message_id": m2.json()["id"]},
    )
    assert read_res.status_code == 200

    # Edit & soft delete
    edited = client.patch(
        f"/api/v1/messages/{m1_id}", headers=a_hdr, json={"content": "Hey Bob, edited!"}
    )
    assert edited.status_code == 200
    assert edited.json()["is_edited"] is True

    # Bob cannot edit Alice's message
    assert (
        client.patch(f"/api/v1/messages/{m1_id}", headers=b_hdr, json={"content": "hack"}).status_code
        == 403
    )

    # Message search
    search = client.get(f"/api/v1/conversations/search/messages?q=edited&conversation_id={conv_id}", headers=b_hdr)
    assert search.status_code == 200
    assert len(search.json()) == 1

    deleted = client.delete(f"/api/v1/messages/{m1_id}", headers=a_hdr)
    assert deleted.status_code == 200
    assert deleted.json()["is_deleted"] is True

    # Group chat & admin privileges
    grp = client.post(
        "/api/v1/conversations/group",
        headers=a_hdr,
        json={"name": "Engineering", "description": "Core team", "member_ids": [bob["user"]["id"]]},
    )
    assert grp.status_code == 201
    gid = grp.json()["id"]

    # Non-admin Bob cannot add Eve
    assert (
        client.post(
            f"/api/v1/conversations/{gid}/participants",
            headers=b_hdr,
            json={"user_ids": [eve["user"]["id"]]},
        ).status_code
        == 403
    )

    # Admin Alice adds Eve, then removes Bob
    added = client.post(
        f"/api/v1/conversations/{gid}/participants",
        headers=a_hdr,
        json={"user_ids": [eve["user"]["id"]]},
    )
    assert added.status_code == 200
    assert len(added.json()["participants"]) == 3

    removed = client.delete(
        f"/api/v1/conversations/{gid}/participants/{bob['user']['id']}", headers=a_hdr
    )
    assert removed.status_code == 200
    assert len(removed.json()["participants"]) == 2


def test_realtime_websocket_two_users(client: TestClient) -> None:
    alice = register_user(client, "alice_ws", "aws@example.com", "Alice WS")
    bob = register_user(client, "bob_ws", "bws@example.com", "Bob WS")
    a_hdr = {"Authorization": f"Bearer {alice['access_token']}"}

    dm = client.post("/api/v1/conversations/direct", headers=a_hdr, json={"user_id": bob["user"]["id"]})
    conv_id = dm.json()["id"]

    # Unauthenticated WS rejected
    import pytest
    from starlette.websockets import WebSocketDisconnect

    with pytest.raises(WebSocketDisconnect) as exc_info:
        with client.websocket_connect("/ws"):
            pass
    assert exc_info.value.code == 4401

    # Two users communicate in real time over WebSockets
    with client.websocket_connect(f"/ws?token={alice['access_token']}") as ws_a:
        with client.websocket_connect(f"/ws?token={bob['access_token']}") as ws_b:
            # Alice receives Bob's online presence update
            pres = ws_a.receive_json()
            assert pres["event"] == "presence.update"
            assert pres["data"]["user_id"] == bob["user"]["id"]
            assert pres["data"]["is_online"] is True

            # Ping / pong heartbeat
            ws_a.send_json({"event": "ping", "data": {}})
            assert ws_a.receive_json()["event"] == "pong"

            # Typing indicator
            ws_a.send_json({"event": "typing.start", "data": {"conversation_id": conv_id}})
            typing_ev = ws_b.receive_json()
            assert typing_ev["event"] == "typing.start"
            assert typing_ev["data"]["user_id"] == alice["user"]["id"]

            # Real-time message send (persist-before-broadcast + ack)
            ws_a.send_json(
                {
                    "event": "message.send",
                    "data": {
                        "conversation_id": conv_id,
                        "content": "Hello in real time!",
                        "client_temp_id": "tmp-1",
                    },
                }
            )
            ack = ws_a.receive_json()
            assert ack["event"] == "message.ack"
            assert ack["data"]["client_temp_id"] == "tmp-1"
            msg_id = ack["data"]["message_id"]

            a_new = ws_a.receive_json()
            b_new = ws_b.receive_json()
            assert a_new["event"] == "message.new"
            assert b_new["event"] == "message.new"
            assert b_new["data"]["content"] == "Hello in real time!"

            # Read receipt back to Alice
            ws_b.send_json(
                {
                    "event": "receipt.read",
                    "data": {"conversation_id": conv_id, "last_read_message_id": msg_id},
                }
            )
            read_ev = ws_a.receive_json()
            assert read_ev["event"] == "receipt.read"
            assert msg_id in read_ev["data"]["message_ids"]


def test_webrtc_call_signaling_and_authorization(client: TestClient) -> None:
    alice = register_user(client, "alice_call", "acall@example.com", "Alice Call")
    bob = register_user(client, "bob_call", "bcall@example.com", "Bob Call")
    eve = register_user(client, "eve_call", "ecall@example.com", "Eve Call")
    a_hdr = {"Authorization": f"Bearer {alice['access_token']}"}

    dm = client.post("/api/v1/conversations/direct", headers=a_hdr, json={"user_id": bob["user"]["id"]})
    conv_id = dm.json()["id"]

    with client.websocket_connect(f"/ws?token={alice['access_token']}") as ws_a:
        with client.websocket_connect(f"/ws?token={bob['access_token']}") as ws_b:
            # Consume Bob's online presence update on Alice's socket
            pres = ws_a.receive_json()
            assert pres["event"] == "presence.update"

            # Alice sends video call offer to Bob
            fake_offer = {"type": "offer", "sdp": "v=0\r\no=- 123 2 IN IP4 127.0.0.1\r\n"}
            ws_a.send_json(
                {
                    "event": "call.offer",
                    "data": {
                        "conversation_id": conv_id,
                        "to_user_id": bob["user"]["id"],
                        "call_type": "video",
                        "sdp": fake_offer,
                    },
                }
            )
            offer_ev = ws_b.receive_json()
            assert offer_ev["event"] == "call.offer"
            assert offer_ev["data"]["conversation_id"] == conv_id
            assert offer_ev["data"]["from_user_id"] == alice["user"]["id"]
            assert offer_ev["data"]["from_user_name"] == "Alice Call"
            assert offer_ev["data"]["call_type"] == "video"
            assert offer_ev["data"]["sdp"] == fake_offer

            # Bob answers
            fake_answer = {"type": "answer", "sdp": "v=0\r\no=- 456 2 IN IP4 127.0.0.1\r\n"}
            ws_b.send_json(
                {
                    "event": "call.answer",
                    "data": {
                        "conversation_id": conv_id,
                        "to_user_id": alice["user"]["id"],
                        "sdp": fake_answer,
                    },
                }
            )
            ans_ev = ws_a.receive_json()
            assert ans_ev["event"] == "call.answer"
            assert ans_ev["data"]["from_user_id"] == bob["user"]["id"]
            assert ans_ev["data"]["sdp"] == fake_answer

            # ICE candidate exchange
            fake_ice = {"candidate": "candidate:1 1 UDP 2122252543 192.0.2.1 54400 typ host", "sdpMid": "0"}
            ws_a.send_json(
                {
                    "event": "call.ice",
                    "data": {
                        "conversation_id": conv_id,
                        "to_user_id": bob["user"]["id"],
                        "candidate": fake_ice,
                    },
                }
            )
            ice_ev = ws_b.receive_json()
            assert ice_ev["event"] == "call.ice"
            assert ice_ev["data"]["candidate"] == fake_ice

            # Bob ends the call
            ws_b.send_json(
                {
                    "event": "call.end",
                    "data": {"conversation_id": conv_id, "to_user_id": alice["user"]["id"]},
                }
            )
            end_ev = ws_a.receive_json()
            assert end_ev["event"] == "call.end"
            assert end_ev["data"]["from_user_id"] == bob["user"]["id"]

            # Reject signaling works as well
            ws_a.send_json(
                {
                    "event": "call.reject",
                    "data": {
                        "conversation_id": conv_id,
                        "to_user_id": bob["user"]["id"],
                        "reason": "busy",
                    },
                }
            )
            rej_ev = ws_b.receive_json()
            assert rej_ev["event"] == "call.reject"
            assert rej_ev["data"]["reason"] == "busy"

        # Outsider Eve cannot signal into Alice & Bob's DM
        with client.websocket_connect(f"/ws?token={eve['access_token']}") as ws_e:
            ws_e.send_json(
                {
                    "event": "call.offer",
                    "data": {
                        "conversation_id": conv_id,
                        "to_user_id": alice["user"]["id"],
                        "call_type": "audio",
                        "sdp": {"type": "offer", "sdp": "v=0"},
                    },
                }
            )
            err_ev = ws_e.receive_json()
            assert err_ev["event"] == "error"
            assert err_ev["data"]["code"] == "FORBIDDEN"
