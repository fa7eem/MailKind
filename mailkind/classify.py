"""Message classifier.

Two strategies, picked via config:
  - regex:   rule-based.  Fast, runs on anything, zero setup.
  - llm:     send each unlabelled body to a local LLM endpoint and let it label.

Both write the result into messages.category.
"""

import json
import re
import urllib.request
from typing import Optional

from .config import Config, Rule
from .db import connect


# ── Regex classifier ────────────────────────────────────────────

def _compile_rules(rules: list[Rule]):
    out = []
    for r in rules:
        try:
            out.append((r.category, r.field, re.compile(r.pattern)))
        except re.error:
            # Skip invalid patterns rather than crash
            continue
    return out


def classify_regex(*, subject: str, from_addr: str, body: str,
                   rules) -> tuple[str, float]:
    fields = {
        "subject": subject or "",
        "from":    from_addr or "",
        "body":    body or "",
    }
    for category, field, pat in rules:
        hay = fields.get(field, "")
        if pat.search(hay):
            return category, 0.8
    return "needs_reply", 0.4         # fall-through default


# ── LLM classifier (optional) ──────────────────────────────────

def classify_llm(*, subject: str, from_addr: str, body: str,
                 categories: list[str], endpoint: str, model: str) -> tuple[str, float]:
    system = (
        "You categorize emails. Respond with EXACTLY ONE word from this list "
        "and nothing else: " + ", ".join(categories)
    )
    user = f"From: {from_addr}\nSubject: {subject}\n\n{(body or '')[:1200]}"
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user",   "content": user},
        ],
        "stream": False,
        "options": {"temperature": 0.0},
    }
    data = json.dumps(payload).encode()
    req = urllib.request.Request(endpoint, data=data,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        resp = json.loads(r.read().decode())
    # Both Ollama (/api/chat) and OpenAI-compatible (/v1/chat/completions) shapes
    out = ""
    if isinstance(resp, dict):
        if "message" in resp and isinstance(resp["message"], dict):
            out = resp["message"].get("content") or ""
        elif "choices" in resp:
            out = resp["choices"][0].get("message", {}).get("content", "")
    word = re.split(r"[\s\.,;:!?]", out.strip().lower(), maxsplit=1)[0]
    if word in categories:
        return word, 0.9
    # Fuzzy substring fallback
    for cat in categories:
        if cat in out.lower():
            return cat, 0.7
    return "needs_reply", 0.3


# ── Driver ─────────────────────────────────────────────────────

def classify_unlabelled(c: Config) -> int:
    cats = [cat.key for cat in c.categories]
    rules = _compile_rules(c.rules)
    classified = 0

    with connect(c.storage_path) as con:
        cur = con.cursor()
        rows = cur.execute(
            """SELECT id, subject, from_addr, body
               FROM messages
               WHERE direction = 'in' AND category IS NULL AND body IS NOT NULL"""
        ).fetchall()
        print(f"classifying {len(rows)} message(s) with kind={c.classifier.kind}")

        for r in rows:
            if c.classifier.kind == "llm":
                try:
                    cat, conf = classify_llm(
                        subject=r["subject"], from_addr=r["from_addr"],
                        body=r["body"], categories=cats,
                        endpoint=c.classifier.endpoint,
                        model=c.classifier.model,
                    )
                except Exception as e:
                    print(f"  [{r['id']}] LLM failed: {e}  → falling back to regex")
                    cat, conf = classify_regex(
                        subject=r["subject"], from_addr=r["from_addr"],
                        body=r["body"], rules=rules,
                    )
            else:
                cat, conf = classify_regex(
                    subject=r["subject"], from_addr=r["from_addr"],
                    body=r["body"], rules=rules,
                )
            cur.execute(
                "UPDATE messages SET category = ?, confidence = ? WHERE id = ?",
                (cat, conf, r["id"]),
            )
            classified += 1

    print(f"classified: {classified}")
    return classified
