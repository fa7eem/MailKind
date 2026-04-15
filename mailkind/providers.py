"""Known IMAP provider presets + app-password setup URLs."""

from dataclasses import dataclass


@dataclass
class Provider:
    slug: str
    name: str
    imap_host: str
    imap_port: int = 993
    sent_folder: str = "Sent"          # most common; some providers use different names
    app_password_url: str = ""
    notes: str = ""


PROVIDERS = [
    Provider(
        slug="gmail",
        name="Gmail / Google Workspace",
        imap_host="imap.gmail.com",
        sent_folder="[Gmail]/Sent Mail",
        app_password_url="https://myaccount.google.com/apppasswords",
        notes="2-Step Verification must be on first. Generate a 16-character app "
              "password. Gmail *will* reject your regular password.",
    ),
    Provider(
        slug="icloud",
        name="iCloud / me.com",
        imap_host="imap.mail.me.com",
        sent_folder='"Sent Messages"',
        app_password_url="https://appleid.apple.com/account/manage",
        notes="Sign in to appleid.apple.com → Sign-In and Security → "
              "App-Specific Passwords → Generate.  Needs 2FA on your Apple ID.",
    ),
    Provider(
        slug="outlook",
        name="Outlook / Microsoft 365 / Hotmail",
        imap_host="outlook.office365.com",
        sent_folder="Sent Items",
        app_password_url="https://account.microsoft.com/security",
        notes="Turn on 2-step verification, then: Security → Advanced security "
              "options → Create a new app password.",
    ),
    Provider(
        slug="fastmail",
        name="Fastmail",
        imap_host="imap.fastmail.com",
        sent_folder="Sent",
        app_password_url="https://app.fastmail.com/settings/security/tokens",
        notes="Settings → Privacy & Security → Integrations → New App Password. "
              "Scope: mail (IMAP + SMTP).",
    ),
    Provider(
        slug="yahoo",
        name="Yahoo! Mail",
        imap_host="imap.mail.yahoo.com",
        sent_folder="Sent",
        app_password_url="https://login.yahoo.com/account/security",
        notes="Account Security → Manage app passwords.",
    ),
    Provider(
        slug="proton",
        name="Proton Mail (via Proton Mail Bridge)",
        imap_host="127.0.0.1",
        imap_port=1143,
        sent_folder="Sent",
        app_password_url="https://proton.me/mail/bridge",
        notes="Proton requires their Bridge app running locally. The Bridge "
              "provides IMAP on 127.0.0.1 and generates the password for you.",
    ),
    Provider(
        slug="custom",
        name="Custom / self-hosted IMAP",
        imap_host="",
        sent_folder="Sent",
        notes="Enter your own IMAP host, port, and credentials.",
    ),
]


def guess_from_email(addr: str) -> "Provider | None":
    domain = addr.split("@", 1)[-1].lower().strip()
    if not domain:
        return None
    if domain in ("gmail.com", "googlemail.com") or domain.endswith(".gmail.com"):
        return _get("gmail")
    if domain in ("icloud.com", "me.com", "mac.com"):
        return _get("icloud")
    if domain in ("outlook.com", "hotmail.com", "live.com", "msn.com") \
            or "office365" in domain:
        return _get("outlook")
    if domain in ("fastmail.com", "fastmail.fm"):
        return _get("fastmail")
    if domain in ("yahoo.com", "yahoo.co.uk", "ymail.com"):
        return _get("yahoo")
    if domain in ("proton.me", "protonmail.com", "pm.me"):
        return _get("proton")
    return None


def _get(slug: str):
    return next(p for p in PROVIDERS if p.slug == slug)
