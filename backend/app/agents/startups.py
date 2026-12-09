"""Startup Intelligence (PART 8.2): launches, funding, acquisitions.

Financial figures are recorded ONLY when explicitly present in the source
text. Announced funding is never mixed with estimated valuations.
"""
from __future__ import annotations

import re
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import ensure_utc, utcnow
from ..models.content import Article
from ..models.intelligence import StartupSignal
from ..models.source import Source

_AMOUNT_RE = re.compile(
    r"\$\s?(\d+(?:\.\d+)?)\s*(million|billion|m|b)\b", re.I)
_RAISES_RE = re.compile(
    r"([A-Z][A-Za-z0-9&.\- ]{1,40}?)\s+(?:raises|raised|secures|secured|closes|closed|announces|announced)\b")
_ACQUIRES_RE = re.compile(
    r"([A-Z][A-Za-z0-9&.\- ]{1,40}?)\s+(?:acquires|acquired|to acquire|buys)\s+([A-Z][A-Za-z0-9&.\- ]{1,40})")
_LAUNCH_RE = re.compile(
    r"([A-Z][A-Za-z0-9&.\- ]{1,40}?)\s+(?:launches|launched|unveils|unveiled|releases|released|debuts)\s+([A-Za-z0-9&.\- ]{1,60})")
_INVESTOR_RE = re.compile(
    r"\bled by ([A-Z][A-Za-z0-9&.\- ]{1,60}?)(?:[,.]|\s+with|\s+and|\s*$)")
_VALUATION_RE = re.compile(r"\bvaluation\b", re.I)


def _amount_usd(text: str) -> float | None:
    m = _AMOUNT_RE.search(text)
    if not m:
        return None
    value = float(m.group(1))
    unit = m.group(2).lower()
    return value * (1e9 if unit in ("billion", "b") else 1e6)


def detect_startup_signals(db: Session, *, days: int = 7) -> list[StartupSignal]:
    cutoff = utcnow() - timedelta(days=days)
    articles = db.execute(
        select(Article).where(Article.collected_at >= cutoff,
                              Article.duplicate_of_id.is_(None))
    ).scalars().all()
    created: list[StartupSignal] = []
    for article in articles:
        text = f"{article.title}. {article.summary}"
        signals: list[dict] = []

        m = _ACQUIRES_RE.search(article.title)
        if m:
            signals.append({"type": "acquisition", "company": m.group(1).strip(),
                            "product": m.group(2).strip(), "confidence": 0.75})
        m = _RAISES_RE.search(article.title)
        if m and re.search(r"raises|raised|secures|secured|closes|closed", article.title, re.I):
            amount = _amount_usd(text)
            is_estimate = bool(_VALUATION_RE.search(text)) and amount is None
            investors = [i.group(1).strip() for i in _INVESTOR_RE.finditer(text)]
            signals.append({"type": "funding", "company": m.group(1).strip(),
                            "amount": amount, "is_estimate": is_estimate,
                            "investors": investors,
                            "confidence": 0.8 if amount is not None else 0.55})
        m = _LAUNCH_RE.search(article.title)
        if m:
            signals.append({"type": "launch", "company": m.group(1).strip(),
                            "product": m.group(2).strip(), "confidence": 0.65})
        if not signals and article.category == "business":
            if re.search(r"\bstartup\b", text, re.I):
                signals.append({"type": "launch", "company": "", "product": "", "confidence": 0.35})

        source = db.get(Source, article.source_id)
        for sig in signals:
            company = sig.get("company", "")[:255]
            exists = db.execute(select(StartupSignal).where(
                StartupSignal.article_id == article.id,
                StartupSignal.signal_type == sig["type"],
                StartupSignal.company == company)).scalar_one_or_none()
            if exists:
                continue
            confidence = sig["confidence"] * (source.reliability_weight if source else 0.6)
            signal = StartupSignal(
                signal_type=sig["type"], company=company,
                product=sig.get("product", "")[:255],
                funding_amount_usd=sig.get("amount"),
                funding_is_estimate=sig.get("is_estimate", False),
                investors=sig.get("investors", []),
                announced_at=ensure_utc(article.published_at) or ensure_utc(article.collected_at),
                article_id=article.id, confidence=round(min(0.95, confidence), 3),
                extraction_method="rules",
                detail={"source_domain": source.domain if source else "",
                        "note": "amount recorded only if explicitly announced" if sig.get("amount") else
                                "no explicit amount in source text"},
            )
            db.add(signal)
            created.append(signal)
    db.commit()
    return created