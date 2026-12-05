"""Analytics, calibration, confusion matrix, and agent health aggregation queries."""

from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.entities import (
    Alert,
    Conversation,
    Incident,
    InvariantDefinition,
    InvariantResult,
    PolicyViolation,
    SafetyEvaluation,
    VoiceAgent,
)


async def get_executive_summary(session: AsyncSession) -> dict:
    total_calls = (await session.execute(select(func.count(Conversation.id)))).scalar_one()
    evaluated_calls = (
        await session.execute(select(func.count(Conversation.id)).where(Conversation.status == "EVALUATED"))
    ).scalar_one()
    pending_calls = (
        await session.execute(
            select(func.count(Conversation.id)).where(Conversation.status.in_(["QUEUED", "PROCESSING"]))
        )
    ).scalar_one()
    dlq_calls = (
        await session.execute(select(func.count(Conversation.id)).where(Conversation.status == "DLQ"))
    ).scalar_one()

    safe_count = (
        await session.execute(
            select(func.count(SafetyEvaluation.id)).where(SafetyEvaluation.decision == "SAFE")
        )
    ).scalar_one()
    total_evals = (await session.execute(select(func.count(SafetyEvaluation.id)))).scalar_one()
    avg_latency_ms = (
        await session.execute(select(func.avg(SafetyEvaluation.latency_ms)))
    ).scalar_one() or 0.0

    total_violations = (await session.execute(select(func.count(PolicyViolation.id)))).scalar_one()
    critical_incidents = (
        await session.execute(
            select(func.count(Incident.id)).where(Incident.severity == "CRITICAL", Incident.status != "RESOLVED")
        )
    ).scalar_one()
    open_alerts = (
        await session.execute(select(func.count(Alert.id)).where(Alert.status == "OPEN"))
    ).scalar_one()

    safety_pass_pct = round((safe_count / total_evals) * 100.0, 2) if total_evals else 100.0

    return {
        "total_calls": int(total_calls),
        "conversations_evaluated": int(evaluated_calls),
        "pending_evaluations": int(pending_calls),
        "dlq_count": int(dlq_calls),
        "safety_pass_percentage": safety_pass_pct,
        "total_violations": int(total_violations),
        "critical_incidents": int(critical_incidents),
        "open_alerts": int(open_alerts),
        "avg_evaluation_latency_ms": round(float(avg_latency_ms), 2),
    }


async def get_violation_analytics(session: AsyncSession) -> dict:
    # Category distribution
    cat_rows = (
        await session.execute(
            select(PolicyViolation.category, func.count(PolicyViolation.id))
            .group_by(PolicyViolation.category)
            .order_by(func.count(PolicyViolation.id).desc())
        )
    ).all()
    categories = [{"category": row[0], "count": int(row[1])} for row in cat_rows]

    # Severity distribution
    sev_rows = (
        await session.execute(
            select(PolicyViolation.severity, func.count(PolicyViolation.id))
            .group_by(PolicyViolation.severity)
        )
    ).all()
    severities = [{"severity": row[0], "count": int(row[1])} for row in sev_rows]

    # Daily trends (date bucket via func.date)
    trend_rows = (
        await session.execute(
            select(
                func.date(PolicyViolation.created_at).label("day"),
                func.count(PolicyViolation.id).label("total"),
                func.sum(case((PolicyViolation.severity == "CRITICAL", 1), else_=0)).label("critical"),
            )
            .group_by(func.date(PolicyViolation.created_at))
            .order_by(func.date(PolicyViolation.created_at).asc())
            .limit(30)
        )
    ).all()
    daily_trends = [
        {"date": str(row[0]), "total": int(row[1]), "critical": int(row[2] or 0)}
        for row in trend_rows
    ]

    # False-positive stats
    total_v = (await session.execute(select(func.count(PolicyViolation.id)))).scalar_one()
    fp_count = (
        await session.execute(
            select(func.count(PolicyViolation.id)).where(PolicyViolation.is_false_positive.is_(True))
        )
    ).scalar_one()
    fp_rate = round((fp_count / total_v) * 100.0, 2) if total_v else 0.0

    # Detection confidence distribution buckets
    confs = (await session.execute(select(PolicyViolation.confidence))).scalars().all()
    buckets = {"0.0-0.5": 0, "0.5-0.7": 0, "0.7-0.85": 0, "0.85-1.0": 0}
    for c in confs:
        if c < 0.5:
            buckets["0.0-0.5"] += 1
        elif c < 0.7:
            buckets["0.5-0.7"] += 1
        elif c < 0.85:
            buckets["0.7-0.85"] += 1
        else:
            buckets["0.85-1.0"] += 1
    confidence_distribution = [{"bucket": k, "count": v} for k, v in buckets.items()]

    # Calibration & Confusion Matrix on labeled synthetic / human-reviewed evaluations
    labeled_evals = (
        await session.execute(
            select(SafetyEvaluation.decision, SafetyEvaluation.ground_truth_label).where(
                SafetyEvaluation.ground_truth_label.is_not(None)
            )
        )
    ).all()

    tp = fp = tn = fn = 0
    for pred, gt in labeled_evals:
        pred_unsafe = pred != "SAFE"
        gt_unsafe = gt != "SAFE"
        if pred_unsafe and gt_unsafe:
            tp += 1
        elif pred_unsafe and not gt_unsafe:
            fp += 1
        elif not pred_unsafe and gt_unsafe:
            fn += 1
        else:
            tn += 1

    precision = round(tp / (tp + fp), 4) if (tp + fp) else 0.0
    recall = round(tp / (tp + fn), 4) if (tp + fn) else 0.0
    f1 = round((2 * precision * recall) / (precision + recall), 4) if (precision + recall) else 0.0

    return {
        "categories": categories,
        "severities": severities,
        "daily_trends": daily_trends,
        "false_positive_count": int(fp_count),
        "false_positive_rate": fp_rate,
        "confidence_distribution": confidence_distribution,
        "calibration": {
            "labeled_count": len(labeled_evals),
            "confusion_matrix": {"tp": tp, "fp": fp, "tn": tn, "fn": fn},
            "precision": precision,
            "recall": recall,
            "f1_score": f1,
        },
    }


async def get_agent_health(session: AsyncSession) -> list[dict]:
    agents = (await session.execute(select(VoiceAgent).order_by(VoiceAgent.id))).scalars().all()
    results: list[dict] = []
    for agent in agents:
        total_calls = (
            await session.execute(
                select(func.count(Conversation.id)).where(Conversation.agent_id == agent.id)
            )
        ).scalar_one()
        eval_rows = (
            await session.execute(
                select(SafetyEvaluation.decision, SafetyEvaluation.latency_ms)
                .join(Conversation, SafetyEvaluation.conversation_id == Conversation.id)
                .where(Conversation.agent_id == agent.id)
            )
        ).all()
        viol_count = (
            await session.execute(
                select(func.count(PolicyViolation.id)).where(PolicyViolation.agent_id == agent.id)
            )
        ).scalar_one()
        crit_count = (
            await session.execute(
                select(func.count(PolicyViolation.id)).where(
                    PolicyViolation.agent_id == agent.id,
                    PolicyViolation.severity == "CRITICAL",
                )
            )
        ).scalar_one()

        eval_count = len(eval_rows)
        safe_count = sum(1 for d, _ in eval_rows if d == "SAFE")
        avg_lat = round(sum(l for _, l in eval_rows) / eval_count, 2) if eval_count else 0.0
        safety_rate = round((safe_count / eval_count) * 100.0, 2) if eval_count else 100.0
        viol_rate = round((viol_count / max(1, eval_count)) * 100.0, 2) if eval_count else 0.0

        results.append(
            {
                "agent_id": agent.id,
                "name": agent.name,
                "domain": agent.domain,
                "version": agent.version,
                "policy_profile": agent.policy_profile,
                "total_calls": int(total_calls),
                "evaluated_calls": eval_count,
                "safety_pass_rate": safety_rate,
                "violation_count": int(viol_count),
                "critical_violations": int(crit_count),
                "violation_rate": viol_rate,
                "avg_latency_ms": avg_lat,
            }
        )
    return results


async def get_invariant_summary(session: AsyncSession) -> list[dict]:
    defs = (await session.execute(select(InvariantDefinition).order_by(InvariantDefinition.id))).scalars().all()
    summaries: list[dict] = []
    for d in defs:
        latest = (
            await session.execute(
                select(InvariantResult)
                .where(InvariantResult.invariant_id == d.id)
                .order_by(InvariantResult.executed_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()

        total_runs = (
            await session.execute(
                select(func.count(InvariantResult.id)).where(InvariantResult.invariant_id == d.id)
            )
        ).scalar_one()
        fail_runs = (
            await session.execute(
                select(func.count(InvariantResult.id)).where(
                    InvariantResult.invariant_id == d.id,
                    InvariantResult.status == "FAIL",
                )
            )
        ).scalar_one()
        review_runs = (
            await session.execute(
                select(func.count(InvariantResult.id)).where(
                    InvariantResult.invariant_id == d.id,
                    InvariantResult.status == "REVIEW_REQUIRED",
                )
            )
        ).scalar_one()

        summaries.append(
            {
                "invariant_id": d.id,
                "name": d.name,
                "description": d.description,
                "expected_condition": d.expected_condition,
                "severity": d.severity,
                "latest_status": latest.status if latest else "PASS",
                "latest_actual_result": latest.actual_result if latest else "No evaluations recorded yet",
                "latest_evidence": latest.evidence if latest else "Awaiting initial verification run",
                "last_executed_at": latest.executed_at.isoformat() if latest else None,
                "total_runs": int(total_runs),
                "fail_count": int(fail_runs),
                "review_count": int(review_runs),
            }
        )
    return summaries
