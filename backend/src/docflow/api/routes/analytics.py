"""SQL analytics endpoints using CTEs and window functions over approved extractions."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from docflow.api.deps import Principal, get_tenant_db, require_roles

router = APIRouter(prefix="/analytics", tags=["analytics"])


class VendorSpendItem(BaseModel):
    vendor: str
    currency: str = "USD"
    invoice_count: int
    total_spend: float
    spend_share_pct: float
    spend_rank: int


class MonthlySpendItem(BaseModel):
    month: str
    currency: str = "USD"
    invoice_count: int
    monthly_spend: float
    cumulative_spend: float
    mom_delta: float | None


class AccuracyPoint(BaseModel):
    bucket_date: str
    extractions_count: int
    corrections_count: int
    estimated_field_accuracy_pct: float
    rolling_avg_accuracy_pct: float


class AccuracySummaryResponse(BaseModel):
    total_documents: int
    approved_documents: int
    needs_review_documents: int
    total_corrections: int
    overall_field_accuracy_pct: float
    avg_latency_ms: float
    total_cost_usd: float
    series: list[AccuracyPoint]


@router.get("/spend-by-vendor", response_model=list[VendorSpendItem])
async def spend_by_vendor(
    principal: Principal = Depends(require_roles("owner", "admin", "reviewer", "viewer")),
    db: AsyncSession = Depends(get_tenant_db),
) -> list[VendorSpendItem]:
    sql = text(
        """
        WITH latest_extractions AS (
            SELECT DISTINCT ON (e.document_id)
                e.document_id,
                e.status,
                COALESCE(NULLIF(TRIM(e.fields->>'vendor'), ''), 'Unknown') AS vendor,
                UPPER(COALESCE(NULLIF(TRIM(e.fields->>'currency'), ''), 'USD')) AS currency,
                COALESCE((e.fields->>'total')::numeric, 0) AS total_amount
            FROM extractions e
            WHERE e.tenant_id = :tid
            ORDER BY e.document_id, e.version DESC
        ),
        approved_extractions AS (
            SELECT * FROM latest_extractions WHERE status = 'approved'
        ),
        vendor_totals AS (
            SELECT
                vendor,
                currency,
                COUNT(*) AS invoice_count,
                ROUND(SUM(total_amount), 2) AS total_spend
            FROM approved_extractions
            GROUP BY vendor, currency
        )
        SELECT
            vendor,
            currency,
            invoice_count,
            total_spend,
            ROUND(
                CASE WHEN SUM(total_spend) OVER (PARTITION BY currency) > 0
                     THEN (total_spend / SUM(total_spend) OVER (PARTITION BY currency)) * 100
                     ELSE 0
                END,
                2
            ) AS spend_share_pct,
            RANK() OVER (PARTITION BY currency ORDER BY total_spend DESC) AS spend_rank
        FROM vendor_totals
        ORDER BY currency ASC, spend_rank ASC, vendor ASC
        """
    )
    rows = (await db.execute(sql, {"tid": str(principal.tenant_id)})).fetchall()
    return [
        VendorSpendItem(
            vendor=str(r.vendor),
            currency=str(r.currency),
            invoice_count=int(r.invoice_count),
            total_spend=float(r.total_spend),
            spend_share_pct=float(r.spend_share_pct),
            spend_rank=int(r.spend_rank),
        )
        for r in rows
    ]


@router.get("/monthly-spend", response_model=list[MonthlySpendItem])
async def monthly_spend(
    principal: Principal = Depends(require_roles("owner", "admin", "reviewer", "viewer")),
    db: AsyncSession = Depends(get_tenant_db),
) -> list[MonthlySpendItem]:
    sql = text(
        """
        WITH latest_extractions AS (
            SELECT DISTINCT ON (e.document_id)
                e.document_id,
                e.status,
                TO_CHAR(
                    COALESCE(NULLIF(e.fields->>'date', '')::date, e.created_at::date),
                    'YYYY-MM'
                ) AS month,
                UPPER(COALESCE(NULLIF(TRIM(e.fields->>'currency'), ''), 'USD')) AS currency,
                COALESCE((e.fields->>'total')::numeric, 0) AS total_amount
            FROM extractions e
            WHERE e.tenant_id = :tid
            ORDER BY e.document_id, e.version DESC
        ),
        approved_extractions AS (
            SELECT * FROM latest_extractions WHERE status = 'approved'
        ),
        monthly AS (
            SELECT
                month,
                currency,
                COUNT(*) AS invoice_count,
                ROUND(SUM(total_amount), 2) AS monthly_spend
            FROM approved_extractions
            GROUP BY month, currency
        )
        SELECT
            month,
            currency,
            invoice_count,
            monthly_spend,
            ROUND(
                SUM(monthly_spend) OVER (PARTITION BY currency ORDER BY month ASC),
                2
            ) AS cumulative_spend,
            ROUND(
                monthly_spend - LAG(monthly_spend) OVER (PARTITION BY currency ORDER BY month ASC),
                2
            ) AS mom_delta
        FROM monthly
        ORDER BY currency ASC, month ASC
        """
    )
    rows = (await db.execute(sql, {"tid": str(principal.tenant_id)})).fetchall()
    return [
        MonthlySpendItem(
            month=str(r.month),
            currency=str(r.currency),
            invoice_count=int(r.invoice_count),
            monthly_spend=float(r.monthly_spend),
            cumulative_spend=float(r.cumulative_spend),
            mom_delta=None if r.mom_delta is None else float(r.mom_delta),
        )
        for r in rows
    ]


@router.get("/accuracy", response_model=AccuracySummaryResponse)
async def extraction_accuracy(
    principal: Principal = Depends(require_roles("owner", "admin", "reviewer", "viewer")),
    db: AsyncSession = Depends(get_tenant_db),
) -> AccuracySummaryResponse:
    summary_sql = text(
        """
        WITH doc_stats AS (
            SELECT
                COUNT(*) AS total_documents,
                COUNT(*) FILTER (WHERE status = 'approved') AS approved_documents,
                COUNT(*) FILTER (WHERE status = 'needs_review') AS needs_review_documents
            FROM documents
            WHERE tenant_id = :tid
        ),
        ext_stats AS (
            SELECT
                COUNT(*) AS total_extractions,
                COALESCE(AVG(latency_ms), 0) AS avg_latency_ms,
                COALESCE(SUM(cost_usd), 0) AS total_cost_usd
            FROM extractions
            WHERE tenant_id = :tid
        ),
        corr_stats AS (
            SELECT COUNT(*) AS total_corrections
            FROM field_corrections
            WHERE tenant_id = :tid
        )
        SELECT
            d.total_documents,
            d.approved_documents,
            d.needs_review_documents,
            e.total_extractions,
            e.avg_latency_ms,
            e.total_cost_usd,
            c.total_corrections
        FROM doc_stats d, ext_stats e, corr_stats c
        """
    )
    s = (await db.execute(summary_sql, {"tid": str(principal.tenant_id)})).one()
    total_fields = max(1, int(s.total_extractions) * 7)
    overall_acc = (
        round(max(0.0, (1.0 - (int(s.total_corrections) / total_fields)) * 100.0), 2)
        if int(s.total_extractions) > 0
        else 100.0
    )

    series_sql = text(
        """
        WITH daily_ext AS (
            SELECT
                created_at::date AS bucket_date,
                COUNT(*) AS extractions_count
            FROM extractions
            WHERE tenant_id = :tid
            GROUP BY created_at::date
        ),
        daily_corr AS (
            SELECT
                created_at::date AS bucket_date,
                COUNT(*) AS corrections_count
            FROM field_corrections
            WHERE tenant_id = :tid
            GROUP BY created_at::date
        ),
        daily AS (
            SELECT
                e.bucket_date,
                e.extractions_count,
                COALESCE(c.corrections_count, 0) AS corrections_count,
                ROUND(
                    GREATEST(
                        0.0,
                        (
                            1.0
                            - (
                                COALESCE(c.corrections_count, 0)::numeric
                                / GREATEST(1, e.extractions_count * 7)
                            )
                        ) * 100.0
                    ),
                    2
                ) AS est_acc
            FROM daily_ext e
            LEFT JOIN daily_corr c ON c.bucket_date = e.bucket_date
        )
        SELECT
            TO_CHAR(bucket_date, 'YYYY-MM-DD') AS bucket_date,
            extractions_count,
            corrections_count,
            est_acc,
            ROUND(
                AVG(est_acc) OVER (
                    ORDER BY bucket_date ASC
                    ROWS BETWEEN 6 PRECEDING AND CURRENT ROW
                ),
                2
            ) AS rolling_acc
        FROM daily
        ORDER BY bucket_date ASC
        """
    )
    series_rows = (await db.execute(series_sql, {"tid": str(principal.tenant_id)})).fetchall()

    return AccuracySummaryResponse(
        total_documents=int(s.total_documents),
        approved_documents=int(s.approved_documents),
        needs_review_documents=int(s.needs_review_documents),
        total_corrections=int(s.total_corrections),
        overall_field_accuracy_pct=overall_acc,
        avg_latency_ms=round(float(s.avg_latency_ms), 1),
        total_cost_usd=round(float(s.total_cost_usd), 6),
        series=[
            AccuracyPoint(
                bucket_date=str(r.bucket_date),
                extractions_count=int(r.extractions_count),
                corrections_count=int(r.corrections_count),
                estimated_field_accuracy_pct=float(r.est_acc),
                rolling_avg_accuracy_pct=float(r.rolling_acc),
            )
            for r in series_rows
        ],
    )
