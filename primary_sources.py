"""Public primary data only: official FX figures and US final-rule metadata."""
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import hashlib
import re
from urllib.parse import urlsplit
from xml.etree import ElementTree as ET

import requests

CBR = "https://www.cbr.ru/scripts/XML_daily.asp"
FR = "https://www.federalregister.gov/api/v1/documents.json"
MSK = timezone(timedelta(hours=3))
CURRENCIES = ("USD", "EUR", "CNY")
MONTHS = "января февраля марта апреля мая июня июля августа сентября октября ноября декабря".split()


def display_date(day):
    return f"{day.day} {MONTHS[day.month-1]}"


def parse_cbr(data):
    if len(data) > 250_000 or re.search(br"<!\s*(?:DOCTYPE|ENTITY)\b", data, re.I):
        raise ValueError("Unexpected XML")
    root = ET.fromstring(data)
    if root.tag != "ValCurs":
        raise ValueError("Unexpected rates format")
    effective = datetime.strptime(root.attrib["Date"], "%d.%m.%Y").date()
    rates = {}
    for entry in root.findall("Valute"):
        code = entry.findtext("CharCode")
        if code not in CURRENCIES:
            continue
        nominal = Decimal(entry.findtext("Nominal", "0"))
        value = Decimal(entry.findtext("Value", "0").replace(",", "."))
        if code in rates or not (nominal.is_finite() and value.is_finite() and nominal > 0 and value > 0):
            raise ValueError("Invalid FX observation")
        rates[code] = (value/nominal).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
    if set(rates) != set(CURRENCIES):
        raise ValueError("Incomplete FX observations")
    return effective, rates


def cbr_item(data, reference_day):
    effective, rates = parse_cbr(data)
    if not reference_day-timedelta(days=3) <= effective <= reference_day+timedelta(days=1):
        return None
    d = display_date(effective)
    usd, eur, cny = (f"{rates[c]:.4f}".replace(".", ",") for c in CURRENCIES)
    title = f"Официальные курсы валют с {d}"
    body = (f"С {d} официальный курс за доллар составляет {usd} ₽, "
            f"за евро — {eur} ₽, за юань — {cny} ₽. Это справочные значения, "
            "а не цены покупки и продажи валюты в банках.")
    return {"id":f"cbr-fx-{effective.isoformat()}", "title":title, "body":body}


def fetch_cbr(reference_day, *, forecast=True):
    target = reference_day + timedelta(days=int(forecast))
    response = requests.get(CBR, params={"date_req":target.strftime("%d/%m/%Y")}, timeout=12)
    response.raise_for_status()
    return cbr_item(response.content, reference_day)


def fr_items(payload, today):
    results = payload.get("results", [])
    items = []
    for doc in results[:20]:
        if not isinstance(doc, dict) or doc.get("type") != "Rule":
            continue
        number = doc.get("document_number")
        title, abstract, url = (doc.get(k) for k in ("title", "abstract", "html_url"))
        if not all(isinstance(s, str) and s.strip() for s in (number, title, abstract, url)):
            continue
        if not re.fullmatch(r"(?:\d{4}-\d+|[A-Z]\d-\d+)", number):
            continue
        link = urlsplit(url)
        if link.scheme != "https" or link.hostname != "www.federalregister.gov" or not link.path.startswith("/documents/"):
            continue
        try:
            published = date.fromisoformat(doc.get("publication_date", ""))
        except (TypeError, ValueError):
            continue
        if not today-timedelta(days=3) <= published <= today:
            continue
        item_id = "fr-" + hashlib.sha256(number.encode()).hexdigest()[:24]
        summary = f"Окончательное правило США, опубликовано {published.isoformat()}. " + " ".join(abstract.split())[:630]
        items.append({"id":item_id, "title":" ".join(title.split())[:240], "summary":summary,
                      "verification_url":url})
    return items


def fetch_fr(today):
    response = requests.get(FR, params={"conditions[type][]":"RULE",
        "conditions[publication_date][gte]":(today-timedelta(days=3)).isoformat(),
        "per_page":20, "order":"newest"}, timeout=12)
    response.raise_for_status()
    return fr_items(response.json(), today)


def current_day():
    return datetime.now(MSK).date()


def candidates(seen, today):
    """Fetch independently so one upstream does not block the other."""
    rules = []
    rates = None
    try:
        rules = [item for item in fetch_fr(today) if item["id"] not in seen]
    except (requests.RequestException, ValueError, TypeError):
        print("Federal Register: data unavailable")
    try:
        rates = fetch_cbr(today)
        if rates and rates["id"] in seen:
            rates = None
    except (requests.RequestException, ET.ParseError, ValueError, InvalidOperation, KeyError):
        print("Bank of Russia: data unavailable")
    return rules, rates
