from fastapi import FastAPI, Query, Response
from typing import Optional
from .endpoints.property_search.controller import PropertySearchController

try:
    from .server import app as app  # type: ignore
except Exception:
    app = FastAPI(title="Housing Ecosystem API")

_property_search_controller = PropertySearchController()

@app.get("/properties/search")
def properties_search(
    response: Response,
    q: Optional[str] = Query(None),
    page: Optional[int] = Query(1, ge=1),
    limit: Optional[int] = Query(25, ge=1),
    status: Optional[str] = Query(None),
    sort: Optional[str] = Query(None),
    direction: Optional[str] = Query(None),
    min_price: Optional[float] = Query(None),
    max_price: Optional[float] = Query(None),
    county: Optional[str] = Query(None),
):
    params = {
        "q": q,
        "page": page,
        "limit": limit,
        "status": status,
        "sort": sort,
        "direction": direction,
        "min_price": min_price,
        "max_price": max_price,
        "county": county,
    }
    result = _property_search_controller.handle(params)

    # set header expected by tests
    total = result.get("total", 0)
    response.headers["x-total-count"] = str(total)

    # tests expect page at top-level (result includes page)
    return result
