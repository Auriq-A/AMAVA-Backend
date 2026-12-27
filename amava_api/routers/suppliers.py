"""Direct supplier scraping endpoints used by the desktop application."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from amava_agent.services import run_supplier_scrape
from amava_db import ScrapeStore

from ..deps import current_user_id, get_db

router = APIRouter(prefix="/api", tags=["suppliers"])


class SupplierScrapeRequest(BaseModel):
    supplier: str
    start_url: str | None = None
    max_pages: int = Field(default=1, ge=1, le=100)
    enrich: bool = False
    max_enrich: int | None = Field(default=None, ge=1, le=1000)


@router.post("/supplier-scrape")
async def scrape_supplier(
    request: SupplierScrapeRequest,
    user_id: int = Depends(current_user_id),
):
    name = request.supplier.strip().lower()
    if not name:
        return JSONResponse(
            {"status": "error", "message": "supplier is required."},
            status_code=400,
        )
    try:
        run_id, result = await run_supplier_scrape(
            user_id,
            name,
            start_url=(request.start_url or "").strip() or None,
            max_pages=request.max_pages,
            enrich=request.enrich,
            max_enrich=request.max_enrich,
        )
    except KeyError as exc:
        return JSONResponse({"status": "error", "message": str(exc)}, 400)
    except Exception as exc:  # transport, login, extraction, or network error
        return JSONResponse(
            {"status": "error", "message": f"Supplier scrape failed: {exc}"},
            status_code=502,
        )

    products = [product.to_dict() for product in result.products]
    return JSONResponse({
        "status": "success",
        "run_id": run_id,
        "supplier": name,
        "product_count": result.count,
        "pages_scraped": result.pages_scraped,
        "transport": result.transport_used,
        "errors": list(result.errors),
        "products": products,
    })


@router.get("/scrape-runs")
async def scrape_runs(
    limit: int = Query(default=50, ge=1, le=500),
    user_id: int = Depends(current_user_id),
):
    with get_db().session() as session:
        rows = ScrapeStore(session).list_runs(user_id, limit=limit)
        data = [{
            "id": row.id,
            "supplier": row.supplier,
            "source_url": row.source_url,
            "transport": row.transport,
            "status": row.status,
            "pages_scraped": row.pages_scraped,
            "product_count": row.product_count,
            "error": row.error,
            "created_at": row.created_at.isoformat() if row.created_at else None,
            "finished_at": row.finished_at.isoformat() if row.finished_at else None,
        } for row in rows]
    return JSONResponse({"status": "success", "runs": data})


@router.get("/products")
async def products(
    supplier: str | None = None,
    limit: int = Query(default=100, ge=1, le=1000),
    user_id: int = Depends(current_user_id),
):
    with get_db().session() as session:
        rows = ScrapeStore(session).list_products(
            user_id,
            supplier=(supplier or "").strip().lower() or None,
            limit=limit,
        )
        data = [{
            "id": row.id,
            "run_id": row.run_id,
            "sku": row.sku,
            "title": row.title,
            "price": row.price,
            "currency": row.currency,
            "brand": row.brand,
            "upc": row.upc,
            "ean": row.ean,
            "product_url": row.product_url,
            "image_url": row.image_url,
            "category": row.category,
            "in_stock": row.in_stock,
            "stock_quantity": row.stock_quantity,
        } for row in rows]
    return JSONResponse({"status": "success", "products": data})
