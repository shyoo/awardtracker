"""Text-parsing helpers shared by plugins."""
import calendar
import re
from datetime import datetime
from typing import List, Optional

from bs4 import BeautifulSoup, Comment, NavigableString, Tag


_INVISIBLE_TAGS = frozenset({"script", "style", "noscript", "template", "head", "svg"})
_BLOCK_TAGS = frozenset({
    "address", "article", "aside", "blockquote", "br", "dd", "details", "dialog",
    "div", "dl", "dt", "fieldset", "figcaption", "figure", "footer", "form",
    "h1", "h2", "h3", "h4", "h5", "h6", "header", "hr", "li", "main", "nav",
    "ol", "p", "pre", "section", "summary", "table", "tbody", "td", "tfoot",
    "th", "thead", "tr", "ul",
})
_ACTIVITY_CHROME_TAGS = frozenset({
    "script", "style", "noscript", "template", "head", "svg",
    "header", "nav", "footer", "select", "option", "input",
})
_NON_ACTIVITY_ROLES = frozenset({"banner", "navigation", "contentinfo", "dialog"})
_NON_ACTIVITY_CONTAINER_RE = re.compile(
    r'(?:^|[-_\s])(?:'
    r'nav-drawer|navbar|banner|promo|promotion|offer|marketing|'
    r'cookie|modal|upcoming|cancell?ed|no-activity|empty-state|'
    r'date-picker|datepicker|booking-widget|search-widget'
    r')(?:$|[-_\s])',
    re.IGNORECASE,
)
_ACTIVITY_CONTAINER_RE = re.compile(
    r'activity|past[-_]?stay|stay[-_]?(?:card|item|row|list|history)|'
    r'transaction|points[-_]?(?:activity|history)|account[-_]?history',
    re.IGNORECASE,
)
_ACTIVITY_HEADING_RE = re.compile(
    r'^(?:all\s+|recent\s+|account\s+|points\s+|other\s+)?'
    r'(?:activity|past\s+stays?|stays?|transactions?|transaction\s+history|points\s+activity|'
    r'최근\s*활동|포인트\s*활동|활동\s*내역|적립\s*내역)$',
    re.IGNORECASE,
)
_ACTIVITY_RECORD_ATTR_RE = re.compile(
    r'activity|stay|transaction|history|card|item|row',
    re.IGNORECASE,
)
_SKIP_RECORD_RE = re.compile(
    r'\b(?:'
    r'cancell?ed|'
    r'upcoming\s+(?:stay|stays|reservation|reservations|trip|trips)|'
    r'showing\s+activity|filter\s+by|date\s+range|statement\s+as\s+of|'
    r'book\s+(?:by|between)|offer\s+(?:ends|valid|expires)|'
    r'register\s+(?:now|by)|apply\s+(?:now|by)|learn\s+more|'
    r'terms\s+(?:and\s+conditions|apply)|give\s+the\s+gift|'
    r'starting\s+at|copyright'
    r')\b|©',
    re.IGNORECASE,
)
_SKIP_LINE_RE = re.compile(
    r'\b(?:'
    r'member\s+since|joined|valid\s+(?:until|through|thru)|'
    r'status\s+(?:valid|through|until)|expires?\b|expiring\b|'
    r'(?:last\s+)?updated(?:\s+on)?|as\s+of\b'
    r')|가입일|만료',
    re.IGNORECASE,
)
_DEFAULT_QUALIFYING_ACTIVITY_RE = re.compile(
    r'(?:'
    r'[+-]\s*[\d,]+\s*(?:points?|pts)\b|'
    r'(?<!total\s)\b[\d,]+\s*(?:points?|pts)\b(?!\s*total\b)|'
    r'\b(?:points?|pts)\s*(?:earned|redeemed|used|added|credited|activity)\b|'
    r'\b(?:base|bonus)\s+points?\b|'
    r'\b(?:stay|stays|night|nights|completed\s+stay|check-?in|check-?out|'
    r'activity|earn|earned|redeem|redeemed|redemption|bonus|transfer|'
    r'dining|partner|credit|purchase|award|hotel|milestone|rollover|'
    r'amex|american\s+express|lyft|view\s+receipt|stay\s+details|book\s+again|folio|confirmation)\b|'
    r'보너스|적립|사용|숙박|이체|호텔|리워드|활동'
    r')',
    re.IGNORECASE,
)
_URL_RE = re.compile(r'https?://\S+', re.IGNORECASE)

_MONTHS = (
    r'Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|'
    r'Jul(?:y)?|Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?'
)


def parse_int(text: str) -> Optional[int]:
    """First run of digits in ``text`` (commas/spaces tolerated), or None."""
    if not text:
        return None
    m = re.search(r"\d[\d,\s]*", text)
    if not m:
        return None
    digits = re.sub(r"[^\d]", "", m.group(0))
    return int(digits) if digits else None


def _collect_visible_lines(node) -> List[str]:
    """Extract visible text lines from a BeautifulSoup node.

    Block-level elements separate lines while inline elements stay on the same
    line, and all HTML tags, attributes (such as URLs in ``href``), comments,
    and invisible tags are excluded.
    """
    chunks: List[str] = []

    def _walk(el) -> None:
        if isinstance(el, Comment):
            return
        if isinstance(el, NavigableString):
            text = re.sub(r'\s+', ' ', str(el))
            if text.strip():
                if (
                    chunks
                    and not chunks[-1].endswith(("\n", " "))
                    and not text.startswith((" ", ",", ".", ";", ":", ")", "]"))
                ):
                    chunks.append(" ")
                chunks.append(text)
            return
        if not isinstance(el, Tag):
            return
        name = (el.name or "").lower()
        if name in _INVISIBLE_TAGS:
            return
        is_block = name in _BLOCK_TAGS
        if is_block:
            chunks.append("\n")
        for child in el.children:
            _walk(child)
        if is_block:
            chunks.append("\n")

    _walk(node)
    joined = "".join(chunks)
    lines = []
    for raw_line in joined.splitlines():
        clean = re.sub(r'[ \t]+', ' ', raw_line).strip()
        if clean:
            lines.append(clean)
    return lines


def html_to_visible_text(html: str) -> str:
    """Return visible text from HTML (excluding tags, attributes, scripts, styles).

    Plain text without HTML markup is returned with line breaks preserved.
    """
    if not html:
        return ""
    if "<" not in html or ">" not in html:
        return html
    soup = BeautifulSoup(html, "html.parser")
    return "\n".join(_collect_visible_lines(soup))


def _extract_dates_from_text(text: str, today: datetime) -> List[datetime]:
    """Extract all valid dates (<= ``today``) from plain visible text."""
    dates: List[datetime] = []
    # Strip any literal URLs that may appear in plain text.
    clean_text = _URL_RE.sub(" ", text)

    # Match line-by-line so unrelated block elements cannot merge (e.g. "may" + "2026").
    for line in clean_text.splitlines():
        line = line.strip()
        if not line:
            continue

        # 1a. Same-month range: Month D1 - D2, YYYY (e.g. Nov 1 - 3, 2026) -> checkout day D2
        pattern_month_range = rf'\b({_MONTHS})[ \t]+\d{{1,2}}[ \t]*[-–—][ \t]*(\d{{1,2}}),?[ \t]+(20\d{{2}})\b'
        for m in re.finditer(pattern_month_range, line, re.IGNORECASE):
            m_str, d_str, y_str = m.group(1), m.group(2), m.group(3)
            for fmt in ('%b %d %Y', '%B %d %Y'):
                try:
                    dt = datetime.strptime(f"{m_str} {d_str} {y_str}", fmt)
                    if dt <= today:
                        dates.append(dt)
                    break
                except ValueError:
                    pass

        # 1b. Day range before month: D1 - D2 Month YYYY (e.g. 1 - 3 Nov 2026) -> checkout day D2
        pattern_day_range = rf'\b\d{{1,2}}[ \t]*[-–—][ \t]*(\d{{1,2}})[ \t]+({_MONTHS}),?[ \t]+(20\d{{2}})\b'
        for m in re.finditer(pattern_day_range, line, re.IGNORECASE):
            d_str, m_str, y_str = m.group(1), m.group(2), m.group(3)
            for fmt in ('%d %b %Y', '%d %B %Y'):
                try:
                    dt = datetime.strptime(f"{d_str} {m_str} {y_str}", fmt)
                    if dt <= today:
                        dates.append(dt)
                    break
                except ValueError:
                    pass

        # 1. Full dates: Month DD, YYYY (e.g. Mar 15, 2025, March 15, 2025)
        pattern_month_day = rf'\b({_MONTHS})[ \t]+(\d{{1,2}}),?[ \t]+(20\d{{2}})\b'
        for m in re.finditer(pattern_month_day, line, re.IGNORECASE):
            m_str, d_str, y_str = m.group(1), m.group(2), m.group(3)
            for fmt in ('%b %d %Y', '%B %d %Y'):
                try:
                    dt = datetime.strptime(f"{m_str} {d_str} {y_str}", fmt)
                    if dt <= today:
                        dates.append(dt)
                    break
                except ValueError:
                    pass

        # 2. Full dates: DD Month YYYY (e.g. 15 Mar 2025, 15 March 2025)
        pattern_day_month = rf'\b(\d{{1,2}})[ \t]+({_MONTHS}),?[ \t]+(20\d{{2}})\b'
        for m in re.finditer(pattern_day_month, line, re.IGNORECASE):
            d_str, m_str, y_str = m.group(1), m.group(2), m.group(3)
            for fmt in ('%d %b %Y', '%d %B %Y'):
                try:
                    dt = datetime.strptime(f"{d_str} {m_str} {y_str}", fmt)
                    if dt <= today:
                        dates.append(dt)
                    break
                except ValueError:
                    pass

        # 3. ISO / Dash dates: YYYY-MM-DD (e.g. 2025-03-15)
        for m in re.findall(r'\b(20\d{2}-\d{2}-\d{2})\b', line):
            try:
                dt = datetime.strptime(m, "%Y-%m-%d")
                if dt <= today:
                    dates.append(dt)
            except Exception:
                pass

        # 4. Dot / YYYY-first slash dates: YYYY.MM.DD (e.g. 2025.03.15 or 2025. 03. 15) or YYYY/MM/DD
        for m in re.findall(r'\b20\d{2}[ \t]*[./][ \t]*\d{1,2}[ \t]*[./][ \t]*\d{1,2}\b', line):
            try:
                clean = re.sub(r'\s+', '', m)
                parts = re.split(r'[./]', clean)
                dt = datetime(int(parts[0]), int(parts[1]), int(parts[2]))
                if dt <= today:
                    dates.append(dt)
            except Exception:
                pass

        # 5. Slash dates: MM/DD/YYYY or M/D/YYYY (e.g. 03/15/2025, 3/15/2025)
        for m in re.findall(r'\b(\d{1,2}/\d{1,2}/20\d{2})\b', line):
            try:
                dt = datetime.strptime(m, "%m/%d/%Y")
                if dt <= today:
                    dates.append(dt)
            except Exception:
                pass

        # 6. Korean full dates: YYYY년 MM월 DD일
        for m in re.findall(r'20\d{2}[ \t]*년[ \t]*\d{1,2}[ \t]*월[ \t]*\d{1,2}[ \t]*일', line):
            try:
                nums = re.findall(r'\d+', m)
                if len(nums) == 3:
                    dt = datetime(int(nums[0]), int(nums[1]), int(nums[2]))
                    if dt <= today:
                        dates.append(dt)
            except Exception:
                pass

        # 7. Month-Year only: Month YYYY (e.g. Mar 2025, March 2025)
        pattern_month_year = rf'(?<!\d )(?<!\d)\b({_MONTHS})[ \t]+(20\d{{2}})(?![ \t]*\d)'
        for m in re.finditer(pattern_month_year, line, re.IGNORECASE):
            m_str, y_str = m.group(1), m.group(2)
            for fmt in ('%b %Y', '%B %Y'):
                try:
                    parsed = datetime.strptime(f"{m_str} {y_str}", fmt)
                    _, last_day = calendar.monthrange(parsed.year, parsed.month)
                    dt = datetime(parsed.year, parsed.month, last_day)
                    if dt > today:
                        dt = datetime(parsed.year, parsed.month, min(today.day, last_day))
                    if dt <= today:
                        dates.append(dt)
                    break
                except ValueError:
                    pass

        # 8. ISO Month-Year: YYYY-MM (e.g. 2025-03)
        for m in re.finditer(r'(?<!\d)(20\d{2})-(\d{2})(?![-\d])', line):
            try:
                y, mon = int(m.group(1)), int(m.group(2))
                if 1 <= mon <= 12:
                    _, last_day = calendar.monthrange(y, mon)
                    dt = datetime(y, mon, last_day)
                    if dt > today:
                        dt = datetime(y, mon, min(today.day, last_day))
                    if dt <= today:
                        dates.append(dt)
            except Exception:
                pass

        # 9. Korean Month-Year: YYYY년 MM월
        for m in re.finditer(r'(20\d{2})[ \t]*년[ \t]*(\d{1,2})[ \t]*월(?![ \t]*\d{1,2}[ \t]*일)', line):
            try:
                y, mon = int(m.group(1)), int(m.group(2))
                if 1 <= mon <= 12:
                    _, last_day = calendar.monthrange(y, mon)
                    dt = datetime(y, mon, last_day)
                    if dt > today:
                        dt = datetime(y, mon, min(today.day, last_day))
                    if dt <= today:
                        dates.append(dt)
            except Exception:
                pass

    return dates


def extract_latest_date(html: str, today: Optional[datetime] = None) -> Optional[datetime]:
    """Most recent date (not in the future) in visible text of ``html``.

    Strips HTML tags, attributes (including URLs in ``href``/``src``), comments,
    and non-visible tags (``<script>``, ``<style>``, ``<head>``, etc.) before
    scanning. Recognises English month names, same-month date ranges, ISO /
    dotted / slash numerics, Korean 년/월/일 forms, and month-only forms
    (resolved to the last day of that month, capped at ``today``).
    """
    if not html:
        return None
    today = today or datetime.now()
    visible_text = html_to_visible_text(html)
    dates = _extract_dates_from_text(visible_text, today)
    return max(dates) if dates else None


def _element_attr_blob(el: Tag) -> str:
    parts = []
    for attr in ("id", "data-testid", "data-component-name", "aria-label"):
        val = el.get(attr)
        if val:
            parts.append(str(val))
    cls = el.get("class")
    if cls:
        parts.append(" ".join(cls) if isinstance(cls, list) else str(cls))
    return " ".join(parts)


def _prune_non_activity_nodes(soup: BeautifulSoup) -> None:
    """Remove page chrome, scripts, form inputs, and promo/upcoming/canceled blocks."""
    for tag in soup.find_all(list(_ACTIVITY_CHROME_TAGS)):
        tag.decompose()

    # Collect first to avoid mutating the tree while iterating.
    to_remove = []
    for el in soup.find_all(True):
        if el.attrs is None:
            continue
        role = (el.get("role") or "").lower()
        if role in _NON_ACTIVITY_ROLES:
            to_remove.append(el)
            continue
        blob = _element_attr_blob(el)
        if blob and _NON_ACTIVITY_CONTAINER_RE.search(blob):
            to_remove.append(el)
    for el in to_remove:
        if el.parent is not None:
            el.decompose()


def _find_activity_scopes(soup: BeautifulSoup) -> List[Tag]:
    """Locate DOM containers dedicated to account activity / past stays."""
    scopes: List[Tag] = []

    for el in soup.find_all(True):
        if el.name in ("html", "body", "main"):
            continue
        blob = _element_attr_blob(el)
        if blob and _ACTIVITY_CONTAINER_RE.search(blob):
            scopes.append(el)

    for heading in soup.find_all(["h1", "h2", "h3", "h4"]):
        h_text = re.sub(r'\s+', ' ', heading.get_text(" ", strip=True)).strip()
        if _ACTIVITY_HEADING_RE.match(h_text):
            parent = heading.parent
            if isinstance(parent, Tag) and parent.name not in ("html", "body", "main", "[document]"):
                scopes.append(parent)

    for table in soup.find_all("table"):
        thead = table.find("thead")
        if thead:
            thead_text = thead.get_text(" ", strip=True)
            if re.search(r'\b(?:points?|miles?|activity|stay|stays|transaction|earned|redeemed)\b|포인트|활동|적립', thead_text, re.IGNORECASE):
                scopes.append(table)

    # Deduplicate: drop any scope that is an ancestor of another (more specific)
    # container only if they are identical; keep outermost distinct activity sections
    # so we don't scan the same record twice.
    deduped: List[Tag] = []
    for candidate in scopes:
        if any(candidate is existing or existing in candidate.parents for existing in deduped):
            continue
        deduped = [ex for ex in deduped if candidate not in ex.parents]
        deduped.append(candidate)
    return deduped


def _extract_dates_from_record_lines(
    lines: List[str],
    today: datetime,
    qualifying_re: re.Pattern,
    require_qualifying_text: bool,
) -> List[datetime]:
    """Filter non-activity lines from a record and extract valid dates."""
    if not lines:
        return []
    full_text = "\n".join(lines)
    if _SKIP_RECORD_RE.search(full_text):
        return []
    kept_lines = [ln for ln in lines if not _SKIP_LINE_RE.search(ln)]
    if not kept_lines:
        return []
    kept_text = "\n".join(kept_lines)
    if require_qualifying_text and not qualifying_re.search(kept_text):
        return []
    return _extract_dates_from_text(kept_text, today)


def extract_latest_activity_date(
    html: str,
    today: Optional[datetime] = None,
    qualifying_re: Optional[re.Pattern] = None,
) -> Optional[datetime]:
    """Extract the most recent qualifying activity date from an activity page.

    Scopes extraction to qualifying activity records rather than scanning the
    entire HTML document, ignoring scripts, attributes/URLs (such as "Book Again"
    links), page chrome (header/nav/footer), promo banners, date-range filters,
    "Member since" metadata, and upcoming/canceled stays.
    """
    if not html:
        return None
    today = today or datetime.now()
    q_re = qualifying_re or _DEFAULT_QUALIFYING_ACTIVITY_RE

    soup = BeautifulSoup(html, "html.parser")
    _prune_non_activity_nodes(soup)

    explicit_scopes = _find_activity_scopes(soup)
    in_explicit_scope = bool(explicit_scopes)
    roots = explicit_scopes if in_explicit_scope else [soup.find("main") or soup.find("body") or soup]

    dates: List[datetime] = []

    for root in roots:
        # 1. Inspect explicit semantic record elements (<tr>, <li>, <article>)
        semantic_records: List[Tag] = []
        for el in root.find_all(["tr", "li", "article"]):
            if el.name == "tr" and el.find_parent("thead"):
                continue
            if el.name in ("li", "article") and el.find(["li", "article"]):
                continue
            semantic_records.append(el)

        for rec in semantic_records:
            lines = _collect_visible_lines(rec)
            rec_text = "\n".join(lines)
            if len(rec_text) > 1000:
                continue
            dates.extend(
                _extract_dates_from_record_lines(
                    lines, today, q_re, require_qualifying_text=not in_explicit_scope
                )
            )

        # 2. Inspect compact <div> / <p> cards not already covered by semantic records
        card_candidates: List[Tag] = []
        if in_explicit_scope and root.name in ("div", "p") and not root.find(["tr", "li", "article", "div", "p"]):
            card_candidates.append(root)
        for el in root.find_all(["div", "p"]):
            if el.find_parent(["tr", "li", "article"]):
                continue
            if el.find(["tr", "li", "article"]):
                continue
            card_candidates.append(el)

        # Process innermost containers first so we pick individual activity cards
        # rather than large outer wrappers.
        accepted_cards: List[Tag] = []
        for el in reversed(card_candidates):
            if any(el in child.parents for child in accepted_cards):
                continue
            lines = _collect_visible_lines(el)
            rec_text = "\n".join(lines)
            if not rec_text or len(rec_text) > 600:
                continue
            blob = _element_attr_blob(el)
            is_explicit_item = in_explicit_scope and bool(
                blob and _ACTIVITY_RECORD_ATTR_RE.search(blob)
            )
            found = _extract_dates_from_record_lines(
                lines,
                today,
                q_re,
                require_qualifying_text=not is_explicit_item,
            )
            if found:
                dates.extend(found)
                accepted_cards.append(el)

        # 3. Bare text fallback only when the scope contains no structured record tags
        if not dates and not semantic_records and not card_candidates:
            for line in _collect_visible_lines(root):
                dates.extend(
                    _extract_dates_from_record_lines(
                        [line], today, q_re, require_qualifying_text=True
                    )
                )

    return max(dates) if dates else None
