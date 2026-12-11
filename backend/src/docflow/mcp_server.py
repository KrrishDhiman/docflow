"""Phase 12 MCP server exposing tenant-scoped hybrid search and extraction lookup tools."""

from __future__ import annotations

import uuid
from typing import Any

from mcp.server.mcpserver import MCPServer
from sqlalchemy import select

from docflow.db.models import Extraction
from docflow.db.session import tenant_async_session
from docflow.services.search import hybrid_search

mcp = MCPServer("DocFlow MCP Server")


@mcp.tool()
async def search_documents_tool(tenant_id: str, query: str, limit: int = 5) -> list[dict[str, Any]]:
    """Run tenant-scoped hybrid search (pgvector + FTS + RRF) across workspace documents."""
    tid = uuid.UUID(tenant_id)
    async with tenant_async_session(tid) as session:
        hits = await hybrid_search(session, tenant_id=tid, query=query, limit=limit)
        return [
            {
                "document_id": str(h.document_id),
                "filename": h.filename,
                "page": h.page,
                "score": h.score,
                "text": h.text,
                "bbox": h.bbox,
            }
            for h in hits
        ]


@mcp.tool()
async def get_extraction_tool(tenant_id: str, document_id: str) -> dict[str, Any]:
    """Retrieve the latest structured invoice extraction for a document within a tenant."""
    tid = uuid.UUID(tenant_id)
    did = uuid.UUID(document_id)
    async with tenant_async_session(tid) as session:
        ext = (
            await session.execute(
                select(Extraction)
                .where(Extraction.document_id == did)
                .order_by(Extraction.version.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        if ext is None:
            return {"found": False, "document_id": document_id}
        return {
            "found": True,
            "extraction_id": str(ext.id),
            "document_id": str(ext.document_id),
            "status": ext.status,
            "fields": ext.fields,
            "confidences": ext.confidences,
            "validation_errors": ext.validation_errors,
        }


if __name__ == "__main__":
    mcp.run()
