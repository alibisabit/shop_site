
import asyncio
import os
from concurrent.futures import ProcessPoolExecutor

from core.domain import Order, Product, User
from core.lazy import lazy_top_customers
from core.memo import top_products


def _sales_for_day(orders: tuple[Order, ...], day: str):
    """Считает оплаченные продажи за один день."""
    total = sum(
        order.total
        for order in orders
        if order.ts.startswith(day) and order.status == "paid"
    )

    return day, total


def _sales_for_user(orders: tuple[Order, ...], user_id: str):
    """Считает оплаченные заказы одного пользователя."""
    total = sum(
        order.total
        for order in orders
        if order.user_id == user_id and order.status == "paid"
    )

    return user_id, total


async def _run_parallel(worker, orders, keys):
    """Запускает вычисления параллельно в отдельных процессах."""
    if not keys:
        return {}

    workers_count = min(len(keys), os.cpu_count() or 1, 4)

    loop = asyncio.get_running_loop()

    with ProcessPoolExecutor(max_workers=workers_count) as executor:
        tasks = [
            loop.run_in_executor(
                executor,
                worker,
                tuple(orders),
                key,
            )
            for key in keys
        ]

        results = await asyncio.gather(*tasks)

    return dict(results)


async def sales_by_day(
    orders: list[Order],
    days: list[str],
) -> dict[str, int]:
    """Считает продажи по дням."""
    return await _run_parallel(
        _sales_for_day,
        orders,
        days,
    )


async def sales_by_user(
    orders: list[Order],
    user_ids: list[str] | None = None,
) -> dict[str, int]:
    """Считает продажи по пользователям."""
    if user_ids is None:
        user_ids = sorted({
            order.user_id for order in orders
        })

    return await _run_parallel(
        _sales_for_user,
        orders,
        user_ids,
    )


async def build_full_report(
    orders: tuple[Order, ...],
    products: tuple[Product, ...],
    users: tuple[User, ...],
    days: list[str] | None = None,
    top_k: int = 5,
) -> dict:
    """Формирует полный аналитический отчёт."""

    # 1. Оставляем только оплаченные заказы.
    paid_orders = tuple(
        order for order in orders
        if order.status == "paid"
    )

    # 2. Получаем список дней.
    if days is None:
        days = sorted({
            order.ts[:10] for order in paid_orders
        })

    # 3. Запускаем две асинхронные агрегации.
    daily_task = sales_by_day(
        list(paid_orders),
        days,
    )

    users_task = sales_by_user(
        list(paid_orders),
        [user.id for user in users],
    )

    daily_sales, user_sales = await asyncio.gather(
        daily_task,
        users_task,
    )

    # 4. Ленивый расчёт самых активных покупателей.
    top_users = tuple(
        lazy_top_customers(paid_orders, top_k)
    )

    # 5. Получаем популярные товары с использованием кэша.
    best_products = top_products(
        paid_orders,
        products,
        top_k,
    )

    # 6. Возвращаем готовый отчёт.
    return {
        "paid_orders": paid_orders,
        "sales_by_day": daily_sales,
        "sales_by_user": user_sales,
        "total_sales": sum(daily_sales.values()),
        "top_products": best_products,
        "top_users": top_users,
    }
