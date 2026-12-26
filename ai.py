"""Нейросеть объясняет найденные сигналы и предлагает действие. Цифры она не считает."""
import json
import os
import re
import urllib.request
from pathlib import Path

PROMPT = Path(__file__).parent / "prompts" / "digest.md"
URL = "https://api.openai.com/v1/chat/completions"
MAX_LENGTH = 200

SCHEMA = {
    "type": "object",
    "properties": {
        "items": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {k: {"type": "string"} for k in ("sku", "reason", "action")},
                "required": ["sku", "reason", "action"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["items"],
    "additionalProperties": False,
}


def add_advice(items, use_ai=True):
    """Добавляет каждому товару reason и action. Возвращает сведения о запросе для отчёта."""
    answers, info = {}, {"model": None, "error": None}
    if use_ai and items:
        try:
            answers, info = ask(items)
        except Exception as error:  # сводка должна прийти и без нейросети
            info["error"] = f"{type(error).__name__}: {error}"

    for item in items:
        answer = answers.get(item["sku"])
        problem = find_problem(answer, item) if answer else "нет ответа"
        if problem:
            item.update(template(item), source="template", rejected=problem if use_ai else None)
            if answer:
                item["rejected_answer"] = answer
        else:
            item.update(reason=answer["reason"].strip(), action=answer["action"].strip(), source="ai")
    return info


def ask(items):
    key = os.environ.get("OPENAI_API_KEY")
    if not key:
        raise RuntimeError("не задан OPENAI_API_KEY")
    model = os.environ.get("OPENAI_MODEL") or "gpt-5.4-mini"
    facts = [{k: item[k] for k in ("sku", "name", "signals", "facts")} for item in items]
    body = {
        "model": model,
        "messages": [
            {"role": "system", "content": PROMPT.read_text(encoding="utf-8")},
            {"role": "user", "content": json.dumps(facts, ensure_ascii=False)},
        ],
        "response_format": {
            "type": "json_schema",
            "json_schema": {"name": "digest", "strict": True, "schema": SCHEMA},
        },
    }
    request = urllib.request.Request(
        URL,
        data=json.dumps(body).encode(),
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=60) as response:
        data = json.load(response)
    answers = json.loads(data["choices"][0]["message"]["content"])["items"]
    return {a["sku"]: a for a in answers}, {"model": model, "error": None, "usage": data.get("usage")}


def find_problem(answer, item):
    """Почему ответ нельзя показывать менеджеру. None, если всё в порядке."""
    if not answer["reason"].strip() or not answer["action"].strip():
        return "пустой текст"
    if max(len(answer["reason"]), len(answer["action"])) > MAX_LENGTH:
        return "слишком длинный текст"
    text = f"{answer['reason']} {answer['action']}"
    for known in (item["sku"], item["name"]):  # цифры в артикуле и названии проверять не нужно
        text = text.replace(known, "")
    allowed = {float(v) for v in item["facts"].values() if v is not None}
    extra = numbers(text) - allowed
    if extra:
        return "чисел нет в расчёте: " + ", ".join(f"{n:g}" for n in sorted(extra))
    return None


def numbers(text):
    text = re.sub(r"(?<=\d)[ \u00a0\u202f](?=\d{3}(?!\d))", "", text)  # «7 900» -> «7900»
    return {float(n.replace(",", ".")) for n in re.findall(r"\d+(?:[.,]\d+)?", text)}


def template(item):
    """Запасной текст: скучнее, зато всегда верный."""
    signals = set(item["signals"])
    if "stock" in signals:
        action = "Проверить, едет ли поставка. Если нет, заказать сегодня."
        if "ads" in signals:
            action += " До прихода товара снизить рекламу."
        return {"reason": "Запас меньше недели продаж.", "action": action}
    if signals == {"ads", "drop"}:
        return {"reason": "Реклама не удерживает заказы.",
                "action": "Проверить цену, отзывы и карточку. До выяснения причины снизить рекламу."}
    if "drop" in signals:
        return {"reason": "Причина по таблице не видна.", "action": "Проверить цену, отзывы и место в поиске."}
    return {"reason": "Реклама забирает больше половины маржи.",
            "action": "Снизить ставки и отключить кампании без заказов."}
