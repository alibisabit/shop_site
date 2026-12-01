import time

import streamlit as st
import asyncio

from core.ftypes import safe_product, validate_order
from core.frp import create_store_bus
from core.service import AnalyticsService, CatalogService, OrderService
from core.lazy import iter_orders_by_day, lazy_top_customers
from core.memo import top_products
from core.recursion import collect_products_recursive
from core.transforms import (
    by_price_range,
    by_tag,
    load_seed,
    total_sales,
)
from core.async_analytics import (
    build_full_report,
    sales_by_day,
)

st.set_page_config(
    page_title="Аналитика интернет-магазина",
    page_icon="🛒",
    layout="wide",
)

st.title("🛒 Аналитика интернет-магазина")

menu = st.sidebar.selectbox(
    "Меню",
    [
        "Overview",
        "Data",
        "Functional Core",
        "Maybe / Either",
        "Pipelines",
        "Async/FRP",
        "Services / Daily Report",
        "Reports",
    ],
)

try:
    (
        categories,
        products,
        users,
        carts,
        orders,
        payments,
        events,
        discounts,
    ) = load_seed("data/seed.json")
except FileNotFoundError:
    st.error("Файл data/seed.json не найден.")
    st.stop()


if menu == "Overview":
    st.header("Обзор")

    col1, col2, col3, col4 = st.columns(4)

    col1.metric("Пользователи", len(users))
    col2.metric("Товары", len(products))
    col3.metric("Заказы", len(orders))
    col4.metric(
        "Продажи",
        f"{total_sales(orders) / 100:.2f} ₽",
    )


elif menu == "Data":
    st.header("Данные")

    st.subheader("Категории")

    st.dataframe(
        [
            {
                "ID": category.id,
                "Название": category.name,
                "Родитель": category.parent_id,
            }
            for category in categories
        ],
        use_container_width=True,
    )

    st.subheader("Товары")

    st.dataframe(
        [
            {
                "ID": product.id,
                "Название": product.title,
                "Цена": product.price / 100,
                "Категория": product.category_id,
                "Теги": ", ".join(product.tags),
            }
            for product in products
        ],
        use_container_width=True,
    )


elif menu == "Functional Core":
    st.header("Functional Core")

    st.write(
        "Фильтрация каталога с использованием "
        "замыканий и рекурсивного обхода категорий."
    )

    # Фильтр по категории
    category_names = {category.id: category.name for category in categories}

    category_options = {
        "Все категории": None,
        **{
            category.name: category.id
            for category in categories
            if category.parent_id is None
        },
    }

    selected_category = st.selectbox(
        "Категория",
        list(category_options.keys()),
    )

    category_id = category_options[selected_category]

    # Фильтр по цене
    min_price = min(product.price for product in products)
    max_price = max(product.price for product in products)

    price_range = st.slider(
        "Диапазон цены",
        min_value=min_price,
        max_value=max_price,
        value=(min_price, max_price),
        step=100,
    )

    # Фильтр по тегу
    all_tags = sorted({tag for product in products for tag in product.tags})

    selected_tag = st.selectbox(
        "Тег",
        ["Все теги"] + all_tags,
    )

    # Применяем фильтры
    filtered_products = products

    if category_id is not None:
        filtered_products = collect_products_recursive(
            categories,
            filtered_products,
            category_id,
        )

    price_filter = by_price_range(
        price_range[0],
        price_range[1],
    )

    filtered_products = tuple(
        product for product in filtered_products if price_filter(product)
    )

    if selected_tag != "Все теги":
        tag_filter = by_tag(selected_tag)

        filtered_products = tuple(
            product for product in filtered_products if tag_filter(product)
        )

    st.subheader("Результат")

    st.write(f"Найдено товаров: {len(filtered_products)}")

    st.dataframe(
        [
            {
                "ID": product.id,
                "Название": product.title,
                "Цена": f"{product.price / 100:.2f} ₽",
                "Категория": category_names.get(
                    product.category_id,
                    product.category_id,
                ),
                "Теги": ", ".join(product.tags),
            }
            for product in filtered_products
        ],
        use_container_width=True,
    )

elif menu == "Maybe / Either":
    st.header("Maybe / Either")

    st.write(
        "Проверка товара и заказа с использованием "
        "функциональных контейнеров Maybe и Either."
    )

    st.subheader("1. Поиск товара через Maybe")

    product_ids = [product.id for product in products]

    selected_product = st.selectbox(
        "Выберите товар",
        product_ids,
    )

    product_result = safe_product(
        products,
        selected_product,
    )

    product = product_result.get_or_else(None)

    if product is not None:
        st.success(f"Товар найден: {product.title} " f"({product.price / 100:.2f} ₽)")
    else:
        st.error("Товар не найден.")

    st.subheader("2. Проверка заказа через Either")

    order_options = {
        f"{order.id} — {order.user_id} — {order.total / 100:.2f} ₽": order
        for order in orders
    }

    selected_order_name = st.selectbox(
        "Выберите заказ",
        list(order_options.keys()),
    )

    selected_order = order_options[selected_order_name]

    stock = {product.id: 10 for product in products}

    validation_result = validate_order(
        selected_order,
        stock,
        discounts,
    )

    if validation_result.error is None:
        st.success("Заказ прошёл проверку.")
        st.write(f"Заказ {selected_order.id} " f"можно обработать.")
    else:
        st.error(f"Ошибка проверки: {validation_result.error}")
elif menu == "Pipelines":  # 5 лаба
    st.header("Pipelines")

    st.subheader("Ленивые вычисления")

    st.write(
        "Генераторы обрабатывают заказы без создания полной " "промежуточной коллекции."
    )

    days = sorted({order.ts[:10] for order in orders})

    selected_day = st.selectbox(
        "Выберите день",
        days,
    )

    day_orders = iter_orders_by_day(
        orders,
        selected_day,
    )

    st.write(
        "Тип результата:",
        type(day_orders).__name__,
    )

    selected_orders = list(day_orders)

    st.write(f"Заказов за {selected_day}: {len(selected_orders)}")

    if selected_orders:
        st.dataframe(
            [
                {
                    "ID": order.id,
                    "Пользователь": order.user_id,
                    "Сумма": f"{order.total / 100:.2f}",
                    "Дата": order.ts,
                    "Статус": order.status,
                }
                for order in selected_orders
            ],
            use_container_width=True,
        )

    st.subheader("Top Customers")

    customer_k = st.slider(
        "Количество пользователей",
        min_value=1,
        max_value=10,
        value=5,
    )

    customers = lazy_top_customers(
        orders,
        customer_k,
    )

    st.write(
        "Тип результата:",
        type(customers).__name__,
    )

    top_customers = list(customers)

    st.dataframe(
        [
            {
                "Пользователь": user_id,
                "Сумма заказов": f"{total / 100:.2f}",
            }
            for user_id, total in top_customers
        ],
        use_container_width=True,
    )
elif menu == "Async/FRP":
    st.header("Лабораторная №6 — FRP / обработка событий")
    st.write(
        "Кнопки публикуют события в EventBus. Подписчики обновляют "
        "состояние корзин, продаж и возвратов."
    )

    if "store_event_bus" not in st.session_state:
        st.session_state.store_event_bus = create_store_bus(
            {"carts": {}, "sales": 0, "refunds": 0}
        )

    bus = st.session_state.store_event_bus
    user_ids = [user.id for user in users]
    product_ids = [product.id for product in products]

    st.subheader("Добавить товар в корзину")
    col1, col2, col3 = st.columns(3)
    selected_user = col1.selectbox("Пользователь", user_ids, key="frp_user")
    selected_product = col2.selectbox("Товар", product_ids, key="frp_product")
    quantity = col3.number_input("Количество", min_value=1, value=1, step=1)

    if st.button("ADD_TO_CART — добавить"):
        bus.publish(
            "ADD_TO_CART",
            {
                "user_id": selected_user,
                "product_id": selected_product,
                "qty": quantity,
            },
            time.strftime("%Y-%m-%dT%H:%M:%S"),
        )
        st.success("Событие ADD_TO_CART опубликовано.")

    if st.button("REMOVE — удалить выбранный товар"):
        bus.publish(
            "REMOVE",
            {"user_id": selected_user, "product_id": selected_product},
            time.strftime("%Y-%m-%dT%H:%M:%S"),
        )
        st.success("Событие REMOVE опубликовано.")

    st.subheader("Продажи и возвраты")
    col1, col2 = st.columns(2)
    event_total = col1.number_input(
        "Сумма события (в копейках)", min_value=0, value=10000, step=100
    )
    if col1.button("CHECKOUT — оформить заказ"):
        bus.publish(
            "CHECKOUT",
            {"user_id": selected_user, "total": event_total},
            time.strftime("%Y-%m-%dT%H:%M:%S"),
        )
        st.success("Событие CHECKOUT опубликовано.")

    if col2.button("REFUND — оформить возврат"):
        bus.publish(
            "REFUND",
            {"user_id": selected_user, "total": event_total},
            time.strftime("%Y-%m-%dT%H:%M:%S"),
        )
        st.success("Событие REFUND опубликовано.")

    state = bus.state
    metric1, metric2 = st.columns(2)
    metric1.metric("Текущие продажи", f"{state.get('sales', 0) / 100:.2f} ₽")
    metric2.metric("Возвраты", f"{state.get('refunds', 0) / 100:.2f} ₽")

    st.subheader("Живой список корзин")
    carts_view = [
        {
            "Пользователь": user_id,
            "Товары": ", ".join(
                f"{product_id} × {qty}" for product_id, qty in items
            ),
        }
        for user_id, items in state.get("carts", {}).items()
    ]
    st.dataframe(carts_view, use_container_width=True)

    st.divider()

    st.subheader("Лабораторная №8 — асинхронная агрегация")

    st.write(
        "Продажи по дням считаются параллельно. "
        "В расчёт входят только оплаченные заказы."
    )

    if st.button("Посчитать продажи по дням"):
        report_days = sorted({
            order.ts[:10] for order in orders
        })

        with st.spinner("Выполняется расчёт..."):
            result = asyncio.run(
                sales_by_day(
                    list(orders),
                    report_days,
                )
            )

        st.dataframe(
            [
                {
                    "День": day,
                    "Продажи": f"{total / 100:.2f} ₽",
                }
                for day, total in result.items()
            ],
            use_container_width=True,
        )



elif menu == "Services / Daily Report":
    st.header("Лабораторная №7 — композиция и сервисы")
    st.write(
        "Фасады CatalogService, OrderService и AnalyticsService "
        "объединяют операции над данными."
    )

    report_days = sorted({order.ts[:10] for order in orders})
    report_day = st.selectbox("День для отчёта", report_days)

    catalog_service = CatalogService(products)
    order_service = OrderService(orders)
    analytics_service = AnalyticsService(orders)

    st.subheader("Промежуточные шаги")
    day_orders = order_service.orders_for_day(report_day)
    paid_orders = order_service.paid_orders_for_day(report_day)
    report = analytics_service.daily_report(report_day)

    st.write("Шаг 1. Заказы за выбранный день:", len(day_orders))
    st.dataframe(
        [
            {
                "Заказ": order.id,
                "Пользователь": order.user_id,
                "Сумма": f"{order.total / 100:.2f} ₽",
                "Статус": order.status,
            }
            for order in day_orders
        ],
        use_container_width=True,
    )

    st.write("Шаг 2. Только оплаченные заказы:", len(paid_orders))
    st.write("Шаг 3. Сумма продаж за день:")
    st.metric("Продажи", f"{report['sales'] / 100:.2f} ₽")

    st.write("Шаг 4. Топ покупателей за день:")
    st.dataframe(
        [
            {"Пользователь": user_id, "Сумма": f"{total / 100:.2f} ₽"}
            for user_id, total in report["top_customers"]
        ],
        use_container_width=True,
    )

    st.caption(
        f"Каталог подключён через CatalogService: {len(catalog_service.products)} товаров."
    )


elif menu == "Reports":
    st.header("Reports")


    st.subheader("Полный отчёт — Лабораторная №8")

    lab8_k = st.slider(
        "Количество позиций в рейтинге",
        min_value=1,
        max_value=10,
        value=5,
        key="lab8_top_k",
    )

    if st.button("Сформировать полный отчёт"):
        with st.spinner("Анализируем данные..."):
            report = asyncio.run(
                build_full_report(
                    orders,
                    products,
                    users,
                    top_k=lab8_k,
                )
            )

            st.session_state.lab8_report = report

    if "lab8_report" in st.session_state:
        report = st.session_state.lab8_report

        st.metric(
            "Общие продажи",
            f"{report['total_sales'] / 100:.2f} ₽",
        )

        st.subheader("Продажи по дням")

        st.dataframe([
            {
                "День": day,
                "Продажи": f"{total / 100:.2f} ₽",
            }
            for day, total in report["sales_by_day"].items()
        ])

        st.subheader("Продажи по пользователям")

        st.dataframe([
            {
                "Пользователь": user_id,
                "Продажи": f"{total / 100:.2f} ₽",
            }
            for user_id, total in report["sales_by_user"].items()
        ])

        st.subheader("Top Users")

        st.dataframe([
            {
                "Пользователь": user_id,
                "Сумма заказов": f"{total / 100:.2f} ₽",
            }
            for user_id, total in report["top_users"]
        ])

        st.subheader("Top Products")

        st.dataframe([
            {
                "Товар": product.title,
                "Цена": f"{product.price / 100:.2f} ₽",
            }
            for product in report["top_products"]
        ])


    st.subheader("Top Products (cached)")

    k = st.slider(
        "Количество товаров",
        min_value=1,
        max_value=10,
        value=5,
    )

    top_products.cache_clear()

    start_time = time.perf_counter()

    first_result = top_products(
        orders,
        products,
        k,
    )

    first_time = (time.perf_counter() - start_time) * 1000

    start_time = time.perf_counter()

    second_result = top_products(
        orders,
        products,
        k,
    )

    second_time = (time.perf_counter() - start_time) * 1000

    col1, col2 = st.columns(2)

    col1.metric(
        "Первый вызов",
        f"{first_time:.4f} ms",
    )

    col2.metric(
        "Второй вызов (кэш)",
        f"{second_time:.4f} ms",
    )

    st.write(f"Попаданий в кэш: {top_products.cache_info().hits}")

    st.subheader("Бестселлеры")

    st.dataframe(
        [
            {
                "ID": product.id,
                "Название": product.title,
                "Цена": f"{product.price / 100:.2f} ₽",
                "Категория": product.category_id,
            }
            for product in second_result
        ],
        use_container_width=True,
    )
