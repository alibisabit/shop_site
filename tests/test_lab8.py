
import asyncio

from core.async_analytics import (
    build_full_report,
    sales_by_day,
    sales_by_user,
)
from core.domain import Order, Product, User


def make_order(
    order_id,
    user_id,
    total,
    ts,
    status="paid",
    items=(),
):
    return Order(
        order_id,
        user_id,
        tuple(items),
        total,
        ts,
        status,
    )


def test_sales_by_day():
    orders = [
        make_order("o1", "u1", 1000, "2026-09-01"),
        make_order("o2", "u2", 2000, "2026-09-01"),
        make_order("o3", "u1", 500, "2026-09-02"),
    ]

    result = asyncio.run(
        sales_by_day(
            orders,
            ["2026-09-01", "2026-09-02"],
        )
    )

    assert result == {
        "2026-09-01": 3000,
        "2026-09-02": 500,
    }


def test_sales_by_day_ignores_unpaid_orders():
    orders = [
        make_order("o1", "u1", 1000, "2026-09-01"),
        make_order(
            "o2",
            "u1",
            5000,
            "2026-09-01",
            "cancelled",
        ),
    ]

    result = asyncio.run(
        sales_by_day(orders, ["2026-09-01"])
    )

    assert result["2026-09-01"] == 1000


def test_sales_by_day_empty():
    result = asyncio.run(
        sales_by_day([], ["2026-09-01"])
    )

    assert result == {"2026-09-01": 0}


def test_sales_by_user():
    orders = [
        make_order("o1", "u1", 1000, "2026-09-01"),
        make_order("o2", "u1", 2000, "2026-09-02"),
        make_order("o3", "u2", 500, "2026-09-03"),
    ]

    result = asyncio.run(
        sales_by_user(orders)
    )

    assert result == {
        "u1": 3000,
        "u2": 500,
    }


def test_sales_by_user_ignores_unpaid():
    orders = [
        make_order(
            "o1",
            "u1",
            1000,
            "2026-09-01",
            "cancelled",
        ),
    ]

    result = asyncio.run(
        sales_by_user(orders)
    )

    assert result == {"u1": 0}


def test_full_report():
    orders = (
        make_order(
            "o1",
            "u1",
            1000,
            "2026-09-01",
            items=(("p1", 2),),
        ),
        make_order(
            "o2",
            "u2",
            2000,
            "2026-09-02",
            items=(("p2", 1),),
        ),
    )

    products = (
        Product("p1", "Phone", 100, "c1", ("phone",)),
        Product("p2", "Book", 50, "c2", ("book",)),
    )

    users = (
        User("u1", "User 1", "обычный"),
        User("u2", "User 2", "VIP"),
    )

    report = asyncio.run(
        build_full_report(
            orders,
            products,
            users,
        )
    )

    assert report["total_sales"] == 3000
    assert len(report["paid_orders"]) == 2
    assert len(report["top_products"]) == 2
    assert len(report["top_users"]) == 2
