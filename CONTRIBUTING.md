# Contributing to mailkind

Thanks for looking. mailkind is for people who find traditional inboxes hostile. We especially want contributors who know that experience first-hand or who work on inclusive design.

## Quick start (dev)

```bash
git clone https://github.com/<yourname>/mailkind
cd mailkind
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"

mailkind init    # interactive setup
mailkind sync
mailkind up --reload
```

## The design principles are load-bearing

Before opening a PR that touches the UI, read the **Design principles** section of the README. The short version:

- One primary thing per screen.
- Default to "needs your attention."
- Respect `prefers-reduced-motion`.
- Colour + icon + word on every status — colour-blind safe.
- No auto-moving content. No infinite scroll. No badges baiting the user back.

If a change breaks one of these, make the case for it in the PR description.

## Good first PRs

- Add a provider preset to `mailkind/providers.py` (e.g. Zoho, Mail.ru, Tutanota).
- Add a regex rule to `config.example.toml` that catches a common pattern (e.g. GitHub notifications, Stripe receipts).
- Fix a cross-IMAP-provider sync quirk with a concrete repro.
- Translate the UI strings.

## Tests

```bash
pytest -q
```

Please add tests for anything touching classification rules, IMAP parsing, or the schema.

## Scope

mailkind is deliberately **not** a full email client. It's a triage reader.
Compose / reply / send may appear later as an optional module. The default shape stays lean.

## Accessibility ≠ after-the-fact

If you're adding a new screen, keyboard navigation, focus outlines, colour contrast and motion sensitivity aren't nice-to-haves. They're part of done.

## Conduct

Be kind. The whole point of this project is that a tool shouldn't make a person feel bad. Extend that to the issue tracker and PR threads.
