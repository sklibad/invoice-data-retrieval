import re
from dataclasses import dataclass
from typing import Dict, List, Tuple, Any, Callable
import fitz
import os, json
from PIL import Image
import pytesseract
import io
import unicodedata
from rapidfuzz import process, fuzz

LEGAL_FORMS_RE = (
    r"(?:"
    r"a\s*\.\s*s\s*\.|"                 # a.s. / a. s.
    r"s\s*\.\s*r\s*\.\s*o\s*\.|"        # s.r.o. / s. r. o.
    r"k\s*\.\s*s\s*\.|"                 # k.s.
    r"v\s*\.\s*o\s*\.\s*s\s*\.|"        # v.o.s.
    r"o\s*\.\s*p\s*\.\s*s\s*\.|"        # o.p.s.
    r"s\s*\.\s*p\s*\.|"                 # s.p.
    r"n\s*\.\s*p\s*\.|"                 # n.p.
    r"(?-i:SE)"                         # jen velké SE (case-sensitive)
    r")"
)

# Zdroj: Energetický regulační úřad, údaje platné k 6. 2. 2026
SUPPLIERS_CZ_ELECTRICITY = [
    "2 Energy s.r.o.",
    "Harfa Energo s.r.o.",
    "AGF Energy, a.s.",
    "innogy Energie, s.r.o.",
    "AP ENERGO s.r.o.",
    "IROMEZ s.r.o.",
    "ARMEX ENERGY, a.s.",
    "Jihlavské plynárny s.r.o.",
    "Avia Energo, s.r.o.",
    "Karlovarská plynárenská s.r.o.",
    "AVIS komodity, s.r.o.",
    "LAMA energy a.s.",
    "AZ Energies s.r.o.",
    "LC grid s.r.o.",
    "Best New Energy, s.r.o.",
    "L.D.Energy, s.r.o.",
    "bezDodavatele a.s.",
    "Letiště Ostrava, a.s.",
    "BIDLI energie, a.s.",
    "Letiště Praha, a. s.",
    "Bohemia Energie Obchod s.r.o.",
    "LIGNA a.s.",
    "Bonett Energie a.s.",
    "MND Energie a.s.",
    "CEFIL s.r.o.",
    "POP Airport s.r.o.",
    "CENTROPOL ENERGY, a.s.",
    "Powertica Energie a.s.",
    "CENTRUM ČERNÝ MOST s.r.o.",
    "Pražská energetika, a.s.",
    "Centrum Praha Jih-Chodov s.r.o.",
    "Pražská plynárenská, a.s.",
    "CK Energo, s.r.o.",
    "PRECHEZA a.s.",
    "Clever Energies s.r.o.",
    "Property Management Solutions s.r.o.",
    "CORASTA s.r.o.",
    "První česká energie a.s.",
    "CPI Energo, a.s.",
    "QUANTUM a.s.",
    "CTR Atmospherica Aviation a.s.",
    "Redigon, s.r.o.",
    "CTZ s.r.o.",
    "REKO a.s.",
    "České teplo s.r.o.",
    "Right Power, a.s.",
    "ČEZ, a.s.",
    "Rodinná energie a.s.",
    "ČEZ ESCO, a.s.",
    "SCF Property Services, a.s.",
    "ČEZ Prodej, a.s.",
    "ČEZ Distribuce, a.s."
    "Sev.en Inntech a.s.",
    "Delta Green s.r.o.",
    "Sev.en Zeta a.s.",
    "DEVELOP - start, spol. s r.o.",
    "Slovenské elektrárne Česká republika, s.r.o.",
    "Dobrá energie, s.r.o.",
    "Smart Energies Expert s.r.o.",
    "DRFG ENERGY s.r.o.",
    "Solar Global Energy a.s.",
    "EASY POWER s.r.o.",
    "SPP, a.s.",
    "EEIKA ŠAFRÁNEK s.r.o.",
    "Správa železnic, státní organizace",
    "EFG Green energy s.r.o.",
    "Strong energy s.r.o.",
    "EGO energie s.r.o.",
    "SUAS Commodities s.r.o.",
    "ELIMON a.s.",
    "TAURON Czech Energy s.r.o.",
    "ELYN ENERGIE a.s.",
    "Technologie hlavního města Prahy, a.s.",
    "Eneka s.r.o.",
    "TEDOM energie s.r.o.",
    "Energas Energy Solutions s.r.o.",
    "Teplárna Kladno s.r.o.",
    "Energie2, a.s.",
    "Teplárny Brno, a.s.",
    "Energie CČM s.r.o.",
    "TOMA, a.s.",
    "Energie MET s.r.o.",
    "TRAMACO ENERGY s.r.o.",
    "Energie Teplárny Brno, s.r.o.",
    "Transfer Energy a.s.",
    "ENERGOAQUA, a.s.",
    "UCED Prodej s.r.o.",
    "ENERGO Distribuce s.r.o.",
    "Utylis Energie s.r.o.",
    "ENERGO KD s.r.o.",
    "VEMEX Energie a.s.",
    "EnerSpot a.s.",
    "Veolia Komodity ČR, s.r.o.",
    "ENIC s.r.o.",
    "Virtual energy s.r.o.",
    "ENPZ, s.r.o.",
    "Východočeská energie s.r.o.",
    "Entri a.s.",
    "Výstaviště Praha, a.s.",
    "E.ON Energie, a.s.",
    "WATTe cz a.s.",
    "EP ENERGY TRADING, a.s. (EPET)",
    "Wattia energy a.s.",
    "eYello CZ, k.s. (Yello)",
    "Your energy, s.r.o.",
    "FONERGY s.r.o.",
    "Zásobování teplem Vsetín a.s.",
    "FREE for YOU s.r.o.",
    "Zet Energy a.s.",
    "free power s.r.o.",
    "ZT energy s.r.o.",
    "ZVU a.s.",
]

@dataclass
class Hit:
    label: str
    pattern: str
    weight: float
    snippet: str

@dataclass
class Evidence:
    page: int            # 1-indexované číslo stránky
    snippet: str         # krátký úryvek kolem nálezu
    method: str          # "regex", "section", "ocr-regex", ...

@dataclass
class FieldResult:
    value: Any | None
    confidence: float
    evidence: Evidence | None
    reason: str | None = None

@dataclass
class Candidate:
    value: Any
    confidence: float
    evidence: Evidence

class SupplierMatcher:
    def __init__(self, suppliers: list[str]):
        self.suppliers = suppliers
        self.keys = [normalize_key(x) for x in suppliers]

    def match(self, raw_name: str, min_score: int = 0.75) -> tuple[str | None, float]:
        q = normalize_key(raw_name)
        if not q:
            return None, 0.0

        # 1) exact substring hit (nejbezpečnější)
        hits = [(i, k) for i, k in enumerate(self.keys) if k and k in q]
        if hits:
            idx = max(hits, key=lambda t: len(t[1]))[0]
            return self.suppliers[idx], 1.0

        # 2) fuzzy partial (najde nejlepší část q, kde je název)
        best = process.extractOne(q, self.keys, scorer=fuzz.partial_token_set_ratio)
        if not best:
            return None, 0.0

        _, score, idx = best
        if score < min_score:
            return None, score / 100.0

        return self.suppliers[idx], score / 100.0

def strip_diacritics(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))

def normalize_text(s: str) -> str:
    s = s.replace("\xa0", " ")
    s = re.sub(r"\s+", " ", s)
    return s.strip()

def normalize_key(s: str) -> str:
    # 1) základní normalizace
    s = normalize_text(s).lower()
    # 2) odstranit všechny whitespace znaky (mezery, taby…)
    s = re.sub(r"\s+", "", s)
    return s

def find_snippet(text: str, m: re.Match, radius: int = 60) -> str:
    start = max(0, m.start() - radius)
    end = min(len(text), m.end() + radius)
    return text[start:end].strip()

def parse_cz_number(s: str) -> float:
    # "345.203,20" -> 345203.20 ; "90,13400" -> 90.134
    s = s.replace("\xa0", " ").replace(" ", "")
    s = s.replace(".", "").replace(",", ".")
    return float(s)

def parse_cz_date(s: str) -> str:
    # necháme jako string, jen sjednotíme mezery: "1. 1. 2024" -> "1.1.2024"
    s = s.replace("\xa0", " ")
    s = re.sub(r"\s*", "", s)
    return s

def classify_energy_type(
    text: str,
    min_score: float = 6.0,
    min_margin: float = 2.0
) -> Tuple[str, float, Dict[str, float], Dict[str, List[Hit]]]:
    """
    Konzervativní klasifikace: electricity / gas / heat / unknown.
    Vrací: (label, confidence, scores, hits_by_label)
    """
    t = normalize_text(text)

    # Silné indikátory + váhy
    RULES: Dict[str, List[Tuple[str, float]]] = {
        "electricity": [
            (r"\belektřin", 6.0),
            (r"\bel\.energie\b", 6.0)
        ],
        "gas": [
            (r"plyn", 6.0),
            (r"\bzemn[ií]\s+plyn", 6.0),
            (r"\bm3\b|\bm³\b", 6.0),
        ],
        "heat": [
            (r"\bgj\b", 6.0),
            (r"\btepl", 6.0),
            (r"\btepel", 6.0)
        ],
    }

    scores = {k: 0.0 for k in RULES}
    hits: Dict[str, List[Hit]] = {k: [] for k in RULES}

    for label, patterns in RULES.items():
        for pat, w in patterns:
            for m in re.finditer(pat, t, flags=re.IGNORECASE):
                scores[label] += w
                hits[label].append(Hit(label=label, pattern=pat, weight=w, snippet=find_snippet(t, m)))

    # Rozhodnutí: best score + margin
    ranked = sorted(scores.items(), key=lambda x: x[1], reverse=True)
    best_label, best_score = ranked[0]
    second_score = ranked[1][1] if len(ranked) > 1 else 0.0
    margin = best_score - second_score

    # Confidence: jednoduchý konzervativní odhad
    # (větší skóre + větší margin → vyšší jistota)
    confidence = 0.0
    if best_score > 0:
        confidence = min(1.0, (best_score / (best_score + second_score + 1e-6)) * (min(1.0, margin / 6.0) + 0.2))

    if best_score < min_score or margin < min_margin:
        return "unknown", confidence, scores, hits

    return best_label, confidence, scores, hits

def auto_rotate_with_osd(img: Image.Image) -> tuple[Image.Image, int]:
    """
    Vrátí (otočený_obrázek, úhel), kde úhel je 0/90/180/270.
    OSD vrací doporučenou rotaci pro narovnání textu.
    """
    try:
        osd = pytesseract.image_to_osd(img, lang="osd")
        m = re.search(r"Rotate:\s+(\d+)", osd)
        rotate = int(m.group(1)) if m else 0
        # PIL rotate je proti směru hodinových ručiček, OSD říká typicky rotaci ve směru hodin.
        if rotate in (90, 180, 270):
            img = img.rotate(-rotate, expand=True)
        return img, rotate
    except pytesseract.TesseractError:
        return img, 0

def extract_pages_text(pdf_path: str, min_chars: int = 200) -> tuple[list[str], str]:
    """
    Vrátí (pages_text, source) kde source je "text" nebo "ocr".
    """
    doc = fitz.open(pdf_path)
    pages = [normalize_text(page.get_text("text")) for page in doc]
    joined = " ".join(pages).strip()

    if len(joined) >= min_chars:
        return pages, "text"

    # OCR fallback: OCRnout všechny stránky (pro extrakci údajů bezpečnější než 1-2 stránky)
    pages_ocr = []
    for i in range(len(doc)):
        # OCR po stránkách: použijeme tvoji ocr_pdf_tesseract, ale jen pro 1 konkrétní stránku
        # => nejjednodušší je OCRnout max_pages=None v ocr_pdf_tesseract a pak rozdělit,
        # ale tady uděláme malý trik: dočasně OCRneme jen 1 stránku přes render.
        page = doc[i]
        zoom = 300 / 72
        mat = fitz.Matrix(zoom, zoom)
        pix = page.get_pixmap(matrix=mat, alpha=False)
        img = Image.open(io.BytesIO(pix.tobytes("png")))
        img2, _ = auto_rotate_with_osd(img)
        txt = pytesseract.image_to_string(img2, lang="ces+eng", config="--oem 1 --psm 6")
        pages_ocr.append(normalize_text(txt))

    return pages_ocr, "ocr"

def find_candidates_regex(
    pages: list[str],
    pattern: str,
    *,
    parser: Callable[[str], Any] | None = None,
    validator: Callable[[Any], bool] | None = None,
    base_conf: float = 0.85,
    method: str = "regex",
    group: int = 1
) -> list[Candidate]:
    out: list[Candidate] = []
    for pi, text in enumerate(pages):
        for m in re.finditer(pattern, text, flags=re.IGNORECASE):
            raw = m.group(group)
            try:
                val = parser(raw) if parser else raw
            except Exception:
                continue
            if validator and not validator(val):
                continue

            ev = Evidence(
                page=pi + 1,
                snippet=find_snippet(text, m),
                method=method
            )
            out.append(Candidate(value=val, confidence=base_conf, evidence=ev))
    return out

def pick_top(
    cands: list[Candidate],
    threshold: float,
) -> list[FieldResult]:
    if not cands:
        return [FieldResult(None, 0.0, None, reason="not found")]

    # 1) bucket by value (string key)
    buckets: dict[str, list[Candidate]] = {}
    for c in cands:
        key = str(c.value)
        buckets.setdefault(key, []).append(c)

    # 2) score each bucket = best confidence + bonus for repeats
    scored: list[Candidate] = []
    for key, group in buckets.items():
        best = max(group, key=lambda x: x.confidence)
        bonus = min(0.10, 0.05 * (len(group) - 1))  # max +0.10 for repeats
        scored.append(
            Candidate(best.value, min(1.0, best.confidence + bonus), best.evidence)
        )

    # 3) sort by confidence
    scored.sort(key=lambda x: x.confidence, reverse=True)
    best = scored[0]

    # 4) if best is below threshold -> keep old behavior (single None result)
    if best.confidence < threshold:
        return [FieldResult(None, best.confidence, best.evidence, reason=f"below threshold {threshold}")]

    # 5) return up to top_n results (only those above threshold)
    out: list[FieldResult] = []
    for cand in scored:
        if cand.confidence < threshold:
            break
        out.append(FieldResult(cand.value, cand.confidence, cand.evidence))

    return out

def parse_supplier_name(raw: str) -> str:
    s = normalize_text(raw)

    # běžné prefixy ve fakturách
    s = re.sub(r"^část\s+[a-z]\s+", "", s, flags=re.IGNORECASE)   # "ČÁST A "
    s = re.sub(r"^váš\s+", "", s, flags=re.IGNORECASE)            # "Váš ..."

    # uřízni přesně po právní formě (bez \b kvůli tečkám)
    m = re.search(rf"^(.+?{LEGAL_FORMS_RE})(?=[\s,;]|$)", s, flags=re.IGNORECASE)
    if m:
        return m.group(1).strip(" ,;")

    return s.strip(" ,;")

def extract_supplier_name_from_pages(
    pages: list[str],
    source: str,
    matcher: SupplierMatcher,
    min_score: int = 0.75
) -> FieldResult:
    # 1) primární: Dodavatel/Obchodník label
    c1 = find_candidates_regex(
        pages,
        r"(?:DODAVATEL\b|OBCHODN[ÍI]K\b|DISTRIBUTOR\b)\s*:?\s*(.+?)(?=\s+(?:IČ|IČO|DIČ|IBAN)\s*:|\s*$)",
        parser=parse_supplier_name,
        validator=lambda s: 3 <= len(s) <= 140,
        base_conf=0.85,
        method=f"{source}-regex"
    )
    res = pick_top(c1, threshold=0.80)[0]
    if res.value is not None:
        supplier, score = matcher.match(str(res.value), min_score=min_score)
        if score > min_score:
            return FieldResult(supplier, score, res.evidence)
        else:
            return FieldResult(res.value, res.confidence, res.evidence)

    # 2) fallback: firma + právní forma
    c2 = find_supplier_fallback_candidates(pages, source)  # tvoje majority-vote verze / nebo kandidáti

    # mapování každého kandidáta na whitelist
    mapped: list[Candidate] = []
    for cand in c2:
        supplier, score = matcher.match(str(cand.value), min_score=min_score)

        if supplier is None:
            continue
        # kombinace confidence
        conf = score
        mapped.append(Candidate(value=supplier, confidence=conf, evidence=cand.evidence))

    res2 = pick_top(mapped, threshold=0.95)
    if len(res2) > 1:
        return FieldResult(None, 0.0, None, reason=f"multiple candidates after mapping to whitelist: {[c.value for c in res2]}")
    
    if len(res2) > 0 and res2[0].value is not None:
        return res2[0]

    return FieldResult(None, 0.0, None, reason="supplier not found")

def extract_energy_only_cost_from_section(pages: list[str]) -> list[Candidate]:
    # najdi stránku se sekcí
    for pi, text in enumerate(pages):
        if re.search(r"PLATBY\s+ZA\s+SILOVOU\s+ELEKTŘINU", text, re.IGNORECASE):
            # vyřízni blok do další sekce (regulované platby)
            m = re.search(
                r"PLATBY\s+ZA\s+SILOVOU\s+ELEKTŘINU(.*?)(?:REGULOVANÉ\s+PLATBY|$)",
                text,
                flags=re.IGNORECASE
            )
            if not m:
                continue
            block = m.group(1)

            # heuristika řádku: "<qty> MWh <unit_price> <base_cost> [<base_cost>]"
            mm = re.search(
                r"(\d[\d .]*,\d+)\s*MWh\s+([0-9][0-9 .]*,\d{2})\s+([0-9][0-9 .]*,\d{2})(?:\s+([0-9][0-9 .]*,\d{2}))?",
                block,
                flags=re.IGNORECASE
            )
            if not mm:
                continue

            # vezmi poslední částku z řádku (v mnoha fakturách bývá základ daně uveden 2×)
            raw_cost = mm.group(4) or mm.group(3)

            try:
                cost = parse_cz_number(raw_cost)
            except Exception:
                continue

            ev = Evidence(
                page=pi + 1,
                snippet=find_snippet(text, mm),
                method="section"
            )
            # base_conf o něco nižší než “čistý label:value”, ale stále vysoká (sekce je silná kotva)
            return [Candidate(value=cost, confidence=0.85, evidence=ev)]

    return []

def find_supplier_fallback_candidates(pages: list[str], source: str) -> list[Candidate]:
    cands: list[Candidate] = []

    # firma končící právní formou, max ~80 znaků (konzervativní)
    LEGAL_FORM_TOKEN = rf"(?:{LEGAL_FORMS_RE})(?=$|[\s,;:.])"
    COMPANY_PAT = rf"(?<!\w)([A-Za-zÁ-Žá-ž0-9&\.\,\- ]{{3,80}}?{LEGAL_FORM_TOKEN})"

    for pi, text in enumerate(pages):
        for m in re.finditer(COMPANY_PAT, text, flags=re.IGNORECASE):
            raw = m.group(1)
            name = parse_supplier_name(raw)

            # snippet z rozsahu group(1) (lookahead match má nulovou délku)
            start, end = m.start(1), m.end(1)
            snippet = text[max(0, start - 90):min(len(text), end + 90)].strip()

            conf = 0.75 + (0.05 if pi == 0 else 0.0)  # page1 mírný bonus
            ev = Evidence(page=pi + 1, snippet=snippet, method=f"{source}-legalform-fallback")

            cands.append(Candidate(value=name, confidence=min(1.0, conf), evidence=ev))

    return cands

def extract_electricity_fields(pdf_path: str) -> dict[str, FieldResult]:
    pages, source = extract_pages_text(pdf_path)

    # validátory
    is_ean = lambda v: isinstance(v, str) and bool(re.fullmatch(r"\d{18}", v))
    is_nonneg = lambda v: isinstance(v, (int, float)) and v >= 0

    results: dict[str, FieldResult] = {}

    matcher = SupplierMatcher(SUPPLIERS_CZ_ELECTRICITY)
    res = extract_supplier_name_from_pages(pages, source, matcher, min_score=0.75)

    results["dodavatel"] = res

    """
    # Adresa odběrného místa
    c = find_candidates_regex(
        pages,
        r"Adresa\s+odběrného\s+místa\s*:\s*(.+?)\s*(?:EAN\s*OPM|Číslo\s+odběrného|$)",
        parser=lambda s: s.strip().rstrip(","),
        validator=lambda s: len(s) >= 8,
        base_conf=0.90,
        method=f"{source}-regex"
    )
    results["adresa_odberneho_mista"] = pick_best(c, threshold=0.75)

    # EAN
    c = find_candidates_regex(
        pages,
        r"EAN\s*OPM\s*:\s*(\d{18})",
        parser=lambda s: s.strip(),
        validator=is_ean,
        base_conf=0.97,
        method=f"{source}-regex"
    )
    results["ean"] = pick_best(c, threshold=0.90)

    # Číslo měřidla (často bývá "Číslo měřidla" / "Číslo elektroměru")
    c = find_candidates_regex(
        pages,
        r"(?:Číslo\s+měřidla|Číslo\s+elektroměru|Elektroměr)\s*:\s*([A-Z0-9\-\/]{4,20})",
        parser=lambda s: s.strip(),
        validator=lambda s: 4 <= len(s) <= 20,
        base_conf=0.85,
        method=f"{source}-regex"
    )
    results["cislo_meridla"] = pick_best(c, threshold=0.80)

    # Od / Do (fakturační období)
    c_from = find_candidates_regex(
        pages,
        r"FAKTURAČNÍ\s+OBDOBÍ\s+(\d{1,2}\.\s*\d{1,2}\.\s*\d{4})\s*[–-]\s*(\d{1,2}\.\s*\d{1,2}\.\s*\d{4})",
        parser=parse_cz_date,
        validator=lambda s: bool(re.fullmatch(r"\d{1,2}\.\d{1,2}\.\d{4}", s)),
        base_conf=0.95,
        method=f"{source}-regex",
        group=1
    )
    c_to = find_candidates_regex(
        pages,
        r"FAKTURAČNÍ\s+OBDOBÍ\s+(\d{1,2}\.\s*\d{1,2}\.\s*\d{4})\s*[–-]\s*(\d{1,2}\.\s*\d{1,2}\.\s*\d{4})",
        parser=parse_cz_date,
        validator=lambda s: bool(re.fullmatch(r"\d{1,2}\.\d{1,2}\.\d{4}", s)),
        base_conf=0.95,
        method=f"{source}-regex",
        group=2
    )
    results["od"] = pick_best(c_from, threshold=0.85)
    results["do"] = pick_best(c_to, threshold=0.85)

    # Spotřeba [MWh] – primárně MWh, fallback kWh (konverze)
    c_mwh = find_candidates_regex(
        pages,
        r"SPOTŘEBA\s+CELKEM.*?(\d[\d .]*,\d+)\s*MWh",
        parser=parse_cz_number,
        validator=is_nonneg,
        base_conf=0.90,
        method=f"{source}-regex"
    )
    c_kwh = find_candidates_regex(
        pages,
        r"SPOTŘEBA\s+CELKEM.*?(\d[\d .]*,\d+)\s*kWh",
        parser=lambda s: parse_cz_number(s) / 1000.0,
        validator=is_nonneg,
        base_conf=0.80,  # o něco nižší (konverze)
        method=f"{source}-regex"
    )
    results["spotreba_mwh"] = pick_best(c_mwh + c_kwh, threshold=0.80)

    # Náklady celkem bez DPH [Kč] – "Základ DPH (Kč)" (silná kotva)
    c = find_candidates_regex(
        pages,
        r"Základ\s+DPH\s*\(Kč\).*?(\d[\d .]*,\d{2})",
        parser=parse_cz_number,
        validator=is_nonneg,
        base_conf=0.92,
        method=f"{source}-regex"
    )
    results["naklady_celkem_bez_dph_czk"] = pick_best(c, threshold=0.85)

    # Náklady pouze silová elektřina bez DPH [Kč] – sekce "PLATBY ZA SILOVOU ELEKTŘINU"
    c = extract_energy_only_cost_from_section(pages)
    results["naklady_silova_elektrina_bez_dph_czk"] = pick_best(c, threshold=0.80)

    # Roční rezervovaná kapacita [MW]
    c = find_candidates_regex(
        pages,
        r"CENA\s+ZA\s+ROČNÍ\s+REZERVOVANOU\s+KAPACITU\s+(\d[\d .]*,\d+)\s*MW",
        parser=parse_cz_number,
        validator=is_nonneg,
        base_conf=0.92,
        method=f"{source}-regex"
    )
    results["rocni_rezervovana_kapacita_mw"] = pick_best(c, threshold=0.85)

    # Měsíční rezervovaná kapacita [MW]
    c = find_candidates_regex(
        pages,
        r"CENA\s+ZA\s+MĚSÍČNÍ\s+REZERVOVANOU\s+KAPACITU\s+(\d[\d .]*,\d+)\s*MW",
        parser=parse_cz_number,
        validator=is_nonneg,
        base_conf=0.92,
        method=f"{source}-regex"
    )
    results["mesicni_rezervovana_kapacita_mw"] = pick_best(c, threshold=0.85)

    # Nejvyšší naměřený čtvrthodinový výkon [MW]
    c = find_candidates_regex(
        pages,
        r"NAMĚŘENÉ\s*1/4\s*HOD\.\s*MAXIMUM\s+(\d[\d .]*,\d+)\s*MW",
        parser=parse_cz_number,
        validator=is_nonneg,
        base_conf=0.92,
        method=f"{source}-regex"
    )
    results["max_ctvrthodinovy_vykon_mw"] = pick_best(c, threshold=0.85)

    # Dodávka jalové energie [MVArh]
    c = find_candidates_regex(
        pages,
        r"(?:NEVYŽÁDANÁ\s+DODÁVKA\s+)?JALOV[ÉE]\s+ENERGIE\s+(\d[\d .]*,\d+)\s*MVArh",
        parser=parse_cz_number,
        validator=is_nonneg,
        base_conf=0.92,
        method=f"{source}-regex"
    )
    results["dodavka_jalove_energie_mvarh"] = pick_best(c, threshold=0.85)
    """
    return results

if __name__ == "__main__":
    folder = r"C:\ecoten\kuba_cervinka\faktury\electricity\scan"
    for fname in os.listdir(folder):
        if not fname.lower().endswith(".pdf"):
            continue

        path = os.path.join(folder, fname)
        pages, _ = extract_pages_text(path)
        label, conf, scores, hits = classify_energy_type(" ".join(pages))

        print(f"\n=== {fname} ===")
        #print(f"EnergyType: {label} (conf={conf:.3f})")

        if label == "electricity":
            fields = extract_electricity_fields(path)
            #print(fields)
            print(fields["dodavatel"].value)
            #for k, r in fields.items():
                #print(f"- {k}: {r.value} | conf={r.confidence:.2f} | page={r.evidence.page if r.evidence else None} | reason={r.reason}")