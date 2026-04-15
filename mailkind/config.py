"""Config loading.  Single source of truth: ~/.config/mailkind/config.toml"""

import os
import sys
from dataclasses import dataclass, field
from pathlib import Path

try:
    import tomllib                    # Python 3.11+
except ImportError:                   # pragma: no cover
    import tomli as tomllib           # type: ignore

CONFIG_DIR = Path(os.environ.get("MAILKIND_CONFIG_DIR",
                                 Path.home() / ".config" / "mailkind"))
CONFIG_PATH = CONFIG_DIR / "config.toml"


@dataclass
class ImapConfig:
    host: str
    user: str
    password: str
    port: int = 993
    folder: str = "INBOX"


@dataclass
class ClassifierConfig:
    kind: str = "regex"
    endpoint: str = ""
    model: str = ""


@dataclass
class WebConfig:
    host: str = "127.0.0.1"
    port: int = 8765


@dataclass
class Category:
    key: str
    label: str
    colour: str
    icon: str = "dot"


@dataclass
class Rule:
    category: str
    field: str            # "from" | "subject" | "body"
    pattern: str


@dataclass
class Config:
    imap: ImapConfig
    storage_path: Path
    classifier: ClassifierConfig
    web: WebConfig
    categories: list[Category] = field(default_factory=list)
    rules: list[Rule] = field(default_factory=list)


DEFAULT_CATEGORIES = [
    Category("needs_reply", "needs reply", "#00d96e", "inbox"),
    Category("fyi",         "fyi",         "#00c8e8", "info"),
    Category("automated",   "automated",   "#a366ff", "bot"),
    Category("promotional", "promo",       "#ff4da6", "megaphone"),
    Category("spam",        "spam",        "#ff3838", "trash"),
]


def load(path: Path = CONFIG_PATH) -> Config:
    if not path.exists():
        sys.exit(
            f"config not found at {path}\n"
            f"run `mailkind init` to create one, or set MAILKIND_CONFIG_DIR"
        )
    with open(path, "rb") as f:
        data = tomllib.load(f)

    imap = data.get("imap") or {}
    storage = data.get("storage") or {}
    classifier = data.get("classifier") or {}
    web = data.get("web") or {}

    storage_path = Path(os.path.expanduser(storage.get("path", "~/.mailkind/mail.db")))

    cats_raw = data.get("categories") or []
    categories = [Category(**c) for c in cats_raw] if cats_raw else DEFAULT_CATEGORIES

    rules_raw = data.get("rules") or []
    rules = [Rule(**r) for r in rules_raw]

    return Config(
        imap=ImapConfig(**imap),
        storage_path=storage_path,
        classifier=ClassifierConfig(**classifier),
        web=WebConfig(**web),
        categories=categories,
        rules=rules,
    )


def write_default(path: Path = CONFIG_PATH) -> Path:
    """Write the example config to `path`.  Returns the final path."""
    path.parent.mkdir(parents=True, exist_ok=True)
    # Use the shipped example config as the template
    example = Path(__file__).parent.parent / "config.example.toml"
    path.write_text(example.read_text())
    return path
