"""`python -m awb` runs the `awb` command.

A client hook (`awb hook NAME`) blocks on exit 2 only. When the command cannot even be loaded (an error while a
module of the release is imported), a hook that guards a prompt, a write or a tool call of the work user or the build
user ends with exit 2 and one fixed line. The session start says that the start is refused: nothing passes
unchecked because the hook did not run. Every other command, every other hook and every other user get the error
as before. The part below uses the standard library alone, so it still runs when the rest does not load."""
import sys

HOST_FILE = "/etc/awb/paths.conf"       # the root-owned host file alone, as awb/hooks.py for_this_user reads it
BLOCKING_HOOKS = ("prompt", "pre-write", "pre-tool", "post-write")      # awb/hooks.py BLOCKING_HOOKS
NOT_RUN = "awb hook %s: the hook did not run, nothing passes unchecked"
START_REFUSED = ("Start refused: the hooks of the Workbench did not run (the installed release does not load). "
                 "Every prompt, write and tool call is refused until it is fixed; tell the owner: sudo awb deploy.")


def hook_user_guarded() -> bool:
    """True for the work user and the build user the host file names and whenever that cannot be told (no host
    file, one that cannot be read, no `work_user` line, a uid without a name): the hooks guard this user."""
    import os
    import re

    try:
        import pwd

        name = pwd.getpwuid(os.geteuid()).pw_name
        with open(HOST_FILE, encoding="utf-8") as fh:
            text = fh.read(1 << 20)
    except Exception:
        return True
    users = [m.group(2) for m in re.finditer(r"(?m)^[ \t]*(work_user|build_user)[ \t]*=[ \t]*(\S+)[ \t]*$", text)]
    if not re.search(r"(?m)^[ \t]*work_user[ \t]*=[ \t]*\S+[ \t]*$", text):
        return True
    return name in users


def hook_did_not_run(name: str) -> "int | None":
    """The exit code of `awb hook NAME` when the hook could not be loaded: 2 with the fixed line for a blocking hook
    of a guarded user, 0 with the refused start for the session start of one, None for everything else (the caller
    then fails as it did before)."""
    if name not in BLOCKING_HOOKS and name != "session-start":
        return None
    if not hook_user_guarded():
        return None
    if name == "session-start":
        import json

        print(json.dumps({"hookSpecificOutput": {"hookEventName": "SessionStart",
                                                 "additionalContext": START_REFUSED}}))
        return 0
    print(NOT_RUN % name, file=sys.stderr)
    return 2


def _run() -> int:
    try:
        from awb.cli import main
    except Exception:
        code = hook_did_not_run(sys.argv[2]) if sys.argv[1:2] == ["hook"] and len(sys.argv) > 2 else None
        if code is None:
            raise
        return code
    return main()


if __name__ == "__main__":
    sys.exit(_run())
