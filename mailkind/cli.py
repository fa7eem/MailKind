"""mailkind — top-level CLI.

Commands:
  mailkind init            Interactive first-time setup (wizard).
  mailkind sync            Pull new messages from IMAP into the local DB.
  mailkind classify        Re-classify unclassified messages.
  mailkind up              Start the web dashboard.
  mailkind doctor          Print environment + config sanity check.
"""

import argparse
import getpass
import imaplib
import ssl
import sys
import webbrowser
from pathlib import Path

from . import __version__
from . import config as cfg
from .providers import PROVIDERS, guess_from_email


# ── Interactive helpers ─────────────────────────────────────────

def _ask(prompt: str, default: str = "") -> str:
    suffix = f" [{default}]" if default else ""
    raw = input(f"{prompt}{suffix}: ").strip()
    return raw or default


def _ask_choice(prompt: str, options: list[tuple[str, str]], default_idx: int = 0) -> str:
    print(prompt)
    for i, (_, label) in enumerate(options, 1):
        marker = "▸" if (i - 1) == default_idx else " "
        print(f"  {marker} {i:>2}  {label}")
    while True:
        raw = input(f"choice [{default_idx + 1}]: ").strip()
        if not raw:
            return options[default_idx][0]
        if raw.isdigit() and 1 <= int(raw) <= len(options):
            return options[int(raw) - 1][0]
        print("  please enter a number from the list.")


def _yn(prompt: str, default_yes: bool = True) -> bool:
    suffix = "[Y/n]" if default_yes else "[y/N]"
    while True:
        raw = input(f"{prompt} {suffix}: ").strip().lower()
        if not raw:
            return default_yes
        if raw in ("y", "yes"):
            return True
        if raw in ("n", "no"):
            return False


# ── init wizard ─────────────────────────────────────────────────

def cmd_init(args) -> int:
    target = cfg.CONFIG_PATH
    if target.exists() and not args.force:
        print(f"config already exists at {target}")
        if not _yn("overwrite?", default_yes=False):
            print("aborted.")
            return 1

    print("""
╭───────────────────────────────────────────────────╮
│  mailkind — first-time setup                      │
│  we'll connect your mailbox and test it works.    │
╰───────────────────────────────────────────────────╯
""")

    # 1. email + provider detection
    email = _ask("your email address")
    if "@" not in email:
        print("that doesn't look like an email address. try again.")
        return 2

    guessed = guess_from_email(email)
    if guessed:
        print(f"\nlooks like: {guessed.name}")
        if not _yn("is that right?", default_yes=True):
            guessed = None
    if guessed is None:
        choice = _ask_choice(
            "\npick your mail provider:",
            [(p.slug, p.name) for p in PROVIDERS],
            default_idx=0,
        )
        guessed = next(p for p in PROVIDERS if p.slug == choice)

    provider = guessed
    print(f"\n→ using: {provider.name}")
    if provider.notes:
        print(f"   {provider.notes}")

    # 2. app password
    if provider.app_password_url:
        print(f"\nyou'll need an app password from:\n  {provider.app_password_url}")
        if _yn("open that page in your browser?", default_yes=True):
            try:
                webbrowser.open(provider.app_password_url)
            except Exception:
                pass
        print("\n(we'll wait here while you generate one.)")
        input("press Enter when you have the app password copied...")
    else:
        print(f"\nyou'll need an IMAP password for {email} "
              f"(not necessarily your login password).")

    # 3. collect IMAP details
    imap_host = provider.imap_host or _ask("IMAP host (e.g. imap.example.com)")
    imap_port = int(_ask("IMAP port", str(provider.imap_port)))
    # getpass.getpass uses stdin hidden input
    password = getpass.getpass("paste the app password (will be hidden): ").strip()
    if not password:
        print("no password entered; aborting.")
        return 3

    # 4. test connection
    print("\n→ testing IMAP connection...")
    try:
        ctx = ssl.create_default_context()
        M = imaplib.IMAP4_SSL(imap_host, imap_port, ssl_context=ctx)
        M.login(email, password)
        typ, data = M.select("INBOX", readonly=True)
        if typ != "OK":
            raise RuntimeError(f"could not select INBOX: {typ} {data}")
        # count messages
        typ, data = M.search(None, "ALL")
        n = len(data[0].split()) if data and data[0] else 0
        M.logout()
    except Exception as e:
        print(f"✗ connection failed: {e}")
        print("\n  double-check the app password and IMAP host/port, then re-run `mailkind init`.")
        return 4
    print(f"✓ connected. INBOX has ~{n} messages.")

    # 5. classifier
    print("")
    cls_choice = _ask_choice(
        "how should mailkind sort your mail?",
        [
            ("regex", "regex rules — fast, zero-config, runs anywhere"),
            ("llm",   "local LLM (Ollama / llama.cpp) — smarter but needs a model running"),
        ],
        default_idx=0,
    )
    classifier_lines = [f'kind = "{cls_choice}"']
    if cls_choice == "llm":
        endpoint = _ask("LLM endpoint URL", "http://127.0.0.1:11434/api/chat")
        model    = _ask("model name",         "gemma3:4b")
        classifier_lines.append(f'endpoint = "{endpoint}"')
        classifier_lines.append(f'model    = "{model}"')

    # 6. write config
    target.parent.mkdir(parents=True, exist_ok=True)
    example = Path(__file__).parent.parent / "config.example.toml"
    template = example.read_text() if example.exists() else ""

    # simple templating: replace the example values we know we need to swap
    # (we keep the full [[categories]] + [[rules]] blocks from the example)
    swapped = _render_config(
        template,
        host=imap_host, port=imap_port,
        user=email, password=password,
        folder="INBOX",
        classifier_block="\n".join(classifier_lines),
    )
    target.write_text(swapped)
    # protect the file — it holds a password
    try:
        target.chmod(0o600)
    except Exception:
        pass

    print(f"\n✓ wrote {target}  (chmod 600)")
    print("\nnext:")
    print("  mailkind sync    # pull mail")
    print("  mailkind up      # start the dashboard")
    return 0


def _render_config(template: str, *, host, port, user, password, folder,
                   classifier_block: str) -> str:
    """Naive but predictable: replace the [imap] and [classifier] blocks
    from the example config with the values from the wizard."""
    import re
    new_imap = (
        "[imap]\n"
        f'host = "{host}"\n'
        f"port = {port}\n"
        f'user = "{user}"\n'
        f'password = "{password}"\n'
        f'folder = "{folder}"\n'
    )
    new_classifier = "[classifier]\n" + classifier_block + "\n"

    out = re.sub(
        r"\[imap\][\s\S]*?(?=\n\[)", new_imap, template, count=1,
    )
    out = re.sub(
        r"\[classifier\][\s\S]*?(?=\n\[)", new_classifier, out, count=1,
    )
    return out


# ── thin wrappers over the other modules ───────────────────────

def cmd_sync(args) -> int:
    from .sync import sync as run_sync
    c = cfg.load()
    run_sync(c)
    return 0


def cmd_classify(args) -> int:
    from .classify import classify_unlabelled
    c = cfg.load()
    classify_unlabelled(c)
    return 0


def cmd_up(args) -> int:
    import uvicorn
    c = cfg.load()
    uvicorn.run("mailkind.web.app:app",
                host=c.web.host, port=c.web.port,
                factory=False, reload=args.reload)
    return 0


def cmd_doctor(args) -> int:
    print(f"mailkind {__version__}")
    print(f"python:  {sys.version.split()[0]}")
    print(f"config:  {cfg.CONFIG_PATH} "
          f"({'exists' if cfg.CONFIG_PATH.exists() else 'MISSING — run `mailkind init`'})")
    try:
        c = cfg.load()
    except SystemExit as e:
        print(f"✗ {e}")
        return 1
    print(f"db:      {c.storage_path} "
          f"({'exists' if c.storage_path.exists() else 'not yet — first sync will create it'})")
    print(f"imap:    {c.imap.host}:{c.imap.port}  user={c.imap.user}")
    print(f"classif: {c.classifier.kind}")
    print(f"web:     http://{c.web.host}:{c.web.port}")
    return 0


# ── entry ──────────────────────────────────────────────────────

def main():
    p = argparse.ArgumentParser(prog="mailkind",
                                description="Mail that works for you.")
    p.add_argument("--version", action="version", version=f"mailkind {__version__}")
    sub = p.add_subparsers(dest="cmd", required=True)

    sp = sub.add_parser("init", help="interactive first-time setup")
    sp.add_argument("--force", action="store_true",
                    help="overwrite existing config without prompting")
    sp.set_defaults(func=cmd_init)

    sp = sub.add_parser("sync", help="pull new messages from IMAP")
    sp.set_defaults(func=cmd_sync)

    sp = sub.add_parser("classify", help="classify unlabelled messages")
    sp.set_defaults(func=cmd_classify)

    sp = sub.add_parser("up", help="start the web dashboard")
    sp.add_argument("--reload", action="store_true",
                    help="hot-reload on code changes (dev only)")
    sp.set_defaults(func=cmd_up)

    sub.add_parser("doctor", help="print environment + config sanity check") \
       .set_defaults(func=cmd_doctor)

    args = p.parse_args()
    sys.exit(args.func(args))


if __name__ == "__main__":
    main()
