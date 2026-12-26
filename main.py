"""Утренняя сводка: python3 main.py [--dry-run] [--no-ai] [--file data/sales.csv]"""
import argparse
import html
import json
import os
import re
import sys
import time
from pathlib import Path

import ai
import rules
import telegram

ROOT = Path(__file__).parent


def load_env():
    path = ROOT / ".env"
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            key, separator, value = line.partition("=")
            if separator and not key.strip().startswith("#"):
                os.environ.setdefault(key.strip(), value.strip().strip("\"'"))


def main():
    parser = argparse.ArgumentParser(description="Утренняя сводка по магазину в Telegram")
    parser.add_argument("--file", default=ROOT / "data" / "sales.csv", help="таблица с продажами")
    parser.add_argument("--dry-run", action="store_true", help="показать сводку здесь, не отправлять")
    parser.add_argument("--no-ai", action="store_true", help="без нейросети, на готовых шаблонах")
    parser.add_argument("--chat-id", action="store_true", help="показать id чатов, которые писали боту")
    args = parser.parse_args()
    load_env()

    if args.chat_id:
        chats = telegram.chat_ids()
        for chat, name in chats.items():
            print(chat, name)
        if not chats:
            print("Новых сообщений нет. Напишите боту и повторите команду.")
        return

    started = time.monotonic()
    day, products = rules.load(args.file)
    items = rules.analyze(products)
    info = ai.add_advice(items[:telegram.TOP], use_ai=not args.no_ai)
    text = telegram.render(day, items, len(products))

    report = ROOT / "reports" / f"{day}.json"
    report.parent.mkdir(exist_ok=True)
    result = {"date": str(day), "ai": info, "items": items, "text": text}
    report.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")

    if info["error"]:
        print(f"Нейросеть недоступна, взяты шаблоны. {info['error']}", file=sys.stderr)
    for item in items:
        if item.get("rejected_answer"):
            print(f"{item['sku']}: ответ нейросети отклонён, {item['rejected']}", file=sys.stderr)

    if args.dry_run:
        print(html.unescape(re.sub(r"</?[bi]>", "", text)))
    else:
        telegram.send(text)
        print("Сводка отправлена в Telegram.")
    print(f"\nОтчёт: {report.relative_to(ROOT)}, время: {time.monotonic() - started:.1f} с", file=sys.stderr)


if __name__ == "__main__":
    try:
        main()
    except (rules.DataError, RuntimeError) as error:
        sys.exit(f"Ошибка: {error}")
