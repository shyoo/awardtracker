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
    r'date-picker(?!-button\b)|datepicker|booking-widget|search-widget'
    r')(?:$|[-_\s])',
    re.IGNORECASE,
)
_NON_ACTIVITY_SECTION_HEADING_RE = re.compile(
    r'^(?:upcoming\s+(?:activit(?:y|ies)|stays?|reservations?|trips?|flights?)|'
    r'cancell?ed\s+(?:stays?|reservations?|flights?|activit(?:y|ies)))$',
    re.IGNORECASE,
)
_ACTIVITY_CONTAINER_RE = re.compile(
    r'activit(?:y|ies)|past[-_]?stay|previous[-_]?(?:stay|activity)|'
    r'(?:other|stay|past|previous|activity|point)[-_]row(?:[-_]|$)|'
    r'stay[-_]?(?:card|item|row|list|history)|'
    r'transaction|points[-_]?(?:activity|history)|account[-_]?history',
    re.IGNORECASE,
)
_ACTIVITY_HEADING_RE = re.compile(
    r'^(?:all\s+|recent\s+|account\s+|points\s+|other\s+|previous\s+|past\s+)?'
    r'(?:activit(?:y|ies)|past\s+stays?|previous\s+stays?|stays?|'
    r'transactions?|transaction\s+history|points\s+activity|'
    r'최근\s*활동|포인트\s*활동|활동\s*내역|적립\s*내역)$',
    re.IGNORECASE,
)
_ACTIVITY_RECORD_ATTR_RE = re.compile(
    r'(?:^|[-_\s])(?:activit(?:y|ies)|stay|stays|transaction|transactions|'
    r'history|card|item|row|entry|record)(?:$|[-_\s])',
    re.IGNORECASE,
)
_ROW_DISQUALIFY_RE = re.compile(
    r'\b(?:'
    r'cancell?ed|cancellation\s*#|'
    r'points?\s+refunded|reservation\s+has\s+been\s+cancell?ed|'
    r'upcoming\s+(?:stay|stays|reservation|reservations|trip|trips|flight|flights|activity)|'
    r'pending\s+(?:stay|flight)|'
    r'after\s+you\s+complete\s+your\s+stay|'
    r'must\s+qualify\s+as\s+eligible\s+to\s+earn\s+points?'
    r')\b',
    re.IGNORECASE,
)
_SKIP_RECORD_RE = re.compile(
    r'\b(?:'
    r'cancell?ed|cancellation\s*#|'
    r'points?\s+refunded|reservation\s+has\s+been\s+cancell?ed|'
    r'upcoming\s+(?:stay|stays|reservation|reservations|trip|trips|flight|flights|activity)|'
    r'pending\s+(?:stay|flight)|'
    r'after\s+you\s+complete\s+your\s+stay|'
    r'must\s+qualify\s+as\s+eligible\s+to\s+earn\s+points?|'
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
    r'[+-]\s*[\d,]+\s*(?:points?|pts|miles?)\b|'
    r'(?<!total\s)\b[\d,]+\s*(?:points?|pts|miles?)\b(?!\s*total\b)|'
    r'\b(?:points?|pts|miles?)\s*(?:earned|redeemed|used|added|credited|posted|activity)\b|'
    r'\b(?:base|bonus|status|redeemable)\s+(?:points?|miles?)\b|'
    r'\b(?:stay|stays|night|nights|completed\s+stay|check-?in|check-?out|'
    r'flight|flights|airlines?|airways|posted|credited|'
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
    r'Jul(?:y)?|Aug(?:ust)?|Sept?(?:ember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?'
)


def _normalize_month(m_str: str) -> str:
    clean = m_str.rstrip('.')
    if clean.lower() == 'sept':
        return 'Sep'
    return clean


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

        # Track spans matched by full-day date patterns so month-only fallbacks
        # cannot re-match the month/year suffix of an already-parsed full date
        # (e.g. "3rd of November 2026" must not also parse "November 2026" as Nov 30).
        full_spans: List[tuple] = []

        # 1a. Same-month range: Month D1 - D2, YYYY (e.g. Nov 1 - 3, 2026, Nov 1st - 3rd, 2026) -> checkout day D2
        pattern_month_range = (
            rf'\b({_MONTHS})\.?[ \t]+\d{{1,2}}(?:st|nd|rd|th)?[ \t]*[-–—][ \t]*'
            rf'(\d{{1,2}})(?:st|nd|rd|th)?,?[ \t]+(20\d{{2}})\b'
        )
        for m in re.finditer(pattern_month_range, line, re.IGNORECASE):
            m_str, d_str, y_str = _normalize_month(m.group(1)), m.group(2), m.group(3)
            for fmt in ('%b %d %Y', '%B %d %Y'):
                try:
                    dt = datetime.strptime(f"{m_str} {d_str} {y_str}", fmt)
                    full_spans.append(m.span())
                    if dt <= today:
                        dates.append(dt)
                    break
                except ValueError:
                    pass

        # 1b. Day range before month: D1 - D2 [of] Month[,] YYYY (e.g. 1 - 3 Nov 2026, 1st - 3rd of November, 2026) -> checkout day D2
        pattern_day_range = (
            rf'\b\d{{1,2}}(?:st|nd|rd|th)?[ \t]*[-–—][ \t]*(\d{{1,2}})(?:st|nd|rd|th)?'
            rf'[ \t]+(?:of[ \t]+)?({_MONTHS})\.?,?[ \t]+(20\d{{2}})\b'
        )
        for m in re.finditer(pattern_day_range, line, re.IGNORECASE):
            d_str, m_str, y_str = m.group(1), _normalize_month(m.group(2)), m.group(3)
            for fmt in ('%d %b %Y', '%d %B %Y'):
                try:
                    dt = datetime.strptime(f"{d_str} {m_str} {y_str}", fmt)
                    full_spans.append(m.span())
                    if dt <= today:
                        dates.append(dt)
                    break
                except ValueError:
                    pass

        # 1. Full dates: Month DD, YYYY (e.g. Mar 15, 2025, March 15, 2025, Nov 3rd, 2026)
        pattern_month_day = rf'\b({_MONTHS})\.?[ \t]+(\d{{1,2}})(?:st|nd|rd|th)?,?[ \t]+(20\d{{2}})\b'
        for m in re.finditer(pattern_month_day, line, re.IGNORECASE):
            m_str, d_str, y_str = _normalize_month(m.group(1)), m.group(2), m.group(3)
            for fmt in ('%b %d %Y', '%B %d %Y'):
                try:
                    dt = datetime.strptime(f"{m_str} {d_str} {y_str}", fmt)
                    full_spans.append(m.span())
                    if dt <= today:
                        dates.append(dt)
                    break
                except ValueError:
                    pass

        # 2. Full dates: DD [of] Month[,] YYYY (e.g. 15 Mar 2025, 3rd of November, 2026)
        pattern_day_month = (
            rf'\b(\d{{1,2}})(?:st|nd|rd|th)?[ \t]+(?:of[ \t]+)?({_MONTHS})\.?,?[ \t]+(20\d{{2}})\b'
        )
        for m in re.finditer(pattern_day_month, line, re.IGNORECASE):
            d_str, m_str, y_str = m.group(1), _normalize_month(m.group(2)), m.group(3)
            for fmt in ('%d %b %Y', '%d %B %Y'):
                try:
                    dt = datetime.strptime(f"{d_str} {m_str} {y_str}", fmt)
                    full_spans.append(m.span())
                    if dt <= today:
                        dates.append(dt)
                    break
                except ValueError:
                    pass

        # 3. ISO / Dash dates: YYYY-MM-DD (e.g. 2025-03-15)
        for m in re.finditer(r'\b(20\d{2}-\d{2}-\d{2})\b', line):
            try:
                dt = datetime.strptime(m.group(1), "%Y-%m-%d")
                full_spans.append(m.span())
                if dt <= today:
                    dates.append(dt)
            except Exception:
                pass

        # 4. Dot / YYYY-first slash dates: YYYY.MM.DD (e.g. 2025.03.15 or 2025. 03. 15) or YYYY/MM/DD
        for m in re.finditer(r'\b20\d{2}[ \t]*[./][ \t]*\d{1,2}[ \t]*[./][ \t]*\d{1,2}\b', line):
            try:
                clean = re.sub(r'\s+', '', m.group(0))
                parts = re.split(r'[./]', clean)
                dt = datetime(int(parts[0]), int(parts[1]), int(parts[2]))
                full_spans.append(m.span())
                if dt <= today:
                    dates.append(dt)
            except Exception:
                pass

        # 5. Slash dates: MM/DD/YYYY or M/D/YYYY (e.g. 03/15/2025, 3/15/2025)
        for m in re.finditer(r'\b(\d{1,2}/\d{1,2}/20\d{2})\b', line):
            try:
                dt = datetime.strptime(m.group(1), "%m/%d/%Y")
                full_spans.append(m.span())
                if dt <= today:
                    dates.append(dt)
            except Exception:
                pass

        # 6. Korean full dates: YYYY년 MM월 DD일
        for m in re.finditer(r'20\d{2}[ \t]*년[ \t]*\d{1,2}[ \t]*월[ \t]*\d{1,2}[ \t]*일', line):
            try:
                nums = re.findall(r'\d+', m.group(0))
                if len(nums) == 3:
                    dt = datetime(int(nums[0]), int(nums[1]), int(nums[2]))
                    full_spans.append(m.span())
                    if dt <= today:
                        dates.append(dt)
            except Exception:
                pass

        if full_spans:
            chars = list(line)
            for s, e in full_spans:
                for idx in range(s, e):
                    chars[idx] = " "
            masked_line = "".join(chars)
        else:
            masked_line = line

        # 7. Month-Year only: Month YYYY (e.g. Mar 2025, March 2025)
        pattern_month_year = rf'(?<!\d )(?<!\d)\b({_MONTHS})\.?[ \t]+(20\d{{2}})(?![ \t]*\d)'
        for m in re.finditer(pattern_month_year, masked_line, re.IGNORECASE):
            m_str, y_str = _normalize_month(m.group(1)), m.group(2)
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
        for m in re.finditer(r'(?<!\d)(20\d{2})-(\d{2})(?![-\d])', masked_line):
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
        for m in re.finditer(r'(20\d{2})[ \t]*년[ \t]*(\d{1,2})[ \t]*월(?![ \t]*\d{1,2}[ \t]*일)', masked_line):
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

    # Remove <section> containers dedicated to upcoming or canceled activity
    # (e.g. Hilton's "<section><p>Upcoming activity</p>...</section>").
    sections_to_remove = []
    for sec in soup.find_all("section"):
        direct_headings = [
            ch for ch in sec.find_all(["h1", "h2", "h3", "h4", "h5", "h6", "p"], recursive=False)
            if re.sub(r'\s+', ' ', ch.get_text(" ", strip=True)).strip()
        ]
        if not direct_headings:
            continue
        first_text = re.sub(r'\s+', ' ', direct_headings[0].get_text(" ", strip=True)).strip()
        if _NON_ACTIVITY_SECTION_HEADING_RE.match(first_text):
            has_qualifying_heading = any(
                _ACTIVITY_HEADING_RE.match(re.sub(r'\s+', ' ', h.get_text(" ", strip=True)).strip())
                for h in direct_headings[1:]
            )
            if not has_qualifying_heading:
                sections_to_remove.append(sec)
    for sec in sections_to_remove:
        if sec.parent is not None:
            sec.decompose()


def _container_has_structured_records(el: Tag) -> bool:
    """True when ``el`` contains list, table, article, or explicit row/card children."""
    if el.find(["table", "ul", "ol", "article"]):
        return True
    for child in el.find_all(True):
        blob = _element_attr_blob(child)
        if blob and _ACTIVITY_RECORD_ATTR_RE.search(blob):
            return True
    return False


def _find_activity_scopes(soup: BeautifulSoup) -> List[Tag]:
    """Locate DOM containers dedicated to account activity / past stays."""
    scopes: List[Tag] = []

    for el in soup.find_all(True):
        if el.name in ("html", "body", "main"):
            continue
        blob = _element_attr_blob(el)
        if blob and _ACTIVITY_CONTAINER_RE.search(blob):
            scopes.append(el)

    for heading in soup.find_all(["h1", "h2", "h3", "h4", "h5", "h6", "p"]):
        h_text = re.sub(r'\s+', ' ', heading.get_text(" ", strip=True)).strip()
        if not h_text or len(h_text) > 60:
            continue
        if not _ACTIVITY_HEADING_RE.match(h_text):
            continue
        parent = heading.parent
        if not isinstance(parent, Tag) or parent.name in ("html", "body", "main", "[document]"):
            continue
        if heading.name == "p":
            # Only treat a <p> as a section title when it introduces a <section>
            # or a container holding structured activity records (e.g. Hilton's
            # "<section><p class='font-bold'>Previous activity</p>...</section>").
            if parent.name != "section" and not _container_has_structured_records(parent):
                continue
        elif heading.name == "h1":
            # Avoid letting a top-of-page hero banner (e.g. Hilton's
            # "<div class='container-fluid'><h1>Activity</h1><div data-testid='userInfo'>...</div></div>")
            # masquerade as the activity list container.
            if not _container_has_structured_records(parent):
                continue
        scopes.append(parent)

    for table in soup.find_all("table"):
        thead = table.find("thead")
        if thead:
            thead_text = thead.get_text(" ", strip=True)
            if re.search(
                r'\b(?:points?|miles?|activit(?:y|ies)|stay|stays|transaction|'
                r'earned|earnings?|redeemed|posted)\b|포인트|활동|적립',
                thead_text,
                re.IGNORECASE,
            ):
                scopes.append(table)

    # Deduplicate: keep outermost distinct activity sections so we don't scan
    # the same record twice.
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


def _extract_dates_from_record_element(
    el: Tag,
    lines: List[str],
    today: datetime,
    qualifying_re: re.Pattern,
    require_qualifying_text: bool,
) -> List[datetime]:
    """Extract valid activity dates from a record element's visible text, with
    an ``aria-label`` fallback when the card omits the year from visible text
    (e.g. Hilton's stayDetailsRow ``linkA11y`` / ``fullA11yDate`` labels).
    """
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

    found = _extract_dates_from_text(kept_text, today)
    if found:
        return found

    # Fallback: check aria-label attributes inside this already-validated record
    # (never href/src/scripts).
    aria_labels: List[str] = []
    for node in [el] + el.find_all(attrs={"aria-label": True}):
        label = (node.get("aria-label") or "").strip()
        if not label or _URL_RE.search(label):
            continue
        if _SKIP_RECORD_RE.search(label) or _SKIP_LINE_RE.search(label):
            continue
        aria_labels.append(label)
    if aria_labels:
        return _extract_dates_from_text("\n".join(aria_labels), today)
    return []


def _enclosing_single_card_disqualified(el: Tag, root: Tag, today: datetime) -> bool:
    """Return True if ``el`` sits inside a single-record card ancestor (within
    ``root``) that carries a row-level disqualifier such as ``Canceled stay``
    or ``Upcoming stay`` in a sibling column.

    Stops walking upward as soon as an ancestor holds multiple distinct
    date-bearing children (a multi-record list/section) so one canceled row
    never disqualifies a valid sibling row.
    """
    curr = el.parent
    while isinstance(curr, Tag) and curr is not root:
        lines = _collect_visible_lines(curr)
        text = "\n".join(lines)
        if len(text) > 1000:
            break
        # Count direct child subtrees that contain any date; >1 means we have
        # reached a list/container holding multiple records.
        dated_children = 0
        for ch in curr.find_all(recursive=False):
            if isinstance(ch, Tag):
                ch_text = "\n".join(_collect_visible_lines(ch))
                if ch_text and _extract_dates_from_text(ch_text, today):
                    dated_children += 1
                    if dated_children > 1:
                        return False
        if _ROW_DISQUALIFY_RE.search(text):
            return True
        curr = curr.parent
    return False


def _extract_from_roots(
    roots: List[Tag],
    in_explicit_scope: bool,
    today: datetime,
    q_re: re.Pattern,
) -> List[datetime]:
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
                _extract_dates_from_record_element(
                    rec, lines, today, q_re, require_qualifying_text=not in_explicit_scope
                )
            )

        # 2. Inspect explicit row/card <div> containers atomically (e.g. Hilton's
        #    <div data-testid="other-row-..."> or <div class="stay-card">), so
        #    a 2-column canceled row is rejected as a whole rather than letting
        #    its date column pass independently.
        explicit_row_divs: List[Tag] = []
        candidates_for_rows: List[Tag] = []
        if root.name == "div" and not root.find(["tr", "li", "article"]):
            candidates_for_rows.append(root)
        for el in root.find_all("div"):
            if el.find_parent(["tr", "li", "article"]):
                continue
            if el.find(["tr", "li", "article"]):
                continue
            candidates_for_rows.append(el)

        for el in candidates_for_rows:
            blob = _element_attr_blob(el)
            if not (blob and _ACTIVITY_RECORD_ATTR_RE.search(blob)):
                continue
            has_nested_row = any(
                _ACTIVITY_RECORD_ATTR_RE.search(_element_attr_blob(desc))
                for desc in el.find_all("div")
                if _element_attr_blob(desc)
            )
            if has_nested_row:
                continue
            explicit_row_divs.append(el)

        covered_row_divs: List[Tag] = []
        for row_el in explicit_row_divs:
            lines = _collect_visible_lines(row_el)
            rec_text = "\n".join(lines)
            if not rec_text or len(rec_text) > 1000:
                continue
            if _enclosing_single_card_disqualified(row_el, root, today):
                covered_row_divs.append(row_el)
                continue
            found = _extract_dates_from_record_element(
                row_el,
                lines,
                today,
                q_re,
                require_qualifying_text=not in_explicit_scope,
            )
            if found:
                dates.extend(found)
                covered_row_divs.append(row_el)
            elif _SKIP_RECORD_RE.search(rec_text):
                # Keep canceled/upcoming or promo rows sealed so Pass 3
                # cannot re-scan their inner columns or enclosing wrapper.
                covered_row_divs.append(row_el)

        covered_row_set = set(covered_row_divs)

        # 3. Inspect remaining compact <div> / <p> cards not covered by semantic
        #    records or explicit dated/disqualified row containers.
        card_candidates: List[Tag] = []
        if (
            in_explicit_scope
            and root.name in ("div", "p")
            and root not in covered_row_set
            and not root.find(["tr", "li", "article", "div", "p"])
        ):
            card_candidates.append(root)
        for el in root.find_all(["div", "p"]):
            if el in covered_row_set:
                continue
            if el.find_parent(["tr", "li", "article"]):
                continue
            if el.find(["tr", "li", "article"]):
                continue
            if any(p in covered_row_set for p in el.parents):
                continue
            if any(r in el.descendants for r in covered_row_divs):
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
            if not rec_text or len(rec_text) > 800:
                continue
            if _enclosing_single_card_disqualified(el, root, today):
                continue
            found = _extract_dates_from_record_element(
                el,
                lines,
                today,
                q_re,
                require_qualifying_text=True,
            )
            if found:
                dates.extend(found)
                accepted_cards.append(el)

        # 4. Bare text fallback only when the scope contains no structured record tags
        if not dates and not semantic_records and not explicit_row_divs and not card_candidates:
            for line in _collect_visible_lines(root):
                dates.extend(
                    _extract_dates_from_record_lines(
                        [line], today, q_re, require_qualifying_text=True
                    )
                )

    return dates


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
    dates: List[datetime] = []
    if explicit_scopes:
        dates = _extract_from_roots(explicit_scopes, True, today, q_re)

    # Fall back to scanning <main>/<body> with strict qualifying-text checks
    # if explicit scopes yielded nothing (e.g. a page whose hero banner matched
    # an activity heading while the real rows live in a separate unmarked section).
    if not dates:
        fallback_root = soup.find("main") or soup.find("body") or soup
        dates = _extract_from_roots([fallback_root], False, today, q_re)

    return max(dates) if dates else None
