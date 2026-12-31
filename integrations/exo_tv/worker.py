"""Entrypoint for the one registered Home Edge worker; no subprocess executor."""
import contextlib
import io
import json
import sys

from integrations.exo_tv.adapter import MAX_BODY, worker


def main():
    result = {"status": "rejected"}
    try:
        raw = sys.stdin.buffer.read(MAX_BODY + 1)
        # Private binding imports exact locally installed PR #108 execute().
        # Suppress incidental dependency prints; only the structured receipt escapes.
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            from exo_tv_private_bindings import execute
            result = worker(raw, execute)
    except Exception:
        pass
    sys.stdout.write(json.dumps(result, separators=(",", ":")) + '\n')


if __name__ == '__main__':
    main()
