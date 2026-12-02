"""The lines a session reads for a bare refusal word of the key service (tcp keys class, 2026-12-02). Shared by the
key service (awb/tcp/keys.py, a daemon) and the client (awb/labclient.py, a command): a module of its own, so the
daemon never imports the client and a change of the client restarts nothing. Standard library only."""
from __future__ import annotations

BARE_REASONS = {
    "rate": "refused: too many calls of this project (or user) reached the key service within a minute (its rate "
            "limit): wait a minute and send the call again, spaced out",
    "refused": "refused: this call is the owner's or the console's, not a session's: ask the owner to run it",
    "locked": "refused: the key service is locked: the owner runs awb keys unlock",
    "busy": "refused: the key service is busy with a reload: send the call again in a few seconds",
    "failed": "refused: the key service could not finish the step: send it again, then tell development (awb dev ask)",
    "unknown operation": "refused: the key service knows no such operation: the client is older or newer than the "
                         "service, tell development (awb dev ask)",
}
