"""Agentic RAG для billing + документи smart home / енергія.

ChromaDB PersistentClient. Tool: search_knowledge.
"""

from __future__ import annotations

import json
from pathlib import Path

import chromadb
from langchain_core.tools import tool
from pydantic import BaseModel, Field

from config import DATA

CHROMA_DIR = DATA / "chroma_db"
COLLECTION_NAME = "billing_home_knowledge_v1"
SEARCH_K = 3

# Ключові слова → id документа (підсилює MiniLM на українських запитах).
KEYWORD_TO_DOC: list[tuple[tuple[str, ...], str]] = [
    (("фгвфо", "гарант", "600 000", "600000", "вкладник"), "fgvfo-limit"),
    (("ануїтет", "диференці", "annuity", "differentiated"), "annuity-vs-differentiated"),
    (("складн", "капітал", "compound", "прост"), "compound-vs-simple"),
    (("інфляц", "реальн", "inflation"), "real-yield-inflation"),
    (("валютн", "ризик", "спред", "fx risk"), "fx-deposit-risk"),
    (("подат", "пдфо", "військов", "tax"), "deposit-interest-tax"),
    (("нбу", "офіційни", "frankfurter", "ринков"), "nbu-vs-market-rate"),
    (("строк депозит", "достроков", "3–6", "12+"), "deposit-term-choice"),
    (("ефективн", "apr", "комісі", "повн"), "effective-rate"),
    (("диверсиф", "кількох банк", "перевищує ліміт"), "diversify-banks"),
    (("тариф", "день-ніч", "day.night", "kwh", "електроенерг"), "energy-tariff-home"),
    (("теплов", "насос", "heat pump", "кредит на техн"), "heat-pump-loan"),
    (("ремонт", "апгрейд", "matter", "депозит на дом"), "deposit-home-upgrade"),
    (("звіт", "рекомендац", "smart home tech", "backlog"), "deposit-home-upgrade"),
    (("hems", "matter vs", "протокол"), "heat-pump-loan"),
]

# ≥8 змістовних документів домену (навчальні, не є фінансовою порадою).
KNOWLEDGE_DOCS: list[dict[str, str]] = [
    {
        "id": "fgvfo-limit",
        "topic": "deposit_guarantee",
        "source": "kb_fgvfo",
        "text": (
            "Фонд гарантування вкладів фізичних осіб (ФГВФО) в Україні гарантує "
            "повернення коштів вкладнику в разі неплатоспроможності банку. "
            "У навчальних матеріалах цього агента ліміт гарантії — 600 000 грн "
            "на одного вкладника в одному банку (включно з відсотками в межах ліміту). "
            "Валютні вклади відшкодовуються в гривні за курсом на день початку "
            "процедури виведення банку з ринку. Суми понад ліміт Фонд не покриває."
        ),
    },
    {
        "id": "annuity-vs-differentiated",
        "topic": "loan_payments",
        "source": "kb_loans",
        "text": (
            "Annuity vs differentiated loan payment. "
            "Ануїтетний платіж за кредитом однаковий щомісяця: спочатку більша частка "
            "йде на відсотки, згодом — на тіло. Диференційований платіж зменшується: "
            "тіло ділиться порівну, відсотки рахуються на залишок, тому перші платежі "
            "вищі, а загальна переплата зазвичай менша, ніж за ануїтетом. "
            "Калькулятор кредиту в цьому агенті рахує саме ануїтет, не диференційований графік."
        ),
    },
    {
        "id": "compound-vs-simple",
        "topic": "compound_interest",
        "source": "kb_interest",
        "text": (
            "Simple vs compound interest. "
            "Прості відсотки нараховуються лише на початкову суму. Складні відсотки "
            "капіталізуються: прибуток додається до бази, і наступне нарахування йде "
            "вже на більшу суму. Чим частіше капіталізація (місяць vs рік) при тій самій "
            "номінальній ставці, тим вища ефективна доходність."
        ),
    },
    {
        "id": "real-yield-inflation",
        "topic": "inflation",
        "source": "kb_inflation",
        "text": (
            "Реальна доходність депозиту приблизно дорівнює номінальній ставці мінус "
            "інфляція. Якщо депозит 12% річних, а інфляція 15%, реальна купівельна "
            "спроможність зменшується, навіть якщо гривневий залишок зростає. "
            "Порівнювати пропозиції варто не лише за номіналом, а й з урахуванням "
            "валюти вкладу та очікуваної інфляції."
        ),
    },
    {
        "id": "fx-deposit-risk",
        "topic": "fx_risk",
        "source": "kb_fx",
        "text": (
            "Валютний депозит (USD/EUR) захищає від знецінення гривні, але має "
            "валютний ризик у зворотному напрямку: якщо гривня зміцниться, "
            "перерахована в UAH сума може впасти. Ставки за валютними вкладами "
            "зазвичай нижчі, ніж за гривневими. Конвертація на вході й виході "
            "може з'їсти частину доходу через спред купівлі/продажу."
        ),
    },
    {
        "id": "deposit-interest-tax",
        "topic": "taxes",
        "source": "kb_tax",
        "text": (
            "В Україні проценти за депозитом є оподатковуваним доходом фізособи. "
            "У навчальних матеріалах агента базова схема: ПДФО 18% плюс військовий збір "
            "(ставка збору змінюється законодавством, часто 1.5% або 5%). "
            "Банк зазвичай утримує податок як податковий агент, тож на картку приходить "
            "сума вже після утримання. Перед реальною операцією перевіряйте чинні норми."
        ),
    },
    {
        "id": "nbu-vs-market-rate",
        "topic": "fx_rate",
        "source": "kb_nbu",
        "text": (
            "NBU official FX rate vs market/card rate. "
            "Офіційний курс НБУ — обліковий орієнтир, його публікують щодня. "
            "Картковий і готівковий курс банку відрізняється спредом: купівля дешевша "
            "за продаж. Для пар з гривнею агент бере курс НБУ, для пар без гривні — "
            "орієнтир ECB/Frankfurter. Це не комерційна пропозиція обміну в банку."
        ),
    },
    {
        "id": "deposit-term-choice",
        "topic": "deposit_term",
        "source": "kb_term",
        "text": (
            "Короткий депозит (3–6 місяців) дає гнучкість, якщо ставки можуть зрости "
            "або знадобляться гроші. Довший строк (12+ місяців) фіксує ставку, але "
            "дострокове розірвання часто знижує нараховані відсотки до мінімуму. "
            "Підбирати оферту варто після розуміння горизонту витрат. "
            "Каталог депозитів у агенті — навчальний, не повний ринок."
        ),
    },
    {
        "id": "effective-rate",
        "topic": "apr",
        "source": "kb_apr",
        "text": (
            "Номінальна ставка кредиту не дорівнює повній вартості. Комісії, страхування "
            "і схема погашення змінюють ефективну річну ставку (APR). Два кредити з "
            "однаковими 18% номіналу можуть мати різну переплату. Тому порівнюють "
            "загальну суму до сплати і графік платежів, а не лише рекламний відсоток."
        ),
    },
    {
        "id": "diversify-banks",
        "topic": "diversification",
        "source": "kb_diversify",
        "text": (
            "Гарантія ФГВФО рахується окремо в кожному банку. Якщо сума перевищує ліміт "
            "600 000 грн, навчальна рекомендація — розподілити вклади між кількома банками, "
            "а не тримати все в одній установі. Це зменшує ризик втрати суми понад гарантію, "
            "але не замінює оцінку надійності банку і не є інвестиційною порадою."
        ),
    },
    {
        "id": "energy-tariff-home",
        "topic": "home_energy",
        "source": "kb_smarthome",
        "text": (
            "У навчальному Smart Home OS рахунок за електроенергію (MCP get_energy_bill) "
            "відображає споживання kWh і тариф day_night. Нічний тариф зазвичай дешевший: "
            "має сенс зсувати бойлер, EV-зарядку та частину клімату на ніч. "
            "Порівнювати «кредит на тепловий насос» варто з економією на рахунку за рік, "
            "а не лише з номінальною ставкою кредиту. Тексти навчальні, не є енергоаудитом."
        ),
    },
    {
        "id": "heat-pump-loan",
        "topic": "home_finance",
        "source": "kb_smarthome",
        "text": (
            "Кредит на тепловий насос або HEMS-обладнання в цьому агенті рахується "
            "ануїтетним калькулятором calculate_loan_payment. Навчальна логіка: "
            "зіставити щомісячний платіж із різницею рахунків до/після модернізації "
            "(get_energy_bill + енергоспоживання). Не враховуйте субсидії автоматично — "
            "якщо користувач їх не назвав. Це не банківська оферта."
        ),
    },
    {
        "id": "deposit-home-upgrade",
        "topic": "home_finance",
        "source": "kb_smarthome",
        "text": (
            "Депозит «на ремонт / апгрейд Matter / нову техніку» підбирають через "
            "search_deposit_offers, а відкривають лише open_deposit після явного запиту "
            "і HITL. Короткий строк (3–6 міс.) зручніший, якщо купівля скоро; довший — "
            "якщо мета накопичити під велику модернізацію. Пам’ятайте ліміт ФГВФО 600 000 грн."
        ),
    },
]

_collection = None


def get_collection():
    """Повертає персистентну колекцію; гарантує статичні docs + зберігає dynamic (звіти)."""
    global _collection
    if _collection is not None:
        return _collection

    CHROMA_DIR.mkdir(exist_ok=True)
    client = chromadb.PersistentClient(path=str(CHROMA_DIR))
    collection = client.get_or_create_collection(name=COLLECTION_NAME)
    static_ids = {doc["id"] for doc in KNOWLEDGE_DOCS}
    existing = set(collection.get().get("ids") or [])
    missing = static_ids - existing
    if missing:
        docs = [doc for doc in KNOWLEDGE_DOCS if doc["id"] in missing]
        collection.add(
            ids=[doc["id"] for doc in docs],
            documents=[doc["text"] for doc in docs],
            metadatas=[
                {"source": doc["source"], "topic": doc["topic"], "kind": "static"}
                for doc in docs
            ],
        )
    _collection = collection
    return _collection


def index_dynamic_doc(
    doc_id: str,
    text: str,
    *,
    topic: str = "dynamic",
    source: str = "runtime",
    title: str = "",
) -> None:
    """Додає або оновлює документ (напр. затверджений звіт) без пересоздання колекції."""
    collection = get_collection()
    meta = {"source": source, "topic": topic, "kind": "dynamic", "title": title[:120]}
    existing = collection.get(ids=[doc_id]).get("ids") or []
    if doc_id in existing:
        collection.update(ids=[doc_id], documents=[text], metadatas=[meta])
    else:
        collection.add(ids=[doc_id], documents=[text], metadatas=[meta])


def _docs_by_ids(collection, ids: list[str]) -> list[dict]:
    if not ids:
        return []
    raw = collection.get(ids=ids)
    hits: list[dict] = []
    for i, doc_id in enumerate(raw.get("ids") or []):
        texts = raw.get("documents") or []
        metas = raw.get("metadatas") or []
        meta = metas[i] if i < len(metas) else {}
        hits.append(
            {
                "id": doc_id,
                "content": texts[i] if i < len(texts) else "",
                "source": meta.get("source", "?"),
                "topic": meta.get("topic", "?"),
                "distance": 0.0,
            }
        )
    return hits


def _keyword_ids(query: str) -> list[str]:
    q = query.casefold()
    found: list[str] = []
    for keys, doc_id in KEYWORD_TO_DOC:
        if any(key in q for key in keys) and doc_id not in found:
            found.append(doc_id)
    return found


def search_docs(query: str, k: int = SEARCH_K) -> list[dict]:
    """Прямий пошук: спочатку ключові влучання, далі векторний top-k."""
    collection = get_collection()
    boosted = _docs_by_ids(collection, _keyword_ids(query))
    raw = collection.query(query_texts=[query], n_results=k)
    vector_hits: list[dict] = []
    docs = (raw.get("documents") or [[]])[0]
    metas = (raw.get("metadatas") or [[]])[0]
    ids = (raw.get("ids") or [[]])[0]
    dists = (raw.get("distances") or [[]])[0]
    for i, text in enumerate(docs):
        meta = metas[i] if i < len(metas) else {}
        vector_hits.append(
            {
                "id": ids[i] if i < len(ids) else "?",
                "content": text,
                "source": meta.get("source", "?"),
                "topic": meta.get("topic", "?"),
                "distance": dists[i] if i < len(dists) else None,
            }
        )
    merged: list[dict] = []
    seen: set[str] = set()
    for hit in boosted + vector_hits:
        if hit["id"] in seen:
            continue
        seen.add(hit["id"])
        merged.append(hit)
        if len(merged) >= k:
            break
    return merged


class KnowledgeSearchInput(BaseModel):
    """Вхідні дані для пошуку в навчальній базі знань."""

    query: str = Field(
        ...,
        min_length=3,
        description=(
            "Пошуковий запит до бази знань: сформулюй тему або правило, "
            "а не сирий текст користувача, якщо можна точніше"
        ),
    )


@tool(args_schema=KnowledgeSearchInput)
def search_knowledge(query: str) -> str:
    """Шукає правила в навчальній базі billing + smart home finance.

    Фінанси: ФГВФО, ануїтет, складні %, інфляція, валютний ризик, податки,
    НБУ vs ринок, строк депозиту, ефективна ставка, диверсифікація.
    Дім: тарифи day/night і kWh, кредит на тепловий насос, депозит на апгрейд дому.

    НЕ використовуй для актуальних курсів, ануїтетного платежу з числами,
    складних % з конкретними параметрами чи підбору оферт —
    для цього є get_exchange_rate, calculate_loan_payment,
    estimate_compound_interest, search_deposit_offers; рахунок — MCP get_energy_bill.
    """
    hits = search_docs(query, k=SEARCH_K)
    if not hits:
        return json.dumps(
            {"status": "not_found", "query": query},
            ensure_ascii=False,
        )
    return json.dumps(
        {"status": "ok", "query": query, "results": hits},
        ensure_ascii=False,
    )
