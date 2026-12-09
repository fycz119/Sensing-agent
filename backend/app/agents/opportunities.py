"""Opportunity Agent (PART 8.3): evidence-backed, explicitly unvalidated ideas."""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import utcnow
from ..models.intelligence import Opportunity, StartupSignal, TrendSnapshot
from ..models.research import ResearchClaim


def generate_opportunities(db: Session, *, days: int = 7) -> list[Opportunity]:
    """Synthesize opportunities from real trend/gap signals. Every opportunity
    references stored evidence and is marked unvalidated."""
    now = utcnow()
    cutoff = now - timedelta(days=days)
    created: list[Opportunity] = []

    trends = db.execute(
        select(TrendSnapshot).where(TrendSnapshot.classification.in_(["emerging", "growing"]))
        .order_by(TrendSnapshot.created_at.desc()).limit(20)
    ).scalars().all()
    for trend in trends:
        title = f"Developer tooling / infrastructure around {trend.topic}"
        exists = db.execute(select(Opportunity).where(Opportunity.title == title,
                                                      Opportunity.period_end >= cutoff)).scalar_one_or_none()
        if exists:
            continue
        from ..models.content import Article

        articles = db.execute(
            select(Article).where(Article.collected_at >= cutoff).order_by(
                Article.importance_score.desc()).limit(300)
        ).scalars().all()
        supporting = [a for a in articles if trend.topic in (a.topics or [])][:5]
        if not supporting:
            continue
        opportunity = Opportunity(
            title=title, opportunity_type="technology_gap",
            description=(f"Topic '{trend.topic}' shows {trend.classification} activity "
                         f"({trend.article_count} articles, {trend.source_diversity} sources, "
                         f"z={trend.z_score}). Potential for tooling, infrastructure or "
                         f"open-source projects serving this growing area."),
            supporting_signals=[{"type": "trend", "topic": trend.topic,
                                 "classification": trend.classification, "z_score": trend.z_score}],
            evidence_article_ids=[str(a.id) for a in supporting],
            competitors=sorted({n for a in supporting for n in a.raw_reference.get("entity_names", [])})[:10],
            market_assumptions=["Demand inferred from publication activity, not from revenue data."],
            technical_feasibility="Requires assessment against the referenced primary sources.",
            commercial_uncertainty="Publication volume does not prove paying demand.",
            risks=["Attention spike may fade", "Incumbents may already cover the need"],
            validation_experiments=["Interview 5 practitioners in the area",
                                   "Prototype the narrowest useful tool and measure adoption"],
            status="unvalidated", generation_method="template",
            period_start=cutoff, period_end=now,
        )
        db.add(opportunity)
        created.append(opportunity)

    gap_claims = db.execute(
        select(ResearchClaim).where(ResearchClaim.claim_type == "sensing_analysis",
                                    ResearchClaim.created_at >= cutoff).limit(50)
    ).scalars().all()
    for claim in gap_claims:
        if "No independent replication" not in claim.text:
            continue
        title = f"Independent replication study (job {str(claim.job_id)[:8]})"
        exists = db.execute(select(Opportunity).where(Opportunity.title == title)).scalar_one_or_none()
        if exists:
            continue
        from ..models.research import Evidence

        evidence = db.execute(select(Evidence).where(Evidence.job_id == claim.job_id).limit(5)).scalars().all()
        db.add(Opportunity(
            title=title, opportunity_type="research_gap",
            description="Research lacks independent verification; a replication or benchmark study would be valuable.",
            supporting_signals=[{"type": "research_gap", "claim": claim.text[:300]}],
            evidence_article_ids=[str(e.article_id) for e in evidence if e.article_id],
            risks=["Replication may confirm original results, reducing novelty"],
            validation_experiments=["Re-run the reported benchmark on independent hardware"],
            status="unvalidated", generation_method="template",
            period_start=cutoff, period_end=now,
        ))
        created.append(db.query(Opportunity).order_by(Opportunity.created_at.desc()).first())
    db.commit()
    return created