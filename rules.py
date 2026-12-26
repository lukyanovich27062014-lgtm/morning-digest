"""Чтение таблицы и поиск товаров, которые требуют внимания. Все цифры сводки считаются здесь."""
import csv
from datetime import date

HORIZON_DAYS = 7        # за сколько дней оцениваем потери; столько же условно едет поставка
ADS_MARGIN_SHARE = 0.5  # реклама не должна съедать больше половины маржи
DROP_SHARE = 0.3        # падение заказов, с которого поднимаем сигнал
MIN_ORDERS = 5          # при меньших продажах падение считаем случайностью

COLUMNS = ("date", "sku", "name", "orders", "revenue", "ads", "stock", "unit_cost")


class DataError(Exception):
    """Ошибка в таблице, понятная менеджеру."""


def load(path):
    """Возвращает (последняя дата, {sku: [строки по дням]})."""
    try:
        with open(path, newline="", encoding="utf-8-sig") as f:
            reader = csv.DictReader(f)
            missing = set(COLUMNS) - set(reader.fieldnames or [])
            if missing:
                raise DataError(f"в таблице нет колонок: {', '.join(sorted(missing))}")
            rows = [_parse(row, reader.line_num) for row in reader]
    except FileNotFoundError:
        raise DataError(f"файл не найден: {path}") from None

    dates = sorted({r["date"] for r in rows})
    if len(dates) < 2:
        raise DataError("нужны данные минимум за 2 дня, иначе не с чем сравнивать")

    products = {}
    for row in sorted(rows, key=lambda r: r["date"]):
        products.setdefault(row["sku"], []).append(row)
    for sku, days in products.items():
        if [d["date"] for d in days] != dates:
            raise DataError(f"{sku}: должна быть ровно одна строка на каждый день")
    return dates[-1], products


def _parse(row, line):
    try:
        parsed = {"date": date.fromisoformat(row["date"]), "sku": row["sku"].strip(), "name": row["name"].strip()}
        for key in ("orders", "stock"):
            parsed[key] = int(row[key])
        for key in ("revenue", "ads", "unit_cost"):
            parsed[key] = float(row[key])
            if not parsed[key] < float("inf"):
                raise ValueError
    except (ValueError, TypeError, AttributeError):
        raise DataError(f"строка {line}: не удалось прочитать дату или число") from None
    if not parsed["sku"]:
        raise DataError(f"строка {line}: пустой SKU")
    if min(parsed[k] for k in ("orders", "stock", "revenue", "ads", "unit_cost")) < 0:
        raise DataError(f"строка {line}: отрицательное значение")
    return parsed


def analyze(products):
    """Товары с сигналами, сверху самые дорогие проблемы."""
    found = [item for days in products.values() if (item := check(days))]
    return sorted(found, key=lambda item: -item["loss"])


def check(days):
    """Проверяет один товар. Возвращает факты и сигналы или None, если сигналов нет."""
    last, previous = days[-1], days[:-1]
    orders = sum(d["orders"] for d in days)
    if not orders:
        return None  # без продаж не посчитать ни маржу, ни скорость расхода остатка

    average = orders / len(days)
    usual = sum(d["orders"] for d in previous) / len(previous)
    unit_margin = sum(d["revenue"] - d["unit_cost"] * d["orders"] for d in days) / orders
    earning = max(unit_margin, 0)  # отсутствие убыточных продаж потерей не считаем

    days_left = last["stock"] / average
    # Товара хватит на 2 дня, значит и реклама с просадкой стоят денег только 2 дня.
    # Остальные дни уже посчитаны как потери от пустого склада.
    selling_days = min(HORIZON_DAYS, days_left)
    losses = {}

    if days_left < HORIZON_DAYS:
        losses["stock"] = (HORIZON_DAYS - days_left) * average * earning

    if last["stock"] > 0:  # при пустом складе падение продаж объясняется самим складом
        ads_limit = last["orders"] * earning * ADS_MARGIN_SHARE
        if last["ads"] > ads_limit:
            losses["ads"] = (last["ads"] - ads_limit) * selling_days
        if usual >= MIN_ORDERS and last["orders"] <= usual * (1 - DROP_SHARE):
            losses["drop"] = (usual - last["orders"]) * earning * selling_days

    if not losses:
        return None

    day_margin = last["orders"] * unit_margin
    return {
        "sku": last["sku"],
        "name": last["name"],
        "signals": sorted(losses, key=lambda s: -losses[s]),
        "loss": round(sum(losses.values())),
        "facts": {
            "orders": last["orders"],
            "usual_orders": round(usual, 1),
            "drop_percent": round((1 - last["orders"] / usual) * 100) if usual else 0,
            "ads": round(last["ads"]),
            "previous_ads": round(sum(d["ads"] for d in previous) / len(previous)),
            "ads_revenue_percent": round(last["ads"] / last["revenue"] * 100) if last["revenue"] else None,
            "ads_margin_percent": round(last["ads"] / day_margin * 100) if day_margin > 0 else None,
            "stock": last["stock"],
            "days_left": round(days_left, 1),
        },
    }
