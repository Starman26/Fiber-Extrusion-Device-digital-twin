"""Saved versions of the twin code for the app (/api/twin/versions): git commits of the project.

    python apps/scripts/twin_versions.py status     -> {"ok", "git", "changed": [files], "history": [{id, date, message}]}
    python apps/scripts/twin_versions.py save       request on stdin: {"message": ...}
    python apps/scripts/twin_versions.py restore    request on stdin: {"id": id of the history}

In a project made by dtm new (DTM_PROJECT) a version is the whole project folder, and the first save starts its git
repository. In this repository (no DTM_PROJECT) only twin/ is staged and committed, so the rest of it is left alone.
restore brings an older commit back as a new commit, so the later ones stay in the history. It keeps
twin/versions.json, and the model version registers again (twin/versioning.py): a restored model gets a new number
instead of reusing an old one.
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from apps.scripts.twin_project import OWN, PROJECT  # noqa: E402
from digital_twin_modeler import ProjectError, versions  # noqa: E402

PACKAGE = "twin"
REGISTRY = f"{PACKAGE}/versions.json"
LIMIT = 40


def model_label(root):
    """'Twin v0.3: ' after registering the model version of the code in root/twin, or '' without that registry."""
    if not os.path.isfile(os.path.join(root, PACKAGE, "versioning.py")):
        return ""
    def forget():
        return {name: sys.modules.pop(name) for name in list(sys.modules) if name == PACKAGE or name.startswith(PACKAGE + ".")}

    before = forget()
    sys.path.insert(0, root)
    try:
        from twin.versioning import current
        return f"Twin v{current()['version']}: "
    finally:
        sys.path.remove(root)
        forget()
        sys.modules.update(before)


def scope(own):
    """Paths a version holds: twin/ in this repository, the whole folder in a project."""
    return [PACKAGE] if own else ["."]


def status(root, own=None):
    own = OWN if own is None else own
    if not versions.available():
        return {"ok": True, "git": False, "reason": "git is not installed on this computer"}
    top = versions.owner(root)
    if top is None and not own:
        return {"ok": True, "git": True, "fresh": True, "changed": ["the whole project (no versions yet)"], "history": []}
    if top is None or os.path.normcase(top) != os.path.normcase(os.path.realpath(root)):
        return {"ok": True, "git": False, "reason": f"the folder is inside another git repository ({top})" if top else
                "the twin folder is not a git repository of its own"}
    changed = [line[3:].strip().strip('"') for line in versions.changes(root, scope(own))]
    return {"ok": True, "git": True, "changed": changed, "history": versions.history(root, LIMIT, scope(own))}


def save(root, request, own=None):
    own = OWN if own is None else own
    message = " ".join(str(request.get("message") or "").split())
    if not message:
        return {"ok": False, "error": "Write what changed in a few words."}
    version = versions.save(root, model_label(root) + message, scope(own))
    return {**status(root, own), "saved": version, "note": "" if version else "Nothing changed since the last saved version."}


def restore(root, request, own=None):
    own = OWN if own is None else own
    wanted = str(request.get("id") or "")
    if not wanted or wanted.startswith("-"):
        return {"ok": False, "error": "No version to restore."}
    paths = scope(own) + [f":(exclude){REGISTRY}"]
    version = versions.restore(root, wanted, paths, prepare=lambda: model_label(root))
    if version and versions.changes(root, [REGISTRY]):
        versions.save(root, f"Twin versions registry after restoring {wanted}", [REGISTRY])
    return {**status(root, own), "restored": version, "note": "" if version else "The twin already equals that version."}


def main(root=PROJECT):
    command = sys.argv[1] if len(sys.argv) > 1 else "status"
    try:
        request = json.loads(sys.stdin.read() or "{}") if command != "status" else {}
        result = save(root, request) if command == "save" else restore(root, request) if command == "restore" else status(root)
    except (ProjectError, OSError, ValueError) as e:
        result = {"ok": False, "error": str(e)}
    print(json.dumps(result))


if __name__ == "__main__":
    main()
