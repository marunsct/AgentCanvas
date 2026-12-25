"""The languages of what the server writes for people (HELP-12): approval notifications, result messages and failure
alerts, and the wording the public pages get from the API (share links, forms, run summaries, approval links).

Messages live in `messages/<locale>.json`, one flat object of key -> message, in the web app's format (a small part
of ICU MessageFormat, apps/web/src/i18n/messages.ts): `{name}`, `{n, plural, one {# day} other {# days}}` and
`{kind, select, input {Question} other {Approval}}`. A key a language lacks falls back to English.

Which language: a person's own choice where there is one (the web app), else the organisation's default
(`default_locale` in its settings), else the server's (AGENTCANVAS_DEFAULT_LOCALE, English unless set). `auto` means
the reader's browser language (Accept-Language) where the reader has a browser (a public page), English otherwise
(an e-mail). English stays exactly what it was before languages existed.
"""

from __future__ import annotations

import json
import re
from datetime import datetime
from functools import cache
from pathlib import Path
from typing import Any

SUPPORTED = ("en", "de")
CHOICES = (*SUPPORTED, "auto")
DEFAULT = "en"
_DIR = Path(__file__).parent / "messages"


@cache
def catalogue(locale: str) -> dict[str, str]:
    path = _DIR / f"{locale}.json"
    return json.loads(path.read_text(encoding="utf-8")) if locale in SUPPORTED and path.exists() else {}


@cache
def _recipe_texts(locale: str) -> dict[str, str]:
    path = Path(__file__).parent / "recipes" / f"{locale}.json"
    return json.loads(path.read_text(encoding="utf-8")) if locale in SUPPORTED and path.exists() else {}


def recipe_text(text: str, locale: str | None) -> str:
    """A wizard's own text (registry/recipes/*.json, written in English) in `locale`: `recipes/<locale>.json` maps the
    English text to its translation, so a text that changed shows in English until it is translated again."""
    return _recipe_texts(supported(locale) or DEFAULT).get(text, text)


def supported(tag: str | None) -> str | None:
    """A language this server writes, from a tag ("de-CH" -> "de"); None when it has none."""
    if not tag:
        return None
    base = re.split(r"[-_]", tag.strip().lower(), maxsplit=1)[0]
    return base if base in SUPPORTED else None


def negotiate(accept_language: str | None) -> str | None:
    """The best language of an Accept-Language header this server writes, by the header's q-values; None for none."""
    wanted: list[tuple[float, int, str]] = []
    for i, part in enumerate((accept_language or "").split(",")[:20]):
        tag, _, params = part.strip().partition(";")
        q = 1.0
        m = re.search(r"q=([0-9.]+)", params)
        if m:
            try:
                q = float(m.group(1))
            except ValueError:
                q = 0.0
        if tag and q > 0:
            wanted.append((-q, i, tag))
    for _, _, tag in sorted(wanted):
        if (found := supported(tag)) is not None:
            return found
    return None


def resolve(choice: str | None, accept_language: str | None = None) -> str:
    """The language to write in: `choice` (a person's or an organisation's), with `auto` read from the reader's
    Accept-Language (English when there is none, as in an e-mail)."""
    if choice == "auto":
        return negotiate(accept_language) or DEFAULT
    return supported(choice) or DEFAULT


def choice(settings: Any, org_settings: dict[str, Any] | None) -> str:
    """The organisation's default language choice (en, de or auto): its own, else the server's."""
    own = (org_settings or {}).get("default_locale")
    return own if own in CHOICES else getattr(settings, "default_locale", DEFAULT)


async def org_choice(session: Any, settings: Any, org_id: str) -> str:
    """`choice` for an organisation by id."""
    from sqlalchemy import select

    from agentcanvas.db.models import Organization

    own = await session.scalar(select(Organization.settings).where(Organization.id == org_id))
    return choice(settings, own)


async def page_locale(request: Any, project_id: str | None) -> str:
    """A public page's language: its organisation's choice (through the cache the rate limits read), `auto` read
    from the visitor's Accept-Language."""
    org = await request.app.state.org_settings.for_project(request.app.state.settings, project_id)
    return resolve(org.default_locale, request.headers.get("accept-language"))


READER = "x-agentcanvas-locale"  # the language the web app shows, sent with its requests unless it is English


def reader(request: Any) -> str:
    """The language the asking page shows, for sentences made on the way (a refusal, a warning): what the web app says
    it is (`READER`). Every other client gets English, whatever its Accept-Language: scripts read these texts."""
    return supported(request.headers.get(READER)) or DEFAULT


async def for_person(session: Any, settings: Any, user_id: str, org_id: str, accept_language: str | None = None) -> str:
    """A signed-in person's language: their own choice (preferences.locale), else their organisation's."""
    from sqlalchemy import select

    from agentcanvas.db.models import AppUser

    prefs = await session.scalar(select(AppUser.preferences).where(AppUser.id == user_id))
    own = supported((prefs or {}).get("locale")) if isinstance(prefs, dict) else None
    return own or resolve(await org_choice(session, settings, org_id), accept_language)


# ------------------------------------------------------------------------------------------ message format ---
Part = str | tuple[Any, ...]  # text, ("arg", name), ("hash",), ("plural"|"select", name, {option: [parts]})


class MessageError(ValueError):
    pass


def parse(src: str) -> list[Part]:
    """A message's parts (the web app's messages.ts, in Python); MessageError on a malformed one."""
    i = 0

    def fail(why: str) -> None:
        raise MessageError(f"{why} at {i} in {src!r}")

    def until(stop: str) -> str:
        nonlocal i
        start = i
        while i < len(src) and src[i] not in stop:
            i += 1
        return src[start:i]

    def space() -> None:
        nonlocal i
        while i < len(src) and src[i].isspace():
            i += 1

    def parts(in_option: bool) -> list[Part]:
        nonlocal i
        out: list[Part] = []
        text = ""
        while i < len(src):
            c = src[i]
            if c == "}":
                if in_option:
                    break
                fail("an unmatched }")
            if c == "{":
                if text:
                    out.append(text)
                    text = ""
                out.append(arg())
                continue
            if c == "#" and in_option:
                if text:
                    out.append(text)
                    text = ""
                out.append(("hash",))
                i += 1
                continue
            text += c
            i += 1
        if text:
            out.append(text)
        return out

    def arg() -> Part:
        nonlocal i
        i += 1
        name = until(",}").strip()
        if not re.fullmatch(r"[A-Za-z_]\w*", name):
            fail(f"a bad placeholder name {name!r}")
        if i < len(src) and src[i] == "}":
            i += 1
            return ("arg", name)
        if i >= len(src) or src[i] != ",":
            fail("an unclosed {")
        i += 1
        kind = until(",}").strip()
        if kind not in ("plural", "select"):
            fail(f"an unknown kind {kind!r}")
        if i >= len(src) or src[i] != ",":
            fail(f"a {kind} without options")
        i += 1
        options: dict[str, list[Part]] = {}
        while True:
            space()
            if i >= len(src):
                fail("an unclosed {")
            if src[i] == "}":
                i += 1
                break
            key = until(" \t\n{}")
            space()
            if not key or i >= len(src) or src[i] != "{":
                fail("an option without a {message}")
            i += 1
            options[key] = parts(True)
            if i >= len(src) or src[i] != "}":
                fail("an unclosed option")
            i += 1
        if "other" not in options:
            fail(f'a {kind} without "other"')
        return (kind, name, options)

    return parts(False)


def placeholders(parts: list[Part]) -> set[str]:
    out: set[str] = set()
    for p in parts:
        if isinstance(p, tuple) and p[0] in ("arg", "plural", "select"):
            out.add(p[1])
            if p[0] != "arg":
                for option in p[2].values():
                    out |= placeholders(option)
    return out


def _plural(locale: str, n: float) -> str:
    # English and German (the languages so far) share their rules: one for exactly 1, else other
    return "one" if n == 1 else "other"


def _render(parts: list[Part], values: dict[str, Any], locale: str, hash_: float | None = None) -> str:
    out: list[str] = []
    for p in parts:
        if isinstance(p, str):
            out.append(p)
        elif p[0] == "hash":
            out.append("#" if hash_ is None else _number(hash_))
        elif p[0] == "arg":
            v = values.get(p[1])
            out.append("{" + p[1] + "}" if v is None else _number(v) if isinstance(v, int | float) else str(v))
        elif p[0] == "plural":
            try:
                n = float(values.get(p[1]))  # type: ignore[arg-type]
            except (TypeError, ValueError):
                n = float("nan")
            exact = p[2].get(f"={_number(n)}")
            chosen = exact if exact is not None else p[2].get(_plural(locale, n), p[2]["other"])
            out.append(_render(chosen, values, locale, n))
        else:
            out.append(_render(p[2].get(str(values.get(p[1])), p[2]["other"]), values, locale, hash_))
    return "".join(out)


def _number(v: float) -> str:
    return str(int(v)) if isinstance(v, float) and v.is_integer() else str(v)


@cache
def _parsed(locale: str, key: str) -> tuple[list[Part], str]:
    src = catalogue(locale).get(key)
    if src is None:
        src, locale = catalogue(DEFAULT).get(key), DEFAULT
    if src is None:
        return [key], DEFAULT
    return parse(src), locale


def t(key: str, /, locale: str | None = DEFAULT, **values: Any) -> str:
    """The message `key` in `locale` (English when it lacks one), with `values` in its placeholders."""
    parts, used = _parsed(supported(locale) or DEFAULT, key)
    return _render(parts, values, used)


class Said(str):
    """A sentence in English that remembers which message it is, so that whoever shows it to a person can say it in
    their language (`tell`): the code that finds out what is wrong rarely knows who reads it. Anywhere else (a log, a
    stored error, an API client's test) it is the English text, as before."""

    key: str
    values: dict[str, Any]
    capital: bool = False


def said(key: str, /, **values: Any) -> Said:
    """The message `key` in English, still translatable. A value may be such a message too."""
    out = Said(t(key, DEFAULT, **values))
    out.key, out.values = key, values
    return out


def tell(text: str, locale: str | None) -> str:
    """`text` in `locale` when it is a message that knows its key; anything else as it is."""
    if not isinstance(text, Said):
        return text
    if (supported(locale) or DEFAULT) == DEFAULT:
        return str(text)
    own = t(text.key, locale, **{k: tell(v, locale) if isinstance(v, str) else v for k, v in text.values.items()})
    return own[:1].upper() + own[1:] if text.capital else own


def capital(text: str) -> str:
    """`text` with a capital first letter, translatable if it was."""
    big = text[:1].upper() + text[1:]
    if not isinstance(text, Said):
        return big
    out = Said(big)
    out.key, out.values, out.capital = text.key, text.values, True
    return out


def when(dt: datetime, locale: str | None = DEFAULT) -> str:
    """A time in a message, always UTC: "2026-12-24 10:30 UTC" in English, "24.12.2026 10:30 UTC" in German."""
    return dt.strftime(t("format.datetime", locale))
