"""Server-side search, sort and pagination for list endpoints.

Usage:
    items, meta = paginate(query, request.args,
                           sort_columns={"name": User.full_name, "created": User.created_at},
                           search_columns=[User.full_name, User.email],
                           default_sort="-created")
Query parameters: page (1-based), page_size (10/25/50/100), q, sort ("name" or "-name").
"""
from app.extensions import db

PAGE_SIZES = (10, 25, 50, 100)
MAX_PAGE_SIZE = 500


def paginate(query, args, sort_columns, search_columns=(), default_sort=None, default_page_size=25):
    q = (args.get("q") or "").strip()
    if q and search_columns:
        like = f"%{q}%"
        query = query.filter(db.or_(*[column.ilike(like) for column in search_columns]))

    sort_param = (args.get("sort") or default_sort or "").strip()
    order_parts = []
    for part in [p for p in sort_param.split(",") if p][:3]:
        descending = part.startswith("-")
        column = sort_columns.get(part.lstrip("-"))
        if column is not None:
            order_parts.append(column.desc() if descending else column.asc())
    if order_parts:
        query = query.order_by(*order_parts)

    try:
        page = max(1, int(args.get("page", 1)))
    except (TypeError, ValueError):
        page = 1
    try:
        page_size = int(args.get("page_size", default_page_size))
    except (TypeError, ValueError):
        page_size = default_page_size
    page_size = max(1, min(page_size, MAX_PAGE_SIZE))

    total = query.order_by(None).count() if not order_parts else query.count()
    pages = max(1, -(-total // page_size))
    page = min(page, pages)
    items = query.offset((page - 1) * page_size).limit(page_size).all()
    return items, {"total": total, "page": page, "page_size": page_size, "pages": pages, "sort": sort_param, "q": q}
