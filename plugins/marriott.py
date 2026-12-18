from typing import Dict, Any, List, Tuple, Optional
from datetime import datetime
import calendar
from bs4 import BeautifulSoup
from .base import ProviderPlugin, PluginError, InteractionRequiredError, add_months
from .parsing import extract_latest_activity_date, _collect_visible_lines
from seleniumbase import SB
import time
import re

class MarriottPlugin(ProviderPlugin):
    @property
    def name(self) -> str:
        return "Marriott Bonvoy"

    @property
    def plugin_id(self) -> str:
        return "marriott"

    @property
    def homepage_url(self) -> str:
        return "https://www.marriott.com/loyalty.mi"

    @property
    def logo_domain(self) -> str:
        return "marriott.com"

    @property
    def default_cpp(self) -> float:
        return 0.8

    @property
    def custom_tip(self) -> str:
        return "Check the checkbox/link for <strong>\"Trust this device for 90 days\"</strong> if prompted."

    def points_never_expire(self, status: str = None, has_exemption: bool = False) -> bool:
        if has_exemption:
            return True
        return "lifetime" in (status or "").lower()

    def get_never_expires_reason(self, status: str, has_exemption: bool = False) -> str:
        if has_exemption:
            return " (Exempt)"
        if "lifetime" in (status or "").lower():
            return " (Lifetime)"
        return ""

    def calculate_expiration(self, balance: int, status: str, last_activity_date: datetime, has_exemption: bool = False) -> datetime:
        if self.points_never_expire(status, has_exemption):
            return None
        from .base import add_months
        return add_months(last_activity_date, 24)

    def get_expiration_policy_description(self, status: str = None) -> str:
        return "Points expire after 24 months of inactivity. Any earning or redemption transaction extends them."
        
    def _extract_from_datalayer(self, page_source: str) -> Tuple[Optional[int], Optional[str]]:
        """Extracts points balance and status directly from Marriott's global dataLayer."""
        balance, status = None, None
        
        points_match = re.search(r'"mr_prof_points_balance"\s*:\s*"(\d+)"', page_source)
        if points_match:
            balance = int(points_match.group(1))
            
        status_match = re.search(r'"mr_prof_rewards_level"\s*:\s*"([^"]+)"', page_source)
        if status_match:
            status = status_match.group(1).strip()
            
        return balance, status

    _MONTHS_EN = {
        'jan': 1, 'january': 1,
        'feb': 2, 'february': 2,
        'mar': 3, 'march': 3,
        'apr': 4, 'april': 4,
        'may': 5,
        'jun': 6, 'june': 6,
        'jul': 7, 'july': 7,
        'aug': 8, 'august': 8,
        'sep': 9, 'sept': 9, 'september': 9,
        'oct': 10, 'october': 10,
        'nov': 11, 'november': 11,
        'dec': 12, 'december': 12,
    }
    _MONTHS_PATTERN = (
        r'Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|'
        r'Jul(?:y)?|Aug(?:ust)?|Sept?(?:ember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?'
    )
    _NON_POINTS_EXPIRY_RE = re.compile(
        r'\b(?:'
        r'free\s+night|certificate|suite\s+night|nightly\s+upgrade|'
        r'award\s+(?:certificate|night)|voucher|coupon|'
        r'offer\s+(?:ends|expires?)|promo(?:tion)?\s+(?:ends|expires?)|'
        r'credit\s+card|card\s+expires?|cookie'
        r')\b|무료\s*숙박|숙박권|인증서|쿠폰',
        re.IGNORECASE,
    )

    @classmethod
    def _parse_explicit_expiration_text(cls, text: str) -> Optional[datetime]:
        """Parse an explicit expiration date from a single cleaned text block."""
        if not text:
            return None

        # 1. English: "Expires Jun 2028", "Expires Jun 24, 2028",
        #    "Expires on January 15, 2027", "Expiring December 2029"
        m = re.search(
            rf'\b(?:expires?|expiring|expiry|expiration)\b(?:\s+(?:on|in|by)|\s*[:\-])?\s+'
            rf'({cls._MONTHS_PATTERN})\.?\s+(?:(\d{{1,2}}),?\s+)?(20\d{{2}})\b',
            text,
            re.IGNORECASE,
        )
        if m:
            month = cls._MONTHS_EN.get(m.group(1).lower())
            if month:
                year = int(m.group(3))
                day = int(m.group(2)) if m.group(2) else calendar.monthrange(year, month)[1]
                try:
                    return datetime(year, month, day)
                except ValueError:
                    pass

        # 2. English: "Expires 24 Jun 2028" / "Expires on 24 June 2028"
        m = re.search(
            rf'\b(?:expires?|expiring|expiry|expiration)\b(?:\s+(?:on|in|by)|\s*[:\-])?\s+'
            rf'(\d{{1,2}})\s+({cls._MONTHS_PATTERN})\.?,?\s+(20\d{{2}})\b',
            text,
            re.IGNORECASE,
        )
        if m:
            month = cls._MONTHS_EN.get(m.group(2).lower())
            if month:
                try:
                    return datetime(int(m.group(3)), month, int(m.group(1)))
                except ValueError:
                    pass

        # 3. English ISO / slash: "expire on 2029-08-20", "Expires: 06/24/2028"
        m = re.search(
            r'\b(?:expires?|expiring|expiry|expiration)\b(?:\s+(?:on|in|by)|\s*[:\-])?\s+(20\d{2}-\d{2}-\d{2})\b',
            text,
            re.IGNORECASE,
        )
        if m:
            try:
                return datetime.strptime(m.group(1), "%Y-%m-%d")
            except ValueError:
                pass

        m = re.search(
            r'\b(?:expires?|expiring|expiry|expiration)\b(?:\s+(?:on|in|by)|\s*[:\-])?\s+(\d{1,2}/\d{1,2}/20\d{2})\b',
            text,
            re.IGNORECASE,
        )
        if m:
            try:
                return datetime.strptime(m.group(1), "%m/%d/%Y")
            except ValueError:
                pass

        # 4. Korean: "2027년 3월 10일에 만료", "2028년 6월 만료", "만료: 2028년 6월 24일"
        m = re.search(
            r'(20\d{2})\s*년\s*(\d{1,2})\s*월(?:\s*(\d{1,2})\s*일)?[^.\n]{0,20}?만료',
            text,
        )
        if not m:
            m = re.search(
                r'만료(?:일|예정일)?\s*[:\-]?\s*(20\d{2})\s*년\s*(\d{1,2})\s*월(?:\s*(\d{1,2})\s*일)?',
                text,
            )
        if m:
            year, month = int(m.group(1)), int(m.group(2))
            if 1 <= month <= 12:
                day = int(m.group(3)) if m.group(3) else calendar.monthrange(year, month)[1]
                try:
                    return datetime(year, month, day)
                except ValueError:
                    pass

        # 5. Korean ISO / dot format near 만료: "만료일: 2028.06.24", "2028. 06. 만료"
        m = re.search(
            r'만료(?:일|예정일)?\s*[:\-]?\s*(20\d{2})\s*[-./]\s*(\d{1,2})(?:\s*[-./]\s*(\d{1,2}))?',
            text,
        )
        if not m:
            m = re.search(
                r'(20\d{2})\s*[-./]\s*(\d{1,2})(?:\s*[-./]\s*(\d{1,2}))?\s*\.?[^.\n]{0,10}?만료',
                text,
            )
        if m:
            year, month = int(m.group(1)), int(m.group(2))
            if 1 <= month <= 12:
                day = int(m.group(3)) if m.group(3) else calendar.monthrange(year, month)[1]
                try:
                    return datetime(year, month, day)
                except ValueError:
                    pass

        return None

    @classmethod
    def extract_marriott_expiration(cls, html: str) -> Optional[datetime]:
        """Parse Marriott Bonvoy's explicit points expiration notice from visible DOM text.

        Prioritizes the expiration label displayed alongside the points balance
        (e.g. ``Expires Jun 2028`` next to ``XXX Points``), then explicit
        points-expiration sentences, and finally standalone visible expiry
        notices while excluding scripts, HTML attributes, and certificate or
        promotional offer expiration dates.
        """
        if not html:
            return None

        soup = BeautifulSoup(html, "html.parser")
        for tag in soup.find_all(["script", "style", "noscript", "template", "head", "svg"]):
            tag.decompose()
        # Exclude Marriott's Earned Rewards cards so Free Night Award / Nightly
        # Upgrade Award expiry dates cannot be mistaken for points expiration.
        for el in soup.find_all(attrs={"id": re.compile(r"^(?:earned-rewards|awardcard)$", re.IGNORECASE)}):
            el.decompose()
        for el in soup.find_all(attrs={"data-testid": "earnedRewards"}):
            el.decompose()

        def _has_non_points_context(el) -> bool:
            curr = el
            for _ in range(3):
                if curr is None or getattr(curr, "name", None) in ("html", "body", "[document]"):
                    break
                ctx_text = re.sub(r'\s+', ' ', curr.get_text(" ", strip=True))
                if len(ctx_text) <= 400 and cls._NON_POINTS_EXPIRY_RE.search(ctx_text):
                    return True
                curr = curr.parent
            return False

        # Pass 1a: Explicit "Expires ..." element adjacent to the points balance
        # (e.g. Marriott's ui-library-Text "Expires Jun 2028" sibling of "XXX Points").
        for el in soup.find_all(["div", "span", "p", "small", "strong", "li"]):
            el_text = re.sub(r'\s+', ' ', el.get_text(" ", strip=True))
            if not el_text or len(el_text) > 120:
                continue
            parsed = cls._parse_explicit_expiration_text(el_text)
            if not parsed or _has_non_points_context(el):
                continue
            container = el
            for _ in range(3):
                if container is None or getattr(container, "name", None) in ("html", "body", "[document]"):
                    break
                container_text = re.sub(r'\s+', ' ', container.get_text(" ", strip=True))
                if len(container_text) <= 400 and re.search(r'\bpoints?\b|포인트', container_text, re.IGNORECASE):
                    if not cls._NON_POINTS_EXPIRY_RE.search(container_text):
                        return parsed
                container = container.parent

        # Remove nav/footer before broader visible-text passes.
        for tag in soup.find_all(["nav", "footer"]):
            tag.decompose()

        # Pass 1b: Visible line explicitly mentioning both "points" and expiration.
        visible_lines = _collect_visible_lines(soup)
        for line in visible_lines:
            if cls._NON_POINTS_EXPIRY_RE.search(line):
                continue
            if re.search(r'\bpoints?\b|포인트', line, re.IGNORECASE):
                parsed = cls._parse_explicit_expiration_text(line)
                if parsed:
                    return parsed

        # Pass 1c: Standalone visible expiration element not tied to awards/offers.
        if not soup.find_all(True):
            for line in visible_lines:
                if not cls._NON_POINTS_EXPIRY_RE.search(line):
                    parsed = cls._parse_explicit_expiration_text(line)
                    if parsed:
                        return parsed
            return None

        for el in soup.find_all(["div", "span", "p", "small", "strong", "li"]):
            if el.find(["div", "p", "li"]):
                continue
            el_text = re.sub(r'\s+', ' ', el.get_text(" ", strip=True))
            if not el_text or len(el_text) > 200:
                continue
            if _has_non_points_context(el):
                continue
            parsed = cls._parse_explicit_expiration_text(el_text)
            if parsed:
                return parsed

        return None

    def _extract_expiration_date(
        self,
        html: str,
        today: Optional[datetime] = None,
        fallback_html: Optional[str] = None,
    ) -> Optional[datetime]:
        """Extract the Marriott Bonvoy points expiration date.

        Strategy (in priority order):
        1. Parse Marriott's explicit expiration notice (e.g. ``Expires Jun 2028``,
           ``Expires Jun 24, 2028``, or Korean ``만료`` text) from the activity
           page, or from the dashboard HTML (``fallback_html``) if captured.
        2. Fall back to 24 months after the latest qualifying activity date
           extracted from visible activity records (ignoring scripts, URLs, and
           non-activity page text).
        3. Return ``None`` if neither signal is present.
        """
        explicit_date = self.extract_marriott_expiration(html)
        if explicit_date is not None:
            return explicit_date

        if fallback_html:
            explicit_date = self.extract_marriott_expiration(fallback_html)
            if explicit_date is not None:
                return explicit_date

        last_activity = extract_latest_activity_date(html, today=today)
        if last_activity is not None:
            return add_months(last_activity, 24)

        return None

    @classmethod
    def _parse_certificate_date(cls, text: str) -> Optional[str]:
        """Parse an Earned Rewards item expiration date into ``YYYY-MM-DD``."""
        if not text:
            return None

        # 1. English Month DD, YYYY (e.g. "Expires: Jan 15, 2027", "January 15, 2027")
        m = re.search(
            rf'\b({cls._MONTHS_PATTERN})\.?\s+(\d{{1,2}}),?\s+(20\d{{2}})\b',
            text,
            re.IGNORECASE,
        )
        if m:
            month = cls._MONTHS_EN.get(m.group(1).lower())
            if month:
                try:
                    return datetime(int(m.group(3)), month, int(m.group(2))).strftime("%Y-%m-%d")
                except ValueError:
                    pass

        # 2. English / European DD Month YYYY (e.g. "15 Jan 2027", "15. Jan 2027", "15 Jan, 2027")
        m = re.search(
            rf'\b(\d{{1,2}})\.?\s+({cls._MONTHS_PATTERN})\.?,?\s+(20\d{{2}})\b',
            text,
            re.IGNORECASE,
        )
        if m:
            month = cls._MONTHS_EN.get(m.group(2).lower())
            if month:
                try:
                    return datetime(int(m.group(3)), month, int(m.group(1))).strftime("%Y-%m-%d")
                except ValueError:
                    pass

        # 3. ISO / YYYY-first numeric: YYYY-MM-DD, YYYY.MM.DD, YYYY/MM/DD
        m = re.search(r'\b(20\d{2})[-./](\d{1,2})[-./](\d{1,2})\b', text)
        if m:
            try:
                return datetime(int(m.group(1)), int(m.group(2)), int(m.group(3))).strftime("%Y-%m-%d")
            except ValueError:
                pass

        # 4. Korean / CJK: YYYY년 M월 D일 or YYYY年M月D日
        m = re.search(r'(20\d{2})\s*[년年]\s*(\d{1,2})\s*[월月]\s*(\d{1,2})\s*[일日]', text)
        if m:
            try:
                return datetime(int(m.group(1)), int(m.group(2)), int(m.group(3))).strftime("%Y-%m-%d")
            except ValueError:
                pass

        # 5. US slash format: MM/DD/YYYY
        m = re.search(r'\b(\d{1,2})/(\d{1,2})/(20\d{2})\b', text)
        if m:
            try:
                return datetime(int(m.group(3)), int(m.group(1)), int(m.group(2))).strftime("%Y-%m-%d")
            except ValueError:
                pass

        # 6. Fallback to explicit expiration text parser (handles Month YYYY, etc.)
        parsed = cls._parse_explicit_expiration_text(text)
        if parsed is not None:
            return parsed.strftime("%Y-%m-%d")
        return None

    @classmethod
    def _is_free_night_award_card(cls, card) -> bool:
        """Identify the Free Night Awards card inside Marriott's Earned Rewards section."""
        if card.find(class_="icon-free-night-certificates"):
            return True
        if card.find(class_="icon-suite-night-awards") or card.find(class_="icon-gift"):
            return False
        header = card.find(class_="card-header__headtext") or card.find(["h6", "h5", "h4"])
        if header:
            header_text = header.get_text(" ", strip=True)
            if re.search(r'free\s*night|무료\s*숙박|無料宿泊|免费住宿', header_text, re.IGNORECASE):
                return True
        return False

    def _parse_free_night_awards(self, html: str) -> List[Dict[str, Any]]:
        """Extract active Free Night Awards from Marriott's activity page Earned Rewards section.

        Marriott renders each award category inside ``#earned-rewards``
        (``data-testid="earnedRewards"``) as an ``#awardcard`` whose Free Night
        Awards variant carries ``.icon-free-night-certificates`` and one
        ``.card-content__border`` / ``.item-container`` row per active award.
        If the lazy-loaded ``InsideItem`` rows have not hydrated yet but the
        card's count badge (``.black-circle-background``) reports active awards,
        placeholder entries are emitted so the awards are not silently dropped.
        """
        if not html:
            return []

        soup = BeautifulSoup(html, "html.parser")
        scope = (
            soup.find(id="earned-rewards")
            or soup.find(attrs={"data-testid": "earnedRewards"})
            or soup.find(attrs={"data-component-name": "o-account-earnedRewards"})
            or soup
        )

        cards = scope.find_all("div", id="awardcard")
        if not cards:
            cards = [
                el for el in scope.find_all("div", class_="card")
                if el.find(class_="card-header__icon") or el.find(class_="card-content")
            ]

        certificates: List[Dict[str, Any]] = []
        for card in cards:
            if not self._is_free_night_award_card(card):
                continue

            content = card.find(class_="card-content") or card
            items = content.find_all("div", class_="item-container")

            if items:
                for item in items:
                    left_el = item.find("div", class_="item-container__left")
                    right_el = item.find("div", class_="item-container__right")

                    name = ""
                    if left_el:
                        raw_parts = [
                            re.sub(r'\s+', ' ', child.get_text(" ", strip=True)).strip()
                            for child in left_el.find_all("div", recursive=False)
                        ]
                        parts = [p for p in raw_parts if p and p not in (":", "-", "|")]
                        if len(parts) >= 2:
                            label = parts[0].rstrip(": ").strip()
                            desc = " ".join(parts[1:]).lstrip(": ").strip().rstrip(".")
                            if label and desc and desc.lower() not in label.lower():
                                name = f"{label}: {desc}"
                            else:
                                name = label or desc
                        elif len(parts) == 1:
                            name = parts[0].rstrip(": ").strip()
                        else:
                            flat = re.sub(r'\s+', ' ', left_el.get_text(" ", strip=True)).strip()
                            flat = re.sub(r'\s*:\s*:\s*', ': ', flat).strip(": ")
                            name = flat

                    if not name:
                        name = "Marriott Free Night Award"

                    expiration_date = None
                    if right_el:
                        expiration_date = self._parse_certificate_date(
                            right_el.get_text(" ", strip=True)
                        )

                    certificates.append({
                        "name": name,
                        "expiration_date": expiration_date,
                        "details": {},
                    })
            else:
                # Fallback when #awardcard rendered its count badge / border slots
                # before InsideItem finished lazy-loading.
                count = 0
                badge = card.find("div", class_="black-circle-background")
                if badge:
                    digits = re.sub(r"[^\d]", "", badge.get_text(strip=True))
                    if digits:
                        count = int(digits)
                if count <= 0:
                    count = len(content.find_all("div", class_="card-content__border"))
                for _ in range(min(count, 50)):
                    certificates.append({
                        "name": "Marriott Free Night Award",
                        "expiration_date": None,
                        "details": {},
                    })

        return certificates

    def _wait_for_earned_rewards(self, sb) -> None:
        """Wait briefly for Marriott's lazy-loaded InsideItem rows to hydrate."""
        try:
            if sb.is_element_present("#awardcard"):
                sb.wait_for_element_present("#awardcard .item-container", timeout=6)
        except Exception:
            pass

    def _check_for_mfa(self, sb) -> bool:
        """Helper to detect if Marriott is presenting an MFA passcode/OTP challenge page."""
        try:
            curr_url = sb.get_current_url().lower()
            if "send-otp-challenge" in curr_url or "otp-challenge" in curr_url or "otp-challenge.mi" in curr_url:
                return True
            if "default.mi" in curr_url or "myaccount" in curr_url or "activity.mi" in curr_url:
                # We successfully reached a logged-in dashboard/portal or homepage, definitely not blocked by MFA
                return False
        except Exception:
            pass
            
        mfa_selectors = (
            "input#otp, input[name='otp'], input[name='code'], input[id*='otp' i], "
            "input[name*='otp' i], input[id*='passcode' i], input[name*='passcode' i], "
            "input[id*='verification' i]"
        )
        mfa_visible = False
        try:
            mfa_visible = sb.is_element_visible(mfa_selectors)
        except Exception:
            pass
            
        mfa_text_detected = False
        try:
            text_content = sb.get_page_source().lower()
            mfa_keywords = [
                "one-time passcode", "verification code", "security code", "enter code", 
                "six-digit", "6-digit", "one-time code", "temporary code", 
                "enter the code", "security screening", "mfa", "otp", "verify your identity",
                "challenge question",
                "일회용 비밀번호", "인증 코드", "인증번호", "본인 확인", "6자리", "보안 질문"
            ]
            if any(kw in text_content for kw in mfa_keywords):
                # Ensure we are not logged in or looking at standard pages
                if not any(x in curr_url for x in ["myaccount", "default.mi", "activity.mi"]):
                    mfa_text_detected = True
        except Exception:
            pass
            
        return mfa_visible or mfa_text_detected

    def _fill_login_form(self, sb, username: str, password: str, auto_submit: bool = True) -> None:
        """Fills the Marriott login form and optionally submits it."""
        user_selector = "input[name*='Email'], input[name='user-id'], input[id*='email']"
        pass_selector = "input[type='password'], input[name*='Password'], input[id*='password']"
        submit_selector = "button[data-testid='sign-in-btn-submit'], button[data-testid*='submit'], button[type='submit']"
        
        if not sb.is_element_visible(user_selector):
            time.sleep(2)
            
        if not sb.is_element_visible(user_selector):
            raise InteractionRequiredError("Could not find login form, might be blocked by captcha or layout changed.")

        # Click, focus, clear and type username
        sb.wait_for_element_visible(user_selector, timeout=10)
        try:
            sb.click(user_selector)
            sb.sleep(0.5)
            sb.clear(user_selector)
            sb.send_keys(user_selector, username)
        except Exception:
            pass
        sb.sleep(1)
        
        # Click, focus, clear and type password
        sb.wait_for_element_visible(pass_selector, timeout=10)
        try:
            sb.click(pass_selector)
            sb.sleep(0.5)
            sb.clear(pass_selector)
            sb.send_keys(pass_selector, password)
        except Exception:
            pass
        sb.sleep(1)
        
        # Safe verify and fallback using JS with arguments (fully escaped/safe)
        try:
            user_val = sb.get_attribute(user_selector, "value")
            pass_val = sb.get_attribute(pass_selector, "value")
            
            if not user_val:
                user_el = sb.find_element(user_selector)
                sb.execute_script("arguments[0].value = arguments[1];", user_el, username)
                sb.execute_script("arguments[0].dispatchEvent(new Event('input', { bubbles: true }));", user_el)
                
            if not pass_val:
                pass_el = sb.find_element(pass_selector)
                sb.execute_script("arguments[0].value = arguments[1];", pass_el, password)
                sb.execute_script("arguments[0].dispatchEvent(new Event('input', { bubbles: true }));", pass_el)
                sb.sleep(0.5)
        except Exception:
            pass
            
        if auto_submit:
            sb.wait_for_element_visible(submit_selector, timeout=10)
            sb.click(submit_selector)
        else:
            try:
                if not sb.is_element_checked("input[name='remember_me']"):
                    sb.click("input[name='remember_me']")
            except Exception:
                pass
            
    def fetch_data(self, username: str, password: str, profile_dir: str = None) -> Dict[str, Any]:
        result = {"balance": 0, "status": "Unknown", "expiration_date": None, "certificates": []}
        
        try:
            with SB(uc=True, headless=False, user_data_dir=profile_dir) as sb:
                # 1. Open Marriott sign-in URL first. If already logged in, it will redirect to the dashboard.
                sb.uc_open_with_reconnect("https://www.marriott.com/sign-in.mi", 4)
                sb.sleep(5)
                
                # Check for redirection to language-specific pages (e.g. /ko/sign-in.mi or /ko/default.mi)
                current_url = sb.get_current_url()
                import urllib.parse
                lang_prefix = ""
                try:
                    parsed_url = urllib.parse.urlparse(current_url)
                    path_parts = parsed_url.path.strip("/").split("/")
                    if path_parts and len(path_parts[0]) == 2:
                        lang_prefix = f"/{path_parts[0]}"
                except Exception:
                    pass
                
                # Check if we were redirected to the dashboard (e.g. dataLayer has mr_prof_points_balance)
                dashboard_html = sb.get_page_source()
                balance, status = self._extract_from_datalayer(dashboard_html)
                
                if balance is None:
                    # 2. Not logged in (still on sign-in page) -> Fill login form
                    self._fill_login_form(sb, username, password, auto_submit=True)
                    
                    # 3. Wait for login to complete
                    login_success = False
                    start_time = time.time()
                    while time.time() - start_time < 20:
                        curr_url = sb.get_current_url().lower()
                        if "default.mi" in curr_url or "myaccount" in curr_url or "activity.mi" in curr_url:
                            login_success = True
                            break
                        # Check if dataLayer has points
                        try:
                            bal, _ = self._extract_from_datalayer(sb.get_page_source())
                            if bal is not None:
                                login_success = True
                                break
                        except Exception:
                            pass
                        # Check if password input is gone
                        try:
                            if not sb.is_element_visible("input[type='password']"):
                                sb.sleep(1)
                                curr_url = sb.get_current_url().lower()
                                if "default.mi" in curr_url or "myaccount" in curr_url or "activity.mi" in curr_url or not sb.is_element_visible("input[type='password']"):
                                    login_success = True
                                    break
                        except Exception:
                            pass
                        sb.sleep(0.5)

                    if not login_success:
                        if self._check_for_mfa(sb):
                            raise InteractionRequiredError("Marriott Bonvoy requested a one-time passcode verification (MFA). Please run Interactive Login to resolve this.")
                        
                        visible_text = ""
                        try:
                            visible_text = sb.get_text("body").lower()
                        except Exception:
                            pass
                        current_url = sb.get_current_url()
                        
                        is_cred_error = (
                            "login-failure" in current_url or
                            sb.is_element_visible(".is-error") or
                            sb.is_element_visible(".error-label") or
                            sb.is_element_visible("[id*='-error']") or
                            "incorrect" in visible_text or
                            "trouble signing in" in visible_text or
                            "invalid" in visible_text or
                            "올바르지" in visible_text or
                            "일치하지" in visible_text or
                            "오류" in visible_text or
                            "실패" in visible_text
                        )
                        if is_cred_error:
                            raise PluginError("Invalid credentials or login failed.")
                        raise InteractionRequiredError("Login timed out or MFA required. Please resolve manually.")
                        
                    # Check for MFA immediately after login
                    if self._check_for_mfa(sb):
                        raise InteractionRequiredError("Marriott Bonvoy requested a one-time passcode verification (MFA). Please run Interactive Login to resolve this.")

                    # Update lang_prefix after login redirect has finished
                    current_url = sb.get_current_url()
                    try:
                        parsed_url = urllib.parse.urlparse(current_url)
                        path_parts = parsed_url.path.strip("/").split("/")
                        if path_parts and len(path_parts[0]) == 2:
                            lang_prefix = f"/{path_parts[0]}"
                    except Exception:
                        pass

                    dashboard_html = sb.get_page_source()
                    balance, status = self._extract_from_datalayer(dashboard_html)
                    
                if self._check_for_mfa(sb):
                    raise InteractionRequiredError("Marriott Bonvoy requested a one-time passcode verification (MFA). Please run Interactive Login to resolve this.")

                # Always navigate to activity page to extract the latest activity, expiration date, and Free Night Awards
                activity_url = f"https://www.marriott.com{lang_prefix}/loyalty/myAccount/activity.mi"
                sb.open(activity_url)
                sb.sleep(6)
                self._wait_for_earned_rewards(sb)
                
                if self._check_for_mfa(sb):
                    raise InteractionRequiredError("Marriott Bonvoy requested a one-time passcode verification (MFA). Please run Interactive Login to resolve this.")
                
                activity_html = sb.get_page_source()

                # Update balance and status if we didn't get them from dashboard
                if balance is None:
                    balance, status = self._extract_from_datalayer(activity_html)
                    if balance is None:
                        # Final UI extraction fallback
                        points_selector = ".m-account-points, [data-testid='member-points'], [data-testid*='points-balance'], .points-value, .t-subtitle-xl"
                        try:
                            sb.wait_for_element_visible(points_selector, timeout=10)
                            clean_points = "".join(filter(str.isdigit, sb.get_text(points_selector)))
                            if clean_points:
                                balance = int(clean_points)
                        except Exception:
                            with open("marriott_activity_dump.html", "w", encoding="utf-8") as f:
                                f.write(activity_html)
                            raise PluginError("Could not find points on activity page after login. Page source saved to marriott_activity_dump.html.")
                        
                        try:
                            status_text = sb.get_text(".m-account-status, [data-testid='member-status'], .t-label-s")
                            status = status_text.strip()
                        except Exception:
                            pass

                # Extract Expiration Date (explicit "Expires ..." first, else 24 months from last activity)
                expiration_date = self._extract_expiration_date(
                    activity_html, fallback_html=dashboard_html
                )
                if expiration_date is not None:
                    result["expiration_date"] = expiration_date

                # Extract active Free Night Awards from Earned Rewards
                try:
                    result["certificates"] = self._parse_free_night_awards(activity_html)
                except Exception:
                    pass
                
                if balance is not None: result["balance"] = balance
                if status is not None: result["status"] = status
                return result
                
        except InteractionRequiredError:
            raise
        except Exception as e:
            raise PluginError(f"Scraping failed: {str(e)}")

    def interactive_login(self, username: str, password: str, profile_dir: str = None) -> Optional[Dict[str, Any]]:
        """
        Interactive login to allow the user to resolve MFA / captchas and log in to Marriott Bonvoy.
        """
        with SB(uc=True, headless=False, user_data_dir=profile_dir) as sb:
            sb.uc_open_with_reconnect("https://www.marriott.com/sign-in.mi", 4)
            sb.sleep(4)

            # Prefill credentials if form is visible
            try:
                self._fill_login_form(sb, username, password, auto_submit=False)
            except Exception:
                pass

            # Monitor URL and close window automatically when logged in
            try:
                start_time = time.time()
                success = False
                while time.time() - start_time < 300:


                    curr_url = sb.get_current_url().lower()
                    if "myaccount" in curr_url or "activity.mi" in curr_url or "default.mi" in curr_url:
                        # Settle and verify points can be extracted or dashboard is reached
                        sb.sleep(5)
                        balance, _ = self._extract_from_datalayer(sb.get_page_source())
                        if balance is not None or sb.is_element_visible(".m-account-points") or sb.is_element_visible("[data-testid='member-points']") or "default.mi" in curr_url:
                            success = True
                            break
                    time.sleep(2)

                if not success:
                    raise PluginError("Interactive login timed out after 5 minutes or dashboard failed to load.")

                sb.sleep(3) # Let session write completely

                # Extract balance/status/expiration now that the session is live, mirroring
                # fetch_data()'s post-login extraction so no second browser launch is needed.
                import urllib.parse
                current_url = sb.get_current_url()
                lang_prefix = ""
                try:
                    parsed_url = urllib.parse.urlparse(current_url)
                    path_parts = parsed_url.path.strip("/").split("/")
                    if path_parts and len(path_parts[0]) == 2:
                        lang_prefix = f"/{path_parts[0]}"
                except Exception:
                    pass

                dashboard_html = sb.get_page_source()
                activity_url = f"https://www.marriott.com{lang_prefix}/loyalty/myAccount/activity.mi"
                sb.open(activity_url)
                sb.sleep(6)
                self._wait_for_earned_rewards(sb)

                activity_html = sb.get_page_source()
                balance, status = self._extract_from_datalayer(activity_html)
                if balance is None:
                    points_selector = ".m-account-points, [data-testid='member-points'], [data-testid*='points-balance'], .points-value, .t-subtitle-xl"
                    try:
                        sb.wait_for_element_visible(points_selector, timeout=10)
                        clean_points = "".join(filter(str.isdigit, sb.get_text(points_selector)))
                        if clean_points:
                            balance = int(clean_points)
                    except Exception:
                        pass
                    try:
                        status_text = sb.get_text(".m-account-status, [data-testid='member-status'], .t-label-s")
                        status = status_text.strip()
                    except Exception:
                        pass

                if balance is None:
                    with open("marriott_activity_dump.html", "w", encoding="utf-8") as f:
                        f.write(sb.get_page_source())
                    raise PluginError("Logged in successfully, but could not find points on activity page. Page source saved to marriott_activity_dump.html.")

                result = {"balance": balance, "status": "Unknown", "expiration_date": None, "certificates": []}
                expiration_date = self._extract_expiration_date(
                    activity_html, fallback_html=dashboard_html
                )
                if expiration_date is not None:
                    result["expiration_date"] = expiration_date
                try:
                    result["certificates"] = self._parse_free_night_awards(activity_html)
                except Exception:
                    pass
                if status:
                    result["status"] = status
                return result
            except Exception as e:
                raise PluginError(f"Interactive login timed out or failed: {e}")
