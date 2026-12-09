from sqlalchemy import func, select


def paginate(db, query, page, limit, *, transform):
    total = db.scalar(select(func.count()).select_from(query.order_by(None).subquery()))
    items = db.scalars(query.offset((page - 1) * limit).limit(limit))
    return {"items": [transform(item) for item in items], "total": total, "page": page, "limit": limit}


def literal_contains(column, value):
    value = value.replace("!", "!!").replace("%", "!%").replace("_", "!_")
    return column.ilike(f"%{value}%", escape="!")
