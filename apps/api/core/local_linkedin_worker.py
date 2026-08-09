"""Entry point for the visible local LinkedIn browser process."""

import asyncio
import json
import os
import sys


def _restore_windows_proactor_policy() -> None:
    """Playwright needs subprocess support, absent from SelectorEventLoop."""
    if os.name == "nt" and hasattr(asyncio, "WindowsProactorEventLoopPolicy"):
        asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())


def main() -> int:
    _restore_windows_proactor_policy()
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
    import django

    django.setup()
    # Daphne is an installed app and sets SelectorEventLoop on import. Restore
    # Proactor after Django has initialized but before Playwright starts.
    _restore_windows_proactor_policy()

    from .local_linkedin import LocalLinkedInCollector, LocalLinkedInError

    action = sys.argv[1] if len(sys.argv) > 1 else ""
    url = sys.argv[2] if len(sys.argv) > 2 else ""
    try:
        collector = LocalLinkedInCollector()
        if action == "prepare":
            result = collector.prepare_session()
        elif action == "collect" and url:
            result = collector.collect(url)
        else:
            raise LocalLinkedInError("Invalid local browser worker command.")
        print(json.dumps({"ok": True, "result": result}, ensure_ascii=False))
        return 0
    except Exception as exc:
        detail = str(exc).strip() or repr(exc) or type(exc).__name__
        print(json.dumps({"ok": False, "message": detail}, ensure_ascii=False))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
