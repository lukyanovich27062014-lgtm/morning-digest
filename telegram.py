"""Текст сводки и отправка в Telegram."""
import json
import os
import urllib.error
import urllib.request
from html import escape

TOP = 5  # больше пяти задач за утро менеджер всё равно не разберёт


def money(value):
    return f"{value:,.0f}".replace(",", "\u00a0") + "\u00a0₽"


def decimal(value):
    return f"{value:g}".replace(".", ",")


def describe(signal, f):
    if signal == "stock":
        if not f["stock"]:
            return "товар закончился"
        return f"остаток {f['stock']} шт., хватит на {decimal(f['days_left'])} дн."
    if signal == "drop":
        return f"заказов {f['orders']} вместо обычных {decimal(f['usual_orders'])} (−{f['drop_percent']}%)"
    if f["ads_margin_percent"] is None:
        return f"реклама {money(f['ads'])} при нулевой или отрицательной марже за день"
    return (f"реклама {money(f['ads'])}: {f['ads_margin_percent']}% маржи, "
            f"{f['ads_revenue_percent']}% выручки")


def render(day, items, total):
    lines = [f"<b>Сводка за {day:%d.%m.%Y}</b>"]
    if not items:
        return "\n".join(lines + ["", f"Проверено товаров: {total}. Сигналов нет."])
    lines.append(f"Требуют внимания: {len(items)} из {total}. Сверху самые дорогие проблемы.")
    for number, item in enumerate(items[:TOP], 1):
        lines += ["", f"<b>{number}. {escape(item['name'])}</b> ({escape(item['sku'])})",
                  f"Потери за неделю, оценка: <b>~{money(round(item['loss'], -2))}</b>"]
        lines += [f"• {describe(s, item['facts'])}" for s in item["signals"]]
        lines += [f"<i>{escape(item['reason'])}</i>", f"👉 {escape(item['action'])}"]
    lines.append("")
    if len(items) > TOP:
        lines.append(f"Ещё с сигналами: {', '.join(escape(i['sku']) for i in items[TOP:])}.")
    lines.append(f"Без сигналов: {total - len(items)}.")
    return "\n".join(lines)


def call(method, **params):
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    if not token:
        raise RuntimeError("не задан TELEGRAM_BOT_TOKEN")
    request = urllib.request.Request(
        f"https://api.telegram.org/bot{token}/{method}",
        data=json.dumps(params).encode(),
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.load(response)["result"]
    except urllib.error.HTTPError as error:
        raise RuntimeError(f"Telegram ответил {error.code}: {error.read().decode(errors='replace')}") from None
    except OSError as error:
        raise RuntimeError(f"нет связи с Telegram: {error}") from None


def send(text):
    chat = os.environ.get("TELEGRAM_CHAT_ID")
    if not chat:
        raise RuntimeError("не задан TELEGRAM_CHAT_ID, узнать его: python3 main.py --chat-id")
    call("sendMessage", chat_id=chat, text=text, parse_mode="HTML")


def chat_ids():
    chats = (u["message"]["chat"] for u in call("getUpdates") if "message" in u)
    return {c["id"]: c.get("title") or c.get("first_name", "") for c in chats}
