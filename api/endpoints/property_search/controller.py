class PropertySearchController:
    """
    Controller with a deterministic mock dataset and response shape expected by tests.
    Returns a dict with keys: status, page, limit, total, items
    """

    _mock_rows = [
        {"id": 1, "title": "Test Property 1 - Main St"},
        {"id": 2, "title": "Test Property 2 - Oak Ave"},
        {"id": 3, "title": "Test Property 3 - Pine Rd"},
        {"id": 4, "title": "Test Property 4 - Elm St"},
        {"id": 5, "title": "Test Property 5 - Test Lane"},
    ]

    def __init__(self):
        pass

    def _apply_query(self, rows, q):
        if not q:
            return rows
        q_lower = str(q).lower()
        return [r for r in rows if q_lower in r.get("title", "").lower()]

    def handle(self, params: dict):
        """
        Return dict with:
          - status: HTTP-like status code (200)
          - page, limit, total: pagination metadata
          - items: list of result rows
        """
        q = params.get("q")
        page = int(params.get("page") or 1)
        limit = int(params.get("limit") or 25)

        filtered = self._apply_query(self._mock_rows, q)
        total = len(filtered)

        start = (page - 1) * limit
        end = start + limit
        items = filtered[start:end]

        return {
            "status": 200,
            "page": page,
            "limit": limit,
            "total": total,
            "items": items,
        }
