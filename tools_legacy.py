"""Billing tools Smart Home OS (finance + RAG + open_deposit).

Tools: get_exchange_rate, calculate_loan_payment, estimate_compound_interest,
search_deposit_offers, search_knowledge, open_deposit (risky → HITL).
"""

from __future__ import annotations

import json
from pathlib import Path

import httpx
from langchain_core.tools import tool
from pydantic import BaseModel, ConfigDict, Field, field_validator

from knowledge import search_knowledge

NBU_URL = "https://bank.gov.ua/NBUStatService/v1/statdirectory/exchange?json"
FRANKFURTER_URL = "https://api.frankfurter.dev/v1/latest"
HTTP_TIMEOUT = 15.0
from config import DATA

LEDGER_PATH = DATA / "deposits_ledger.json"
RISKY_TOOLS = frozenset({"open_deposit"})

FRANKFURTER_CURRENCIES = frozenset(
    {
        "AUD",
        "BGN",
        "BRL",
        "CAD",
        "CHF",
        "CNY",
        "CZK",
        "DKK",
        "EUR",
        "GBP",
        "HKD",
        "HUF",
        "IDR",
        "ILS",
        "INR",
        "ISK",
        "JPY",
        "KRW",
        "MXN",
        "MYR",
        "NOK",
        "NZD",
        "PHP",
        "PLN",
        "RON",
        "SEK",
        "SGD",
        "THB",
        "TRY",
        "USD",
        "ZAR",
    }
)

DEPOSIT_CATALOG: list[dict] = [
    {
        "bank": "ПриватБанк",
        "product": "Строковий «Стандарт»",
        "currency": "UAH",
        "annual_rate_pct": 14.5,
        "term_months": 12,
        "min_amount": 1000.0,
    },
    {
        "bank": "Ощадбанк",
        "product": "Депозит «Мій захист»",
        "currency": "UAH",
        "annual_rate_pct": 13.8,
        "term_months": 6,
        "min_amount": 500.0,
    },
    {
        "bank": "Укргазбанк",
        "product": "Депозит у доларах",
        "currency": "USD",
        "annual_rate_pct": 2.1,
        "term_months": 12,
        "min_amount": 100.0,
    },
    {
        "bank": "Райффайзен Банк",
        "product": "Euro Deposit",
        "currency": "EUR",
        "annual_rate_pct": 1.5,
        "term_months": 12,
        "min_amount": 100.0,
    },
    {
        "bank": "ПУМБ",
        "product": "Накопичувальний",
        "currency": "UAH",
        "annual_rate_pct": 12.0,
        "term_months": 3,
        "min_amount": 1000.0,
    },
]


def _normalize_currency(code: str) -> str:
    return code.strip().upper()


class ExchangeRateInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    from_currency: str = Field(description='Код валюти джерела, напр. "USD"')
    to_currency: str = Field(description='Код валюти призначення, напр. "UAH"')
    amount: float = Field(
        default=1.0,
        description="Сума у валюті джерела для конвертації (має бути > 0)",
    )

    @field_validator("from_currency", "to_currency", mode="before")
    @classmethod
    def currency_code_ok(cls, v: object) -> str:
        if not isinstance(v, str) or len(v.strip()) != 3 or not v.strip().isalpha():
            raise ValueError("Код валюти має бути з 3 літер (ISO 4217), напр. USD")
        return _normalize_currency(v)

    @field_validator("amount")
    @classmethod
    def amount_positive(cls, v: float) -> float:
        if v <= 0:
            raise ValueError("Сума має бути більшою за 0")
        return v


def _fetch_nbu_rates() -> dict[str, tuple[float, str]]:
    with httpx.Client(timeout=HTTP_TIMEOUT, follow_redirects=True) as client:
        resp = client.get(NBU_URL)
        resp.raise_for_status()
        data = resp.json()

    rates: dict[str, tuple[float, str]] = {}
    for row in data:
        cc = str(row.get("cc", "")).upper()
        if cc:
            rates[cc] = (float(row["rate"]), str(row.get("exchangedate", "")))
    rates["UAH"] = (1.0, rates.get("USD", ("", ""))[1])
    return rates


def _convert_via_nbu(from_cc: str, to_cc: str, amount: float) -> str:
    rates = _fetch_nbu_rates()
    if from_cc not in rates or to_cc not in rates:
        raise ValueError(f"НБУ не підтримує пару {from_cc}->{to_cc}")

    from_rate, date_from = rates[from_cc]
    to_rate, date_to = rates[to_cc]
    amount_uah = amount * from_rate
    converted = amount_uah / to_rate
    cross = converted / amount if amount else 0.0
    date = date_from or date_to
    return (
        f"{amount:.4f} {from_cc} = {converted:.4f} {to_cc} "
        f"(курс {cross:.6f} {to_cc}/{from_cc}; джерело: НБУ, дата {date})"
    )


def _convert_via_frankfurter(from_cc: str, to_cc: str, amount: float) -> str:
    if from_cc not in FRANKFURTER_CURRENCIES or to_cc not in FRANKFURTER_CURRENCIES:
        raise ValueError(f"Frankfurter не підтримує пару {from_cc}->{to_cc}")

    with httpx.Client(timeout=HTTP_TIMEOUT, follow_redirects=True) as client:
        resp = client.get(
            FRANKFURTER_URL,
            params={"from": from_cc, "to": to_cc, "amount": amount},
        )
        resp.raise_for_status()
        data = resp.json()

    converted = float(data["rates"][to_cc])
    date = data.get("date", "?")
    unit_rate = converted / amount if amount else 0.0
    return (
        f"{amount:.4f} {from_cc} = {converted:.4f} {to_cc} "
        f"(курс {unit_rate:.6f} {to_cc}/{from_cc}; джерело: Frankfurter/ECB, дата {date})"
    )


@tool(args_schema=ExchangeRateInput)
def get_exchange_rate(from_currency: str, to_currency: str, amount: float = 1.0) -> str:
    """Отримати актуальний курс і конвертувати суму між валютами.

    Використовуйте для поточної конвертації валют або порівняння сум.
    Якщо одна з валют UAH — використовуй офіційний курс НБУ.
    Якщо обидві валюти без UAH — використовуй Frankfurter/ECB.
    """
    from_cc = _normalize_currency(from_currency)
    to_cc = _normalize_currency(to_currency)
    if from_cc == to_cc:
        return f"{amount:.4f} {from_cc} = {amount:.4f} {to_cc} (однакові валюти)"

    try:
        if from_cc == "UAH" or to_cc == "UAH":
            return _convert_via_nbu(from_cc, to_cc, amount)
        return _convert_via_frankfurter(from_cc, to_cc, amount)
    except httpx.HTTPError as exc:
        return f"Помилка мережі під час запиту курсу: {exc}"
    except (KeyError, ValueError, TypeError) as exc:
        return f"Не вдалося конвертувати {from_cc}->{to_cc}: {exc}"


class LoanPaymentInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    principal: float = Field(description="Сума кредиту")
    annual_rate_pct: float = Field(description="Річна ставка у відсотках")
    term_months: int = Field(description="Строк кредиту в місяцях")

    @field_validator("principal")
    @classmethod
    def principal_ok(cls, v: float) -> float:
        if v <= 0:
            raise ValueError("Сума кредиту має бути > 0")
        return v

    @field_validator("annual_rate_pct")
    @classmethod
    def rate_ok(cls, v: float) -> float:
        if v < 0 or v > 100:
            raise ValueError("Річна ставка має бути в діапазоні 0-100%")
        return v

    @field_validator("term_months")
    @classmethod
    def term_ok(cls, v: int) -> int:
        if not 1 <= v <= 360:
            raise ValueError("Строк має бути від 1 до 360 місяців")
        return v


@tool(args_schema=LoanPaymentInput)
def calculate_loan_payment(
    principal: float,
    annual_rate_pct: float,
    term_months: int,
) -> str:
    """Розрахувати щомісячний ануїтетний платіж за кредитом.

    Використовуйте для кредитів, іпотеки або розстрочки, коли треба
    порахувати платіж, загальну суму виплат і переплату.
    """
    if annual_rate_pct == 0:
        monthly = principal / term_months
    else:
        monthly_rate = (annual_rate_pct / 100.0) / 12.0
        factor = (1 + monthly_rate) ** term_months
        monthly = principal * monthly_rate * factor / (factor - 1)

    total = monthly * term_months
    overpay = total - principal
    return (
        f"Ануїтет: {monthly:.2f} / міс. "
        f"(кредит {principal:.2f}, {annual_rate_pct}% річних, {term_months} міс.). "
        f"Усього до сплати ≈ {total:.2f}, переплата ≈ {overpay:.2f}."
    )


class CompoundInterestInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    principal: float = Field(description="Початкова сума внеску")
    annual_rate_pct: float = Field(description="Річна ставка у відсотках")
    years: float = Field(description="Термін у роках")
    compounds_per_year: int = Field(
        default=12,
        description="Частота капіталізації: 1, 2, 4, 12 або 365",
    )

    @field_validator("principal")
    @classmethod
    def principal_ok(cls, v: float) -> float:
        if v <= 0:
            raise ValueError("Початкова сума має бути > 0")
        return v

    @field_validator("annual_rate_pct")
    @classmethod
    def rate_ok(cls, v: float) -> float:
        if v < 0 or v > 100:
            raise ValueError("Річна ставка має бути в діапазоні 0-100%")
        return v

    @field_validator("years")
    @classmethod
    def years_ok(cls, v: float) -> float:
        if v <= 0 or v > 100:
            raise ValueError("Термін має бути в діапазоні (0; 100]")
        return v

    @field_validator("compounds_per_year")
    @classmethod
    def compounds_ok(cls, v: int) -> int:
        if v not in (1, 2, 4, 12, 365):
            raise ValueError("compounds_per_year має бути одним із: 1, 2, 4, 12, 365")
        return v


@tool(args_schema=CompoundInterestInput)
def estimate_compound_interest(
    principal: float,
    annual_rate_pct: float,
    years: float,
    compounds_per_year: int = 12,
) -> str:
    """Оцінити кінцеву суму за складними відсотками.

    Використовуйте для депозитів або довгострокових внесків, коли
    потрібен розрахунок з капіталізацією відсотків.
    """
    rate = annual_rate_pct / 100.0
    final = principal * (1 + rate / compounds_per_year) ** (compounds_per_year * years)
    profit = final - principal
    return (
        f"Складні %: {principal:.2f} -> {final:.2f} за {years} р. "
        f"({annual_rate_pct}% річних, капіталізація {compounds_per_year}x/рік). "
        f"Прибуток ≈ {profit:.2f}."
    )


class DepositSearchInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    currency: str = Field(default="UAH", description='Валюта депозиту: "UAH", "USD" або "EUR"')
    min_amount: float = Field(default=0.0, description="Сума, яку клієнт планує вкласти")
    max_term_months: int = Field(default=24, description="Максимальний строк у місяцях")

    @field_validator("currency", mode="before")
    @classmethod
    def currency_ok(cls, v: object) -> str:
        code = _normalize_currency(str(v))
        if code not in {"UAH", "USD", "EUR"}:
            raise ValueError("Валюта депозиту має бути однією з: UAH, USD, EUR")
        return code

    @field_validator("min_amount")
    @classmethod
    def amount_ok(cls, v: float) -> float:
        if v < 0:
            raise ValueError("min_amount не може бути від'ємним")
        return v

    @field_validator("max_term_months")
    @classmethod
    def term_ok(cls, v: int) -> int:
        if not 1 <= v <= 60:
            raise ValueError("max_term_months має бути від 1 до 60")
        return v


@tool(args_schema=DepositSearchInput)
def search_deposit_offers(
    currency: str = "UAH",
    min_amount: float = 0.0,
    max_term_months: int = 24,
) -> str:
    """Знайти варіанти депозитів у навчальному каталозі банків.

    Використовуйте, коли користувач просить підібрати депозит,
    порівняти ставки або знайти пропозиції у певній валюті/на певний строк.
    """
    currency = _normalize_currency(currency)
    matches = [
        item
        for item in DEPOSIT_CATALOG
        if item["currency"] == currency
        and item["term_months"] <= max_term_months
        and (min_amount == 0 or item["min_amount"] <= min_amount)
    ]
    matches = sorted(matches, key=lambda x: x["annual_rate_pct"], reverse=True)
    if not matches:
        return (
            f"Немає пропозицій для currency={currency}, "
            f"min_amount={min_amount}, max_term_months={max_term_months}."
        )

    lines = [
        f"{i}. {d['bank']} — {d['product']}: {d['annual_rate_pct']}% річних, "
        f"{d['term_months']} міс., мін. {d['min_amount']:.0f} {d['currency']}"
        for i, d in enumerate(matches, start=1)
    ]
    return (
        f"Знайдено {len(matches)} депозит(ів) "
        f"(демо-каталог, не є фінансовою порадою):\n" + "\n".join(lines)
    )


class OpenDepositInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    bank: str = Field(description="Назва банку, напр. ПриватБанк")
    amount: float = Field(description="Сума вкладу")
    currency: str = Field(default="UAH", description='Валюта: "UAH", "USD" або "EUR"')
    term_months: int = Field(description="Строк у місяцях")
    product: str = Field(default="Стандарт", description="Назва депозитного продукту")

    @field_validator("amount")
    @classmethod
    def amount_ok(cls, v: float) -> float:
        if v <= 0:
            raise ValueError("Сума вкладу має бути > 0")
        return v

    @field_validator("currency", mode="before")
    @classmethod
    def currency_ok(cls, v: object) -> str:
        code = _normalize_currency(str(v))
        if code not in {"UAH", "USD", "EUR"}:
            raise ValueError("Валюта має бути однією з: UAH, USD, EUR")
        return code

    @field_validator("term_months")
    @classmethod
    def term_ok(cls, v: int) -> int:
        if not 1 <= v <= 60:
            raise ValueError("Строк має бути від 1 до 60 місяців")
        return v

    @field_validator("bank", "product")
    @classmethod
    def text_ok(cls, v: str) -> str:
        if len(v.strip()) < 2:
            raise ValueError("Поле не може бути порожнім")
        return v.strip()


def read_ledger() -> list[dict]:
    if not LEDGER_PATH.exists():
        return []
    return json.loads(LEDGER_PATH.read_text(encoding="utf-8"))


@tool(args_schema=OpenDepositInput)
def open_deposit(
    bank: str,
    amount: float,
    currency: str = "UAH",
    term_months: int = 12,
    product: str = "Стандарт",
) -> str:
    """Відкрити депозит у навчальному реєстрі (РИЗИКОВА → HITL).

    У Smart Home OS: напр. «депозит на ремонт / тепловий насос / апгрейд Matter».
    Викликай ЛИШЕ коли користувач ЯВНО просить відкрити / оформити депозит.
    Не використовуй для підбору, порівняння ставок чи розрахунку відсотків.
    Перед виконанням система зупиниться і запитає підтвердження людини.
    """
    record = {
        "bank": bank,
        "product": product,
        "amount": amount,
        "currency": _normalize_currency(currency),
        "term_months": term_months,
        "status": "opened",
    }
    ledger = read_ledger()
    ledger.append(record)
    LEDGER_PATH.write_text(
        json.dumps(ledger, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return (
        f"ДЕПОЗИТ ВІДКРИТО (навчальний реєстр {LEDGER_PATH.name}): "
        f"{bank} — {product}, {amount:.2f} {record['currency']}, {term_months} міс."
    )


ALL_TOOLS = [
    get_exchange_rate,
    calculate_loan_payment,
    estimate_compound_interest,
    search_deposit_offers,
    search_knowledge,
    open_deposit,
]
SAFE_TOOLS = [t for t in ALL_TOOLS if t.name not in RISKY_TOOLS]
BILLING_TOOLS = ALL_TOOLS
TOOLS_BY_NAME = {tool_.name: tool_ for tool_ in ALL_TOOLS}
