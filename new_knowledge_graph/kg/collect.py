"""Step 1: collect source documents (guidance pages and clinical trials) into cache/docs/*.json.

Every document keeps: doc_id, layer, title, publisher, url, retrieved (date), text, and for trials the study details
(NCT ID, phase, enrollment, conditions, interventions). Nothing is invented: if a page can't be fetched it is
reported and skipped.
"""
import datetime as dt
import json
import re
import time
import urllib.robotparser
from urllib.parse import urlparse

from . import config, sources

DOCS = config.CACHE_DIR / "docs"
_robots = {}
LOG: list[dict] = []          # what happened to every guidance URL (written to output/SOURCES.md)


def _log(doc_id, publisher, url, status, reason=""):
    LOG.append(dict(doc_id=doc_id, publisher=publisher, url=url, status=status, reason=reason))


# ---------------------------------------------------------------- guidance pages

MOJIBAKE = re.compile(r"[\u00c2\u00c3\u00e2][\u0080-\u00bf\u20ac\u2018-\u201e\u2122]")


def fix_mojibake(s: str) -> str:
    """Undo UTF-8 text that was decoded as Latin-1/Windows-1252 ('Womenâ\x80\x99s' -> \"Women's\")."""
    if not s or not MOJIBAKE.search(s):
        return s
    for enc in ("cp1252", "latin-1"):
        try:
            return s.encode(enc).decode("utf-8")
        except (UnicodeEncodeError, UnicodeDecodeError):
            continue
    return s


def html_to_text(html) -> tuple[str, str]:
    """(title, main text) from an HTML page (str or bytes): keeps headings, paragraphs and list items."""
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(html, "html.parser")             # given bytes, it detects the page's real encoding
    title = (soup.find("h1") or soup.find("title"))
    title = re.sub(r"\s+", " ", title.get_text(" ", strip=True)) if title else ""
    for tag in soup(["script", "style", "noscript", "nav", "header", "footer", "aside", "form", "button", "svg", "iframe"]):
        tag.decompose()
    for sel in ['[class*="breadcrumb"]', '[class*="share"]', '[class*="cookie"]', '[class*="related"]',
                '[id*="footer"]', '[class*="footer"]', '[class*="navigation"]', '[role="navigation"]']:
        for tag in soup.select(sel):
            tag.decompose()
    root = soup.find("main") or soup.find("article") or soup.find(attrs={"role": "main"}) or soup.body or soup
    lines, seen = [], set()
    for el in root.find_all(["h1", "h2", "h3", "h4", "p", "li"]):
        if el.name in ("p", "li") and el.find_parent("li") is not None and el.name == "p":
            continue
        t = re.sub(r"\s+", " ", el.get_text(" ", strip=True))
        if len(t) < 3 or t in seen:
            continue
        seen.add(t)
        lines.append(("## " + t) if el.name in ("h1", "h2", "h3", "h4") else t)
    return title, "\n".join(lines)


def allowed_by_robots(url: str, session) -> bool:
    host = "{0.scheme}://{0.netloc}".format(urlparse(url))
    if host not in _robots:
        rp = urllib.robotparser.RobotFileParser()
        try:
            r = session.get(host + "/robots.txt", timeout=15)
            rp.parse(r.text.splitlines() if r.status_code == 200 else [])
        except Exception:
            rp.parse([])
        _robots[host] = rp
    return _robots[host].can_fetch(config.USER_AGENT, url)


def guidance_id(url: str) -> str:
    """Stable id from the page address, so adding or removing pages never relabels the others."""
    import hashlib
    return "G-" + hashlib.sha1(url.strip().encode()).hexdigest()[:8]


def collect_guidance(session, force=False) -> list[dict]:
    out = []
    for publisher, url in sources.GUIDANCE_PAGES:
        doc_id = guidance_id(url)
        path = DOCS / f"{doc_id}.json"
        if path.exists() and not force:
            out.append(json.loads(path.read_text()))
            _log(doc_id, publisher, url, "ok (cached)")
            continue
        if not allowed_by_robots(url, session):
            print(f"  skip {url}: disallowed by robots.txt")
            _log(doc_id, publisher, url, "skipped", "disallowed by robots.txt")
            continue
        try:
            r = session.get(url, timeout=45)
            r.raise_for_status()
        except Exception as e:
            print(f"  FAILED {url}: {e}")
            _log(doc_id, publisher, url, "failed", str(e).split(" for url")[0][:120])
            continue
        title, text = html_to_text(r.content)
        if len(text) < 300:
            print(f"  skip {url}: too little text extracted ({len(text)} chars)")
            _log(doc_id, publisher, url, "skipped", f"too little text extracted ({len(text)} chars)")
            continue
        _log(doc_id, publisher, url, "ok")
        doc = dict(doc_id=doc_id, layer="guidance", publisher=publisher, url=r.url, url_requested=url, title=title or url,
                   retrieved=str(dt.date.today()), text=text)
        path.write_text(json.dumps(doc, indent=1))
        print(f"  {doc_id} {publisher}: {title[:60]} ({len(text):,} chars)")
        out.append(doc)
        time.sleep(config.REQUEST_DELAY_S)
    return out


# ---------------------------------------------------------------- clinical trials (research layer)

def _g(d, *keys, default=None):
    for k in keys:
        if not isinstance(d, dict):
            return default
        d = d.get(k)
    return default if d is None else d


def trial_to_doc(study: dict) -> dict | None:
    """One ClinicalTrials.gov v2 study -> a document whose text lists ALL posted outcome analyses."""
    ps, rs = study.get("protocolSection", {}), study.get("resultsSection", {})
    nct = _g(ps, "identificationModule", "nctId")
    if not nct or not rs:
        return None
    title = _g(ps, "identificationModule", "briefTitle", default="")
    summary = _g(ps, "descriptionModule", "briefSummary", default="")
    phases = _g(ps, "designModule", "phases", default=[]) or []
    enrollment = _g(ps, "designModule", "enrollmentInfo", "count")
    conditions = _g(ps, "conditionsModule", "conditions", default=[])
    interventions = [i.get("name") for i in _g(ps, "armsInterventionsModule", "interventions", default=[]) if i.get("name")]
    lines = [f"Study: {title}", f"Conditions: {', '.join(conditions)}", f"Interventions: {', '.join(interventions)}",
             f"Phase: {', '.join(phases) or 'not applicable'}. Participants enrolled: {enrollment}.", f"Summary: {summary}"]
    n_analyses = 0
    for om in _g(rs, "outcomeMeasuresModule", "outcomeMeasures", default=[]):
        analyses = om.get("analyses") or []
        if not analyses:
            continue
        lines.append(f"Outcome ({om.get('type', '').lower()}): {om.get('title', '')} (time frame: {om.get('timeFrame', '')}).")
        for a in analyses:
            p = a.get("pValue")
            try:
                sig = "statistically significant" if float(str(p).replace("<", "").replace("=", "").strip()) < 0.05 \
                    else "not statistically significant"
            except ValueError:
                sig = "significance not reported"
            groups = a.get("groupDescription") or ""
            lines.append(f"  Analysis: {groups} {a.get('statisticalMethod', '')}; {a.get('paramType', '')} = "
                         f"{a.get('paramValue', '')}; p = {p} ({sig}).".replace("  ", " "))
            n_analyses += 1
    if n_analyses == 0:
        return None
    return dict(doc_id=f"T-{nct}", layer="research", publisher="ClinicalTrials.gov", title=title,
                url=f"https://clinicaltrials.gov/study/{nct}", retrieved=str(dt.date.today()),
                nct_id=nct, phase=", ".join(phases) or "N/A", enrollment=enrollment, conditions=conditions,
                interventions=interventions, text="\n".join(lines))


def collect_trials(session, max_trials=config.MAX_TRIALS, force=False) -> list[dict]:
    cached = sorted(DOCS.glob("T-*.json"))
    if cached and not force:
        return [json.loads(p.read_text()) for p in cached][:max_trials]
    out, token = [], None
    while len(out) < max_trials:
        params = dict(sources.TRIAL_QUERY)
        params["aggFilters"] = "results:with,studyType:int"
        if token:
            params["pageToken"] = token
        r = session.get(sources.CTGOV_API, params=params, timeout=60)
        if r.status_code == 400 and "aggFilters" in params:          # older API: filter on our side instead
            params.pop("aggFilters")
            r = session.get(sources.CTGOV_API, params=params, timeout=60)
        r.raise_for_status()
        data = r.json()
        for st in data.get("studies", []):
            if not st.get("hasResults", bool(st.get("resultsSection"))):
                continue
            if _g(st, "protocolSection", "designModule", "studyType") not in (None, "INTERVENTIONAL"):
                continue
            doc = trial_to_doc(st)
            if doc:
                (DOCS / f"{doc['doc_id']}.json").write_text(json.dumps(doc, indent=1))
                out.append(doc)
                if len(out) >= max_trials:
                    break
        token = data.get("nextPageToken")
        if not token:
            break
        time.sleep(config.REQUEST_DELAY_S)
    print(f"  {len(out)} completed trials with posted results")
    return out


def run(layers=("guidance", "research"), force=False) -> list[dict]:
    import requests
    DOCS.mkdir(parents=True, exist_ok=True)
    s = requests.Session()
    s.headers.update({"User-Agent": config.USER_AGENT, "Accept-Encoding": "gzip, deflate"})
    docs = []
    if "guidance" in layers:
        print("Collecting guidance pages...")
        LOG.clear()
        docs += collect_guidance(s, force)
        (config.CACHE_DIR / "collect_log.json").write_text(json.dumps(LOG, indent=1))
    if "research" in layers:
        print("Collecting clinical trials...")
        docs += collect_trials(s, force=force)
    return docs


def load_docs(layers=("guidance", "research")) -> list[dict]:
    from . import sources as S
    wanted = {guidance_id(url) for _, url in S.GUIDANCE_PAGES}
    docs = [json.loads(p.read_text()) for p in sorted(DOCS.glob("*.json"))]
    # only pages in the current source list (old position-numbered files G01.json... are ignored)
    docs = [d for d in docs if d["layer"] == "research" or d["doc_id"] in wanted]
    for d in docs:
        d["title"], d["text"] = fix_mojibake(d.get("title", "")), fix_mojibake(d["text"])
    return [d for d in docs if d["layer"] in layers]
