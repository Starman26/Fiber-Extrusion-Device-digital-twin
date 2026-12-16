"""The ORION id of this FrED: the `id` of the fred3 device in the bridge profile, which is the robot_id ORION routes by
and the device the Digital Twin follows over MCP. By default it comes from this Raspberry Pi (fred-<last 8 hex of its
serial number>, else of /etc/machine-id), so two Pis never register the same id. Run with the bridge's Python
(tools/fred.sh does).

    python fred_orion_id.py pi                         the id of this Pi
    python fred_orion_id.py ensure ID [profile] [edge] makes the profile's fred3 device use ID (renames it, or adds it)
    python fred_orion_id.py show [profile]             profile<TAB>id per fred3 device

With an edge (FRED_ORION_EDGE in fred.env: the name, display name or lab_id of a bridge your team already exposed in
(n) Soul) this FrED joins that edge as one more device: the edge's profile is adopted on this Pi (only this Pi's own
devices in it) and the fred3 device is put there, so the team sees it under that edge. Needs `orion login`. When the
edge cannot be used (no session, not found, offline) it falls back to the Pi's own profile, as without an edge, and
says why on stderr. Only one of the two is started: the same id on two bridges is refused by ORION (4409).

Output lines: "ok<TAB>..." or "!<problem>".
"""
import re
import sys

from orion_bridge import connections

VALID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{2,63}$")
SOURCES = ("/sys/firmware/devicetree/base/serial-number", "/proc/cpuinfo", "/etc/machine-id")


def pi_id():
    for path in SOURCES:
        try:
            with open(path, "rb") as fh:
                text = fh.read().decode("ascii", "ignore").replace(chr(0), "")
        except OSError:
            continue
        if path.endswith("cpuinfo"):
            found = re.search(r"^Serial\s*:\s*([0-9a-fA-F]+)", text, re.M)
            text = found.group(1) if found else ""
        digits = re.sub(r"[^0-9a-fA-F]", "", text).lower()
        if len(digits) >= 8 and digits.strip("0"):
            return "fred-" + digits[-8:]
    return None


def fred_devices(conn):
    return [d for d in conn.get("devices") or [] if str(d.get("type") or d.get("handler") or "").lower() == "fred3"]


BUILTIN = {"dev", "basic-bridge"}


def profile(name):
    """The given profile; else the default one; else the only profile with a fred3 device; else the only own one."""
    if name:
        return name, connections.get_connection(name)
    conns = connections.load_connections()
    default = connections.get_default_profile()
    if default and default in conns:
        return default, conns[default]
    with_fred = [n for n, c in conns.items() if fred_devices(c or {})]
    own = [n for n in conns if n not in BUILTIN]
    for pick in (with_fred, own):
        if len(pick) == 1:
            return pick[0], conns[pick[0]]
    return None, None


def create_profile(fred_id):
    """This Pi's own bridge profile, as the bridge window makes one (gui/service.py _new_profile), named after the id so
    it is unique too; set as the default profile."""
    import socket
    lab = re.sub(r"[^a-z0-9-]+", "-", fred_id.lower()).strip("-")
    try:
        from orion_bridge.servers import SERVERS
        server = SERVERS["cloud"]["url"]
    except Exception:  # noqa: BLE001
        server = (connections.get_connection("basic-bridge") or {}).get("server", "")
    if not server:
        return None, None
    host = re.sub(r"[^a-z0-9-]+", "-", socket.gethostname().lower()).strip("-") or "pi"
    conn = {"server": server, "server_id": "cloud", "lab_id": lab, "bridge_id": "%s-%s" % (host, lab),
            "token_env": "ORION_TOKEN_" + lab.upper().replace("-", "_"), "devices": []}
    connections.save_connection(lab, conn)
    connections.set_default_profile(lab)
    return lab, conn


def warn(text):
    sys.stderr.write("ORION edge: %s\n" % text)


def edge_profile(edge):
    """The local profile of the exposed bridge (edge) named `edge` (name, display name or lab_id, any case), adopted
    from the cloud the way the bridge window does it (cloud_bridges.adopt_cloud_bridge). (None, None, why) when it
    cannot be used."""
    try:
        from orion_bridge.credentials import get_access_token
        from orion_bridge import cloud_bridges
    except ImportError as exc:
        return None, None, "this orion-bridge cannot adopt edges (%s); update it" % exc
    token = get_access_token()
    if not token:
        return None, None, "not logged in (run: orion login)"
    want = edge.strip().lower()
    bridges = cloud_bridges.list_accessible_bridges(token)
    if not bridges:
        return None, None, "no edges visible to this account (offline, or none exposed)"
    hits = [b for b in bridges
            if want in {str(b.get(k) or "").strip().lower() for k in ("name", "display_name", "lab_id")}]
    if not hits:
        names = ", ".join(sorted(str(b.get("display_name") or b.get("name") or b.get("lab_id")) for b in bridges))
        return None, None, "no edge %r among yours (%s)" % (edge, names)
    if len(hits) > 1:
        labs = ", ".join(str(b.get("lab_id")) for b in hits)
        return None, None, "%r matches %d edges (lab_id %s): use the lab_id" % (edge, len(hits), labs)
    bridge = hits[0]
    if not bridge.get("server_url"):
        return None, None, "the edge %r has no server URL" % edge
    try:
        name, conn, _n, _created = cloud_bridges.adopt_cloud_bridge(token, bridge)
    except Exception as exc:  # noqa: BLE001
        return None, None, "could not adopt %r: %s" % (edge, exc)
    return name, conn, ""


def no_profile(name):
    names = ", ".join(sorted(connections.load_connections())) or "none"
    if name:
        return "!no bridge profile %r (profiles: %s)" % (name, names)
    return ("!cannot tell which bridge profile is this FrED's (profiles: %s): set FRED_ORION_PROFILE=<name> in "
            "~/.config/fred3-twin/fred.env, or run orion once to create one" % names)


def ensure(new, name="", edge=""):
    if not VALID.match(new):
        print("!%r is not a valid id: 3-64 letters, digits, - _ . (starting with a letter or digit)" % new)
        return 2
    asked = name
    conn = None
    if edge:
        name, conn, why = edge_profile(edge)
        if conn is None:
            warn("%s; using this Pi's own profile instead" % why)
            name = asked
    if conn is None:
        name, conn = profile(name)
    created = False
    if conn is None and not asked and not [n for n in connections.load_connections() if n not in BUILTIN]:
        name, conn = create_profile(new)
        created = conn is not None
    if conn is None:
        print(no_profile(asked))
        return 1
    found = fred_devices(conn)
    if len(found) > 1:
        ids = ", ".join(str(d.get("id")) for d in found)
        print("!the profile %r has %d fred3 devices (%s); left as they are" % (name, len(found), ids))
        return 1
    if found and found[0].get("id") == new:
        print("ok\t%s\t%s\tunchanged" % (name, new))
        return 0
    if any(d.get("id") == new for d in conn.get("devices") or []):
        print("!%r is already another device of the profile %r" % (new, name))
        return 1
    if found:
        before = found[0].get("id")
        found[0]["id"] = new
        change = "renamed from %s" % before
    else:
        conn.setdefault("devices", []).append({"type": "fred3", "id": new, "host": "127.0.0.1", "port": 5555})
        change = "added (host 127.0.0.1, port 5555)"
        if created:
            change = "created as this Pi's bridge profile (lab %s), with the fred3 device on 127.0.0.1:5555" % conn["lab_id"]
    connections.save_connection(name, conn)
    print("ok\t%s\t%s\t%s" % (name, new, change))
    return 0


def show(name=""):
    asked = name
    name, conn = profile(name)
    if conn is None:
        print(no_profile(asked))
        return 1
    found = fred_devices(conn)
    if not found:
        print("!the profile %r has no fred3 device" % name)
        return 1
    for d in found:
        print("ok\t%s\t%s" % (name, d.get("id")))
    return 0


if __name__ == "__main__":
    args = sys.argv[1:] or ["show"]
    if args[0] == "pi":
        got = pi_id()
        print(("ok\t" + got) if got else "!no serial number or machine-id on this computer")
        sys.exit(0 if got else 1)
    if args[0] == "ensure" and len(args) >= 2:
        sys.exit(ensure(args[1], args[2] if len(args) > 2 else "", args[3] if len(args) > 3 else ""))
    if args[0] == "show":
        sys.exit(show(args[1] if len(args) > 1 else ""))
    print("!usage: pi | ensure ID [profile] [edge] | show [profile]")
    sys.exit(2)
