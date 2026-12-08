"""ORION sign-in for the app, through the installed orion_bridge.

Writes the same ~/.orion/credentials.json that `orion login` writes, so
`orion mcp --account` sees the session. Never prints a token.

    python apps/scripts/orion_session.py status
    python apps/scripts/orion_session.py send-code    < {"email": "..."}
    python apps/scripts/orion_session.py verify       < {"email": "...", "code": "123456"}
    python apps/scripts/orion_session.py sign-out
    python apps/scripts/orion_session.py devices      FrEDs of your account, for the twin to follow over MCP

Prints one JSON object on stdout.
"""
import contextlib
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))


def _session(creds):
    user = (creds or {}).get("user") or {}
    return {"email": user.get("email"), "team": user.get("active_team_name"), "role": user.get("role")}


def status():
    from orion_bridge.credentials import get_access_token, load_credentials
    creds = load_credentials()
    if not creds:
        return {"ok": True, "signed_in": False}
    if not get_access_token():
        return {"ok": True, "signed_in": False, "expired": True, **_session(creds)}
    return {"ok": True, "signed_in": True, **_session(load_credentials())}


def send_code(request):
    from orion_bridge.credentials import one_shot_client
    email = str(request.get("email") or "").strip()
    if "@" not in email:
        return {"ok": False, "error": "Type a valid email."}
    one_shot_client().auth.sign_in_with_otp({"email": email, "options": {"should_create_user": False}})
    return {"ok": True, "email": email}


def _team(token, user_id):
    from orion_bridge.cloud_bridges import get_active_team_from_profile, list_user_teams, set_active_team_remote
    active = get_active_team_from_profile(token, user_id)
    if active:
        return active["team_id"], active["team_name"]
    teams = list_user_teams(token, user_id)
    if not teams:
        return None, None
    selected = teams[0]
    try:
        set_active_team_remote(token, user_id, selected["team_id"])
    except Exception:
        pass
    return selected["team_id"], selected["team_name"]


def verify(request):
    import jwt
    from orion_bridge.credentials import one_shot_client, save_credentials
    email = str(request.get("email") or "").strip()
    code = str(request.get("code") or "").strip()
    if "@" not in email or not code:
        return {"ok": False, "error": "Type the email and the code."}
    try:
        resp = one_shot_client().auth.verify_otp({"email": email, "token": code, "type": "email"})
    except Exception as exc:
        return {"ok": False, "error": "Invalid code: %s" % exc}
    session, user = resp.session, resp.user
    meta = jwt.decode(session.access_token, options={"verify_signature": False}).get("app_metadata", {}) or {}
    team_id, team_name = _team(session.access_token, user.id)
    save_credentials({
        "access_token": session.access_token,
        "refresh_token": session.refresh_token,
        "expires_at": session.expires_at,
        "user": {
            "email": user.email,
            "id": user.id,
            "role": meta.get("role", "member"),
            "lab_access": meta.get("lab_access", []),
            "force_plan_mode": bool(meta.get("force_plan_mode", False)),
            "active_team_id": team_id,
            "active_team_name": team_name,
        },
    })
    return {"ok": True, "signed_in": True, "email": user.email, "team": team_name, "role": meta.get("role", "member")}


def sign_out():
    from orion_bridge.credentials import clear_credentials
    clear_credentials()
    return {"ok": True, "signed_in": False}


def fred_devices():
    from twin.saiph import devices
    return {"ok": True, "devices": [{"id": did, "where": where, "connected": connected} for did, where, connected in devices()]}


def main():
    command = sys.argv[1] if len(sys.argv) > 1 else "status"
    request = {}
    if command in ("send-code", "verify"):
        raw = sys.stdin.read().strip()
        request = json.loads(raw) if raw else {}
    with contextlib.redirect_stdout(sys.stderr):
        try:
            import orion_bridge  # noqa: F401
        except ImportError:
            result = {"ok": False, "error": "orion-bridge is not installed in this Python (pip install orion-bridge)."}
        else:
            commands = {"status": lambda: status(), "sign-out": lambda: sign_out(),
                        "send-code": lambda: send_code(request), "verify": lambda: verify(request),
                        "devices": lambda: fred_devices()}
            run = commands.get(command)
            try:
                result = run() if run else {"ok": False, "error": "unknown command %r" % command}
            except Exception as exc:
                result = {"ok": False, "error": str(exc)}
    print(json.dumps(result))


if __name__ == "__main__":
    main()
