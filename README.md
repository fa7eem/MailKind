# mailkind

**Mail that works for you.**

A self-hosted, ADHD-friendly email triage reader. Runs on your laptop. Uses a tiny local LLM — or just regex — to sort what actually needs your attention from everything else. Built for brains that struggle with the 100-unread inbox.

## Why

If you've ever opened your inbox, scrolled past 47 things, forgotten the one that mattered, and closed the tab in despair — this is for you.

mailkind doesn't try to *replace* your email client. It's a read-only triage view that sits in front of your IMAP mailbox and shows you:

- **What needs you** (and nothing else, by default)
- **What's already handled** (replied-to, archived — tucked out of the way)
- **What's noise** (automated stuff, receipts, notifications) — hidden unless you look

Each email is a bright card, one category per colour, big icons. No dense rows. No 6-point-font timestamp. No red notification badge baiting you back in.

## Design principles

- **One primary thing per screen.** Inbox shows replies that need you. Stats shows numbers. No 12-widget dashboards.
- **Default to "needs your attention."** Bounces and auto-replies exist but are tucked behind a filter chip.
- **`prefers-reduced-motion` respected.** No auto-moving content, no carousels, no "you have unread!" red dots blinking at you.
- **Colour + icon + word** on every classification chip — colour-blind safe.
- **Confirm destructive actions, not safe ones.** No "are you sure?" for clicking into a thread.
- **Keyboard-first where it helps, mouse-first where it helps.** Not either/or.

## What it is / isn't

**Is:** a private, local-first inbox triage reader. An inbox layer for ADHD brains.
**Isn't:** a full email client. You still send mail from Gmail / Mail.app / whatever you use today.

## How it works

```
  Your IMAP mailbox
         │
         ▼
    mailkind sync  ──► SQLite database (~/.mailkind/mail.db)
         │
         ▼
    Classifier
    (regex rules by default;
     optional local LLM)
         │
         ▼
    Card dashboard (http://127.0.0.1:8765)
```

Your mail never leaves your machine. No cloud, no telemetry, no analytics.

## Install

Requires Python 3.9+.

```bash
pip install mailkind                  # (once published to PyPI)
# or for now:
pip install git+https://github.com/<yourname>/mailkind
```

## Setup

1. Create a config file:

   ```bash
   mailkind init
   ```

   This writes `~/.config/mailkind/config.toml` with sensible defaults.

2. Add your IMAP credentials. For Gmail/Outlook, generate an **app password** (not your regular password) — it's more secure and what IMAP wants anyway.

   ```toml
   [imap]
   host = "imap.gmail.com"
   port = 993
   user = "you@gmail.com"
   password = "your-app-password"
   ```

3. Pull your mail:

   ```bash
   mailkind sync
   ```

4. Start the dashboard:

   ```bash
   mailkind up
   ```

   Open `http://127.0.0.1:8765` in your browser.

## Classifier options

**Default:** regex rules. Fast, zero-config, runs on any machine. Good enough to catch bounces, newsletters, receipts, and auto-replies.

**Optional:** point at a local LLM via [llama.cpp](https://github.com/ggerganov/llama.cpp) or [Ollama](https://ollama.com/). A 300MB embedding model or a 4B-parameter chat model both run on any laptop made in the last 5 years. Edit `config.toml`:

```toml
[classifier]
kind = "llm"            # or "regex" (default)
endpoint = "http://127.0.0.1:11434/api/chat"   # Ollama default
model = "gemma3:4b"
```

## Categories

Default five. Each is a colour on the card dashboard:

| Category      | Colour | What it means                        |
|---------------|--------|--------------------------------------|
| needs_reply   | Green  | A person wrote to you, expecting an answer |
| fyi           | Cyan   | Informational, no reply expected     |
| automated     | Purple | Receipts, confirmations, notifications |
| promotional   | Pink   | Newsletters, sales, marketing        |
| spam          | Red    | Actual junk                          |

Categories are fully configurable in `config.toml`:

```toml
[[categories]]
key = "needs_reply"
label = "needs reply"
colour = "#00d96e"

[[categories]]
key = "read_later"
label = "read later"
colour = "#00c8e8"
```

## Privacy

- **Your mail stays on your machine.** mailkind stores it in a local SQLite file. Nothing is uploaded.
- **Classifier runs locally** by default. If you enable an LLM-based classifier, it hits whatever endpoint you tell it to — typically a model running on your own laptop.
- **No analytics, no tracking, no remote calls.** The only outbound network connection is to your IMAP server.

## Contributing

Yes please. This is particularly welcoming to:
- People who work in inclusive / accessibility design
- People with ADHD, autism, or other cognitive differences who have opinions about what a "good inbox" feels like
- Anyone who thinks email could be less hostile

See `CONTRIBUTING.md`. Open an issue before big changes.

## License

MIT. Do whatever you want with it.
