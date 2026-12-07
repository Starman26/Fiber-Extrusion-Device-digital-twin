"""Versions of a project: each one is a commit of the git repository in the project folder.

    start(folder, message)      git init and the first version (dtm new)
    save(folder, message)       every change since the last version becomes a new one (dtm save)
    history(folder)             versions, newest first (dtm history)
    restore(folder, version)    the files of an older version come back as a new version (dtm restore)

Nothing here rewrites or deletes a version: restore adds one on top, so the later ones stay in the history.
"""
import os
import shutil
import subprocess

from .project import ProjectError

__all__ = ["available", "changes", "history", "owner", "restore", "save", "start"]

FALLBACK_AUTHOR = ("dtm", "dtm@localhost")
SEPARATOR = "\x1f"


def available() -> bool:
    return shutil.which("git") is not None


def git(folder, *args, check=True, author=False):
    command = ["git"]
    if author and not git(folder, "config", "user.name", check=False).stdout.strip():
        command += ["-c", f"user.name={FALLBACK_AUTHOR[0]}", "-c", f"user.email={FALLBACK_AUTHOR[1]}"]
    done = subprocess.run(command + list(args), cwd=folder, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if check and done.returncode:
        raise ProjectError(f"git {args[0]} failed: {(done.stderr or done.stdout).strip()}")
    return done


def owner(folder):
    """Top folder of the git repository that holds `folder`, or None."""
    if not available() or not os.path.isdir(folder):
        return None
    done = git(folder, "rev-parse", "--show-toplevel", check=False)
    return os.path.realpath(done.stdout.strip()) if done.returncode == 0 and done.stdout.strip() else None


def require(folder):
    if not available():
        raise ProjectError("git is not installed: versions need it (https://git-scm.com/downloads)")
    top = owner(folder)
    if top is None:
        raise ProjectError("this project has no versions yet: run dtm save to start them")
    if os.path.normcase(top) != os.path.normcase(os.path.realpath(folder)):
        raise ProjectError(f"this project is inside another git repository ({top}): version it there with git, "
                           "or move the project out of it")


def scope(paths) -> list:
    return ["--", *paths] if paths else []


def changes(folder, paths=None) -> list:
    """Files that differ from the last version, as 'XY path' lines of git status. paths: only under these."""
    return [line for line in git(folder, "status", "--porcelain", *scope(paths)).stdout.splitlines() if line.strip()]


def staged(folder, paths) -> bool:
    return git(folder, "diff", "--cached", "--quiet", *scope(paths), check=False).returncode != 0


def commit(folder, message, paths=None) -> str:
    git(folder, "commit", "-q", "-m", message, *scope(paths), author=True)
    return git(folder, "rev-parse", "--short", "HEAD").stdout.strip()


def start(folder, message) -> str:
    """git init in the folder and the first version; returns its id."""
    if not available():
        raise ProjectError("git is not installed: versions need it (https://git-scm.com/downloads)")
    top = owner(folder)
    if top is not None:
        raise ProjectError(f"{folder} is already inside a git repository ({top})")
    git(folder, "init", "-q")
    git(folder, "add", "-A")
    return commit(folder, message)


def save(folder, message, paths=None) -> str:
    """New version with every change of the folder; returns its id, or '' when nothing changed.
    paths: only what is under these (relative to the folder); the rest of the repository is left as it is."""
    if available() and owner(folder) is None:
        return start(folder, message)
    require(folder)
    git(folder, "add", "-A", *scope(paths))
    if not staged(folder, paths):
        return ""
    return commit(folder, message, paths)


def history(folder, limit=None, paths=None) -> list:
    """[{id, date, message}], newest first. paths: only the versions that touched them."""
    require(folder)
    args = ["log", f"--format=%h{SEPARATOR}%ad{SEPARATOR}%s", "--date=format:%Y-%m-%d %H:%M"]
    if limit:
        args.append(f"-{int(limit)}")
    done = git(folder, *args, *scope(paths), check=False)
    if done.returncode:
        return []
    return [dict(zip(("id", "date", "message"), line.split(SEPARATOR))) for line in done.stdout.splitlines() if line]


def restore(folder, version, paths=None, prepare=None) -> str:
    """The files of `version` become a new version on top of the history; returns its id, or '' when already equal.
    paths: only what is under these. prepare(): called with the files restored and before the version is saved;
    what it writes under paths is saved too, and the text it returns goes first in the message."""
    require(folder)
    pending = changes(folder, paths)
    if pending:
        raise ProjectError(f"{len(pending)} file(s) changed since the last version: save them first, so nothing is lost")
    found = git(folder, "rev-parse", "--verify", "--quiet", f"{version}^{{commit}}", check=False)
    if found.returncode:
        raise ProjectError(f"no version {version!r}: see the history")
    target = found.stdout.strip()
    label = git(folder, "log", "-1", "--format=%h %s", target).stdout.strip()
    if paths:
        git(folder, "restore", f"--source={target}", "--staged", "--worktree", *scope(paths))
    else:
        git(folder, "read-tree", "--reset", "-u", target)
    if not staged(folder, paths):
        return ""
    prefix = prepare() if prepare else ""
    if prepare:
        git(folder, "add", "-A", *scope(paths))
    return commit(folder, f"{prefix or ''}Restore version {label}", paths)
