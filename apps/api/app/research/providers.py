"""Provider abstraction + source registry for Phase 7.

Five abc interfaces (statute, judgment, search, retrieval, citation-metadata)
with replaceable implementations. A missing/unconfigured provider returns an
explicit unavailable state — never fabricated research results.

Before wiring a live connector the operator must record terms-of-use review:
LegalSource.licensing must contain {"terms_reviewed": true, ...}; live fetch
refuses to run without it, so bulk scraping can never happen by accident.
"""
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import UTC, datetime


class ProviderUnavailable(Exception):
    """Raised when no provider (or no credential/access) can serve a source."""


@dataclass
class ProviderResult:
    ok: bool
    payload: dict = field(default_factory=dict)
    error: str = ""
    source_key: str = ""

    @staticmethod
    def unavailable(source_key: str, reason: str) -> "ProviderResult":
        return ProviderResult(ok=False, error=reason, source_key=source_key)


class StatuteProvider(ABC):
    @abstractmethod
    def fetch_statute(self, ref: dict) -> ProviderResult: ...
    @abstractmethod
    def fetch_provision(self, statute_ref: str, section: str) -> ProviderResult: ...


class JudgmentProvider(ABC):
    @abstractmethod
    def fetch_judgment(self, ref: dict) -> ProviderResult: ...


class LegalSearchProvider(ABC):
    @abstractmethod
    def search(self, query: str, filters: dict) -> ProviderResult: ...


class LegalRetrievalProvider(ABC):
    @abstractmethod
    def retrieve_document(self, source_key: str, doc_ref: str) -> ProviderResult: ...


class CitationMetadataProvider(ABC):
    @abstractmethod
    def lookup(self, citation: str) -> ProviderResult: ...


# ---------------------------------------------------------------------------
# Source registry helpers
# ---------------------------------------------------------------------------

DEFAULT_SOURCES = [
    {"source_key": "india_code", "name": "India Code",
     "category": "legislation", "jurisdiction": "IN", "official": True,
     "access_method": "manual", "base_url": "https://www.indiacode.nic.in",
     "licensing": {"terms_reviewed": False, "note": "Check Terms of Use before enabling live sync."},
     "attribution": "Source: India Code (indiacode.nic.in). Verify against the official text."},
    {"source_key": "egazette", "name": "eGazette of India",
     "category": "gazette", "jurisdiction": "IN", "official": True,
     "access_method": "manual", "base_url": "https://egazette.nic.in",
     "licensing": {"terms_reviewed": False, "note": "Gazette notifications; check redistribution terms."},
     "attribution": "Source: eGazette of India (egazette.nic.in)."},
    {"source_key": "sci", "name": "Supreme Court of India",
     "category": "court", "jurisdiction": "IN", "court": "Supreme Court of India",
     "official": True, "access_method": "manual",
     "base_url": "https://www.sci.gov.in",
     "licensing": {"terms_reviewed": False, "note": "Judgments; respect access controls, no CAPTCHA bypass."},
     "attribution": "Source: Supreme Court of India (sci.gov.in)."},
    {"source_key": "high_courts", "name": "Official High Court websites",
     "category": "court", "jurisdiction": "IN", "official": True,
     "access_method": "manual", "base_url": "",
     "licensing": {"terms_reviewed": False, "note": "Per-court sites; check each site's terms."},
     "attribution": "Source: respective High Court official website."},
    {"source_key": "fixture_dev", "name": "Development fixtures (labelled, non-authoritative)",
     "category": "repository", "jurisdiction": "IN", "official": False,
     "access_method": "fixture", "base_url": "",
     "licensing": {"terms_reviewed": True, "note": "Synthetic test data. NEVER a legal authority."},
     "attribution": "Development fixture — not a legal authority."},
]


def ensure_default_sources(db) -> list:
    """Idempotent registry seed. Never overwrites operator-edited rows."""
    from app.db.models import LegalSource
    out = []
    for spec in DEFAULT_SOURCES:
        row = db.query(LegalSource).filter_by(source_key=spec["source_key"]).first()
        if row is None:
            row = LegalSource(**spec)
            db.add(row)
            db.flush()
        out.append(row)
    db.commit()
    return out


def get_source(db, source_key: str):
    from app.db.models import LegalSource
    return db.query(LegalSource).filter_by(source_key=source_key).first()


def check_live_access(source) -> tuple[bool, str]:
    """Gate live fetching on terms review + enabled flag + no auth bypass."""
    if source is None:
        return False, "Unknown source."
    if not source.enabled:
        return False, f"Source '{source.source_key}' is disabled."
    lic = source.licensing or {}
    if not lic.get("terms_reviewed"):
        return False, (
            f"Source '{source.source_key}' has no recorded terms-of-use review. "
            "Review its Terms of Use, access restrictions, rate limits, attribution and "
            "redistribution rules, then record licensing.terms_reviewed=true. "
            "Live sync is refused until then."
        )
    if source.access_method == "fixture":
        return False, "Fixture source holds only labelled test data, not live authorities."
    return True, ""


def mark_sync(db, source, ok: bool, error: str = "", stats: dict | None = None):
    from datetime import UTC, datetime
    source.health = "healthy" if ok else "failed"
    source.last_sync_at = datetime.now(UTC)
    source.sync_error = "" if ok else (error or "")[:2000]
    if stats is not None:
        meta = dict(source.meta or {})
        meta["last_sync_stats"] = stats
        source.meta = meta
    db.commit()


# ---------------------------------------------------------------------------
# Fixture provider (explicitly labelled synthetic data for tests/dev)
# ---------------------------------------------------------------------------

FIXTURE_STATUTES = [
    {"ref": "IPC-1860", "title": "Indian Penal Code, 1860", "short_title": "IPC",
     "act_number": "45 of 1860", "year": 1860, "enactment_date": "1860-10-06",
     "commencement_date": "1862-01-01", "issuing_authority": "Parliament of India",
     "status": "repealed_in_part",
     "versions": [
         {"label": "Original 1860 text (fixture)", "effective_from": "1862-01-01",
          "effective_to": "2024-06-30", "amendment_source": "fixture",
          "commencement_notification": "fixture",
          "provisions": [
              {"section": "420", "heading": "Cheating and dishonestly inducing delivery of property (fixture)",
               "text": "Fixture text: whoever cheats and thereby dishonestly induces the person deceived to deliver any property. [FIXTURE — not the authoritative statutory text]",
               "effective_from": "1862-01-01", "effective_to": "2024-06-30"},
          ]},
     ],
     "relationships": [{"to_ref": "BNS-2023", "type": "REPLACED_BY",
                        "basis": "BNS commencement 2024-07-01 (fixture record)",
                        "source_ref": "fixture", "effective_date": "2024-07-01"}]},
    {"ref": "BNS-2023", "title": "Bharatiya Nyaya Sanhita, 2023", "short_title": "BNS",
     "act_number": "45 of 2023", "year": 2023, "enactment_date": "2023-12-25",
     "commencement_date": "2024-07-01", "issuing_authority": "Parliament of India",
     "status": "in_force",
     "versions": [
         {"label": "Commenced 2024-07-01 (fixture)", "effective_from": "2024-07-01",
          "effective_to": None, "amendment_source": "Act 45 of 2023 (fixture)",
          "commencement_notification": "S.O. 2790(E) dated 2024-07-01 (fixture)",
          "provisions": [
              {"section": "318", "heading": "Cheating (fixture)",
               "text": "Fixture text: whoever cheats shall be punished under section 318. [FIXTURE — not the authoritative statutory text]",
               "effective_from": "2024-07-01", "effective_to": None},
          ]},
     ],
     "relationships": [{"to_ref": "IPC-1860", "type": "CORRESPONDS_TO",
                        "basis": "Successor legislation; section mapping requires authoritative concordance (fixture)",
                        "source_ref": "fixture", "effective_date": "2024-07-01"}]},
    {"ref": "CRPC-1973", "title": "Code of Criminal Procedure, 1973", "short_title": "CrPC",
     "act_number": "2 of 1974", "year": 1973, "enactment_date": "1974-01-25",
     "commencement_date": "1974-04-01", "issuing_authority": "Parliament of India",
     "status": "repealed_in_part", "versions": [], "relationships": [
         {"to_ref": "BNSS-2023", "type": "REPLACED_BY",
          "basis": "BNSS commencement 2024-07-01 (fixture)", "source_ref": "fixture",
          "effective_date": "2024-07-01"}]},
    {"ref": "BNSS-2023", "title": "Bharatiya Nagarik Suraksha Sanhita, 2023", "short_title": "BNSS",
     "act_number": "46 of 2023", "year": 2023, "enactment_date": "2023-12-25",
     "commencement_date": "2024-07-01", "issuing_authority": "Parliament of India",
     "status": "in_force", "versions": [], "relationships": []},
    {"ref": "IEA-1872", "title": "Indian Evidence Act, 1872", "short_title": "Evidence Act",
     "act_number": "1 of 1872", "year": 1872, "enactment_date": "1872-03-15",
     "commencement_date": "1872-09-01", "issuing_authority": "Parliament of India",
     "status": "repealed_in_part", "versions": [], "relationships": [
         {"to_ref": "BSA-2023", "type": "REPLACED_BY",
          "basis": "BSA commencement 2024-07-01 (fixture)", "source_ref": "fixture",
          "effective_date": "2024-07-01"}]},
    {"ref": "BSA-2023", "title": "Bharatiya Sakshya Adhiniyam, 2023", "short_title": "BSA",
     "act_number": "47 of 2023", "year": 2023, "enactment_date": "2023-12-25",
     "commencement_date": "2024-07-01", "issuing_authority": "Parliament of India",
     "status": "in_force", "versions": [], "relationships": []},
]

FIXTURE_JUDGMENTS = [
    {"ref": "FIX-SC-001", "case_title": "Fixture — Sharma v State (synthetic, not a real judgment)",
     "court": "Supreme Court of India", "court_level": "SUPREME_COURT",
     "bench": "Fixture Bench", "case_number": "Crl.A. No. 1 of 2020 (fixture)",
     "judgment_date": "2021-03-15", "neutral_citation": "2021 INSC 000 (fixture)",
     "reported_citation": "(2021) 1 SCC 000 (fixture)",
     "statutes_cited": ["IPC-1860 s.420"],
     "paragraphs": [
         {"para_number": "1", "para_text": "Fixture paragraph 1: the question before us concerns cheating under section 420 of the Indian Penal Code. [FIXTURE]"},
         {"para_number": "12", "para_text": "Fixture paragraph 12: we hold that dishonest inducement to deliver property is the essence of the offence. [FIXTURE]"},
     ],
     "analysis": {"issues": ["Whether section 420 IPC applies on these fixture facts"],
                  "holding": "Fixture holding: dishonest inducement is essential. [FIXTURE]",
                  "provisions": ["IPC-1860 s.420"]},
     "propositions": [
         {"statement": "Dishonest inducement to deliver property is essential to cheating (fixture observation).",
          "origin": "COURT_HOLDING", "para_number": "12"}]},
    {"ref": "FIX-SC-002", "case_title": "Fixture — Verma v State (synthetic, distinguishes FIX-SC-001)",
     "court": "Supreme Court of India", "court_level": "SUPREME_COURT",
     "bench": "Fixture Bench", "case_number": "Crl.A. No. 2 of 2021 (fixture)",
     "judgment_date": "2022-06-20", "neutral_citation": "2022 INSC 000 (fixture)",
     "reported_citation": "(2022) 5 SCC 000 (fixture)",
     "statutes_cited": ["IPC-1860 s.420"],
     "paragraphs": [
         {"para_number": "3", "para_text": "Fixture paragraph 3: we distinguish Sharma on the ground that no delivery of property occurred here. [FIXTURE]"},
     ],
     "cites": [{"to_ref": "FIX-SC-001", "relationship": "DISTINGUISHED",
                "evidence_quote": "Fixture paragraph 3: we distinguish Sharma on the ground that no delivery of property occurred here. [FIXTURE]"}],
     "analysis": {"issues": ["Whether Sharma applies absent delivery of property"],
                  "holding": "Fixture holding: Sharma distinguished. [FIXTURE]",
                  "provisions": ["IPC-1860 s.420"]},
     "propositions": []},
    {"ref": "FIX-HC-001", "case_title": "Fixture — Delhi HC on limitation (synthetic)",
     "court": "High Court of Delhi", "court_level": "HIGH_COURT",
     "bench": "Single Judge (fixture)", "case_number": "W.P.(C) 1/2023 (fixture)",
     "judgment_date": "2023-01-10", "neutral_citation": "2023 DHC 000 (fixture)",
     "reported_citation": "", "statutes_cited": [],
     "paragraphs": [
         {"para_number": "5", "para_text": "Fixture paragraph 5: limitation must be computed from the date of knowledge. [FIXTURE]"},
     ],
     "analysis": {"issues": ["Computation of limitation"], "holding": "Fixture holding on limitation. [FIXTURE]",
                  "provisions": []},
     "propositions": []},
]


class FixtureStatuteProvider(StatuteProvider):
    name = "fixture"

    def fetch_statute(self, ref: dict) -> ProviderResult:
        for s in FIXTURE_STATUTES:
            if ref.get("ref") in (s["ref"], s["short_title"], s["title"]):
                return ProviderResult(ok=True, payload=dict(s, fixture=True), source_key="fixture_dev")
        return ProviderResult.unavailable("fixture_dev", f"No fixture statute for {ref}.")

    def fetch_provision(self, statute_ref: str, section: str) -> ProviderResult:
        r = self.fetch_statute({"ref": statute_ref})
        if not r.ok:
            return r
        for v in r.payload.get("versions", []):
            for p in v.get("provisions", []):
                if p["section"] == section:
                    return ProviderResult(ok=True, payload=dict(p, statute_ref=r.payload["ref"], fixture=True),
                                          source_key="fixture_dev")
        return ProviderResult.unavailable("fixture_dev", f"No fixture provision {statute_ref} s.{section}.")


class FixtureJudgmentProvider(JudgmentProvider):
    name = "fixture"

    def fetch_judgment(self, ref: dict) -> ProviderResult:
        want = (ref.get("ref") or ref.get("citation") or ref.get("case_title") or "").strip().lower()
        for j in FIXTURE_JUDGMENTS:
            hay = " ".join([j["ref"], j["case_title"], j["neutral_citation"],
                            j["reported_citation"], j["case_number"]]).lower()
            if want and want in hay:
                return ProviderResult(ok=True, payload=dict(j, fixture=True), source_key="fixture_dev")
        return ProviderResult.unavailable("fixture_dev", "No fixture judgment matches.")


class UnavailableSearchProvider(LegalSearchProvider):
    """Default live-search provider: honest unavailable state until wired."""
    name = "unavailable"

    def search(self, query: str, filters: dict) -> ProviderResult:
        return ProviderResult.unavailable(
            filters.get("source_key", "unknown"),
            "No live legal-search provider is configured. Ingest authorities via the "
            "fixture/dev pipeline or wire an authorized provider after terms review.")


class UnavailableRetrievalProvider(LegalRetrievalProvider):
    name = "unavailable"

    def retrieve_document(self, source_key: str, doc_ref: str) -> ProviderResult:
        return ProviderResult.unavailable(source_key, "No live document-retrieval provider is configured.")


class UnavailableCitationProvider(CitationMetadataProvider):
    name = "unavailable"

    def lookup(self, citation: str) -> ProviderResult:
        return ProviderResult.unavailable("unknown", "No citation-metadata provider is configured.")


def providers_for(source_key: str) -> dict:
    if source_key == "fixture_dev":
        return {"statute": FixtureStatuteProvider(), "judgment": FixtureJudgmentProvider(),
                "search": UnavailableSearchProvider(), "retrieval": UnavailableRetrievalProvider(),
                "citation": UnavailableCitationProvider()}
    return {"statute": None, "judgment": None, "search": UnavailableSearchProvider(),
            "retrieval": UnavailableRetrievalProvider(), "citation": UnavailableCitationProvider()}


def now_iso() -> str:
    return datetime.now(UTC).isoformat()
