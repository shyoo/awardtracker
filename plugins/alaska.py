from typing import Dict, Any, Optional, Tuple
from datetime import datetime
from .base import ProviderPlugin, PluginError, InteractionRequiredError, get_sb_kwargs
from .parsing import extract_latest_activity_date, html_to_visible_text
from .session import get_consistent_user_agent, load_cookies_from_json, save_cookies_to_json
from seleniumbase import SB
from bs4 import BeautifulSoup
import re
import time

class AlaskaAirlinesPlugin(ProviderPlugin):
    overview_url = "https://www.alaskaair.com/atmosrewards/account/overview/"
    activity_url = "https://www.alaskaair.com/atmosrewards/account/activity"

    _ALASKA_QUALIFYING_ACTIVITY_RE = re.compile(
        r'(?:'
        r'^\s*[+-]\s*\d[\d,]*(?:\s*(?:points?|pts|miles?))?\s*$|'
        r'[+-]\s*[\d,]+\s*(?:points?|pts|miles?)\b|'
        r'\+\s*\d[\d,]*\b|'
        r'(?<!total\s)\b[\d,]+\s*(?:points?|pts|miles?)\b(?!\s*total\b)|'
        r'\b(?:points?|pts|miles?)\s*(?:earned|redeemed|used|added|credited|posted|activity|bonus|award|transfer|transferred|purchased|bought|shared|gifted)\b|'
        r'\b(?:base|bonus|status|redeemable|award|elite|qualifying)\s+(?:points?|miles?)\b|'
        r'\b(?:flight|flights|airlines?|airways|alaska|hawaiian|hawaiianmiles|atmos|mileage\s+plan|oneworld|'
        r'partner|partners|visa|mastercard|bank\s+of\s+america|bofa|bilt|lyft|dining|shopping|'
        r'car\s+rental|hotel|hotels|cruise|credit\s+card|card\s+spend|transfer|transferred|'
        r'bonus|earn|earned|redeem|redeemed|redeemable|redemption|award|posted|credited|adjustment|'
        r'mileage|segments?|cabin|nonstop|upgrade|summit|ascent)\b|'
        r'(?-i:\b[A-Z]{3}\s*→\s*[A-Z]{3}\b)|'
        r'(?-i:\b(?:AS|HA)\s+\d{1,4}\b)'
        r')',
        re.IGNORECASE | re.MULTILINE,
    )

    _EMPTY_ACTIVITY_RE = re.compile(
        r'\b(?:'
        r'no\s+(?:points?\s+|recent\s+|account\s+)?activit(?:y|ies)|'
        r'don[\'\u2019]t\s+have\s+any\s+(?:points?\s+)?activit(?:y|ies)|'
        r'no\s+transactions?\b|'
        r'nothing\s+to\s+show'
        r')\b',
        re.IGNORECASE,
    )

    @property
    def name(self) -> str:
        return "Alaska Airlines"

    @property
    def plugin_id(self) -> str:
        return "alaska"

    @property
    def homepage_url(self) -> str:
        return "https://www.alaskaair.com/mileageplan"

    @property
    def logo_domain(self) -> str:
        return "alaskaair.com"

    @property
    def default_cpp(self) -> float:
        return 1.4

    def calculate_expiration(self, balance: int, status: str, last_activity_date: datetime, has_exemption: bool = False) -> datetime:
        from .base import add_months
        return add_months(last_activity_date, 24)

    def get_expiration_policy_description(self, status: str = None) -> str:
        return "Accounts are locked after 24 months of inactivity. Balance is preserved, but account reactivation is required."

    def is_auth_url(self, url: str) -> bool:
        url_lower = url.lower()
        auth_keywords = [
            "login", "auth0", "mfa", "verify", "verification", 
            "otp", "authenticate", "authorize", "challenge", "security"
        ]
        return any(keyword in url_lower for keyword in auth_keywords)

    def is_mfa_challenge(self, sb, url: str) -> bool:
        url_lower = url.lower()
        if "enrollment" in url_lower:
            return False
        if "challenge" in url_lower or "mfa" in url_lower:
            return True
        try:
            if sb.is_element_visible("#mfa-challenge-title") or sb.is_element_visible("h1:contains('Confirm')") or sb.is_element_visible("input[name='code']"):
                return True
        except Exception:
            pass
        return False

    def get_consistent_user_agent(self) -> str:
        return get_consistent_user_agent()

    def save_cookies_to_json(self, sb, profile_dir: str) -> None:
        save_cookies_to_json(sb, profile_dir, "alaska_cookies.json")

    def load_cookies_from_json(self, sb, profile_dir: str) -> None:
        load_cookies_from_json(sb, profile_dir, "alaska_cookies.json", robots_domains=('auth0',))

    def _extract_balance_status(self, html: str) -> Tuple[Optional[int], str]:
        """Parses Mileage Plan points balance and tier status from dashboard HTML."""
        soup = BeautifulSoup(html, "html.parser")

        balance = None
        status = "Member"

        # 1. Search by points-value class (direct and robust on modern dashboard)
        points_val_el = soup.find(class_=re.compile(r"points-value"))
        if points_val_el:
            text_val = points_val_el.text.strip().replace(",", "")
            if text_val.isdigit():
                balance = int(text_val)
                print(f"Found balance via points-value class: {balance}")

        # 2. Look for "Available Points" or "Available Miles" (legacy/alternative layouts)
        if balance is None:
            avail_texts = soup.find_all(string=re.compile(r"Available Points|Available Miles|Total Miles", re.I))
            for at in avail_texts:
                parent = at.parent
                if not parent:
                    continue

                # Check sibling elements in parent container
                parent_container = parent.parent
                if parent_container:
                    sibling_val = parent_container.find(class_=re.compile(r"points-value|display-sm|display-xs"))
                    if sibling_val:
                        text_val = sibling_val.text.strip().replace(",", "")
                        if text_val.isdigit():
                            balance = int(text_val)
                            break

                parent_text = parent.text.strip()
                grandparent_text = parent_container.text.strip() if parent_container else ""

                matches = re.findall(r"([\d,]+)\s*Available", parent_text, re.I)
                if not matches:
                    matches = re.findall(r"([\d,]+)\s*Available", grandparent_text, re.I)
                if not matches:
                    matches = re.findall(r"([\d,]+)", parent_text)
                if not matches:
                    matches = re.findall(r"([\d,]+)", grandparent_text)

                for m in matches:
                    clean_m = m.replace(",", "")
                    if clean_m.isdigit():
                        balance = int(clean_m)
                        break
                if balance is not None:
                    break

        # 3. Look for specific class 'display-xs' as fallback
        if balance is None:
            spans = soup.find_all(class_="display-xs")
            for span in spans:
                text_val = span.text.strip().replace(",", "")
                if text_val.isdigit() and len(text_val) < 8:
                    balance = int(text_val)
                    break

        # Check tier status. Alaska rebranded Mileage Plan's MVP tiers to Atmos
        # Rewards (Atmos Silver/Gold/Platinum/Titanium -- see
        # https://www.alaskaair.com/atmosrewards/content/faq/status), but legacy
        # "MVP Gold 75K/100K" wording can still appear for grandfathered members,
        # so both naming schemes are recognized. A bare "Gold"/"Platinum"/etc.
        # mention (no "MVP" prefix) is treated as the current Atmos branding,
        # since that's what the live dashboard shows going forward.
        tier_rank = {
            "Member": 0, "Atmos Member": 1, "MVP": 2, "Atmos Silver": 3,
            "MVP Gold": 4, "Atmos Gold": 4, "MVP Gold 75K": 5, "Atmos Platinum": 5,
            "MVP Gold 100K": 6, "Atmos Titanium": 6,
        }
        tier_texts = soup.find_all(string=re.compile(r"MVP|Atmos", re.I))
        for t in tier_texts:
            t_str = t.strip()
            if len(t_str) >= 50:
                continue

            candidate = None
            if "100K" in t_str:
                candidate = "MVP Gold 100K"
            elif "75K" in t_str:
                candidate = "MVP Gold 75K"
            elif "Titanium" in t_str:
                candidate = "Atmos Titanium"
            elif "Platinum" in t_str:
                candidate = "Atmos Platinum"
            elif "MVP Gold" in t_str:
                candidate = "MVP Gold"
            elif "Gold" in t_str:
                candidate = "Atmos Gold"
            elif "Silver" in t_str:
                candidate = "Atmos Silver"
            elif "MVP" in t_str:
                candidate = "MVP"
            elif "Atmos" in t_str or "ATMOS REWARDS MEMBER" in t_str.upper():
                candidate = "Atmos Member"

            if candidate and tier_rank.get(candidate, -1) > tier_rank.get(status, -1):
                status = candidate

        return balance, status

    def _save_debug_snapshot(self, sb, action_name: str) -> None:
        """Capture a debug snapshot of the hydrated page when debug mode is enabled."""
        try:
            from core import debug_logger
            debug_logger.save_snapshot(sb, action_name)
        except Exception:
            pass

    def _log_debug(self, message: str) -> None:
        try:
            from core import debug_logger
            debug_logger.log_action(message)
        except Exception:
            pass

    def _extract_last_activity_date(self, html: str, today: Optional[datetime] = None) -> Optional[datetime]:
        """Extract the most recent qualifying activity date from Atmos Rewards activity HTML."""
        return extract_latest_activity_date(
            html,
            today=today,
            qualifying_re=self._ALASKA_QUALIFYING_ACTIVITY_RE,
        )

    def _extract_shadow_dom_html(self, sb) -> str:
        """Serialize rendered DOM including open Shadow DOM (e.g. Auro web components).

        Expands ``<slot>`` nodes via ``assignedNodes({flatten: true})``, skips
        page chrome / form controls, and omits ``href``/``src`` attributes so
        booking URLs can never pollute activity-date parsing.
        """
        script = """
        return (function() {
            var SKIP_TAGS = {
                script: 1, style: 1, noscript: 1, template: 1, head: 1, svg: 1,
                header: 1, nav: 1, footer: 1, select: 1, option: 1, input: 1
            };
            var SKIP_CUSTOM_RE = /(select|combobox|menu|dropdown|datepicker|header|footer|nav|dialog|modal|drawer)/;
            var KEEP_ATTRS = ['id', 'class', 'data-testid', 'data-component-name', 'role', 'aria-label'];
            function esc(s) {
                return String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
            }
            function escAttr(s) {
                return esc(s).replace(/"/g, '&quot;');
            }
            function walk(node) {
                if (!node) return '';
                if (node.nodeType === 3) return esc(node.nodeValue || '');
                if (node.nodeType !== 1) return '';
                var tag = (node.tagName || '').toLowerCase();
                if (SKIP_TAGS[tag]) return '';
                var isCustom = tag.indexOf('-') !== -1;
                if (isCustom && SKIP_CUSTOM_RE.test(tag)) return '';
                if (tag === 'slot' && typeof node.assignedNodes === 'function') {
                    var assigned = node.assignedNodes({flatten: true});
                    if (assigned && assigned.length) {
                        var slotOut = '';
                        for (var s = 0; s < assigned.length; s++) {
                            slotOut += walk(assigned[s]);
                        }
                        return slotOut;
                    }
                }
                var outTag = isCustom ? 'div' : tag;
                var attrs = '';
                var hasComponentName = false;
                for (var a = 0; a < KEEP_ATTRS.length; a++) {
                    var attrName = KEEP_ATTRS[a];
                    var val = node.getAttribute && node.getAttribute(attrName);
                    if (val) {
                        if (attrName === 'data-component-name') hasComponentName = true;
                        attrs += ' ' + attrName + '="' + escAttr(val) + '"';
                    }
                }
                if (isCustom && !hasComponentName) {
                    attrs += ' data-component-name="' + escAttr(tag) + '"';
                }
                var inner = '';
                if (node.shadowRoot) {
                    var sChildren = node.shadowRoot.childNodes;
                    for (var i = 0; i < sChildren.length; i++) {
                        inner += walk(sChildren[i]);
                    }
                } else {
                    var children = node.childNodes;
                    for (var j = 0; j < children.length; j++) {
                        inner += walk(children[j]);
                    }
                }
                return '<' + outTag + attrs + '>' + inner + '</' + outTag + '>';
            }
            var root = document.querySelector('main') || document.body;
            return root ? walk(root) : '';
        })();
        """
        try:
            res = sb.execute_script(script)
            return res if isinstance(res, str) else ""
        except Exception:
            return ""

    def _select_24_month_window(self, sb) -> bool:
        """Expand the activity timeframe selector to 'Last 24 months' if needed."""
        open_or_select_script = """
        return (function() {
            var ALL = [];
            function collect(root) {
                if (!root || !root.querySelectorAll) return;
                var els = root.querySelectorAll('*');
                for (var i = 0; i < els.length; i++) {
                    var el = els[i];
                    ALL.push(el);
                    if (el.shadowRoot) collect(el.shadowRoot);
                }
            }
            collect(document);

            var TARGET_RE = /\\b24\\s*months?\\b/i;
            var SHORT_WINDOW_RE = /^(?:(?:last|past)\\s+(?:30|60|90)\\s+days?|(?:last|past)\\s+(?:3|6|12)\\s+months?|this\\s+year|year\\s+to\\s+date)$/i;
            var OPTION_ROLES = {option: 1, menuitem: 1, menuitemradio: 1, menuitemcheckbox: 1};

            function normText(el) {
                return (el && (el.innerText || el.textContent) || '').replace(/\\s+/g, ' ').trim();
            }
            function isVisible(el) {
                if (!el || el.hidden) return false;
                if (typeof window !== 'undefined' && typeof window.getComputedStyle === 'function') {
                    var st = window.getComputedStyle(el);
                    if (st && (st.display === 'none' || st.visibility === 'hidden')) return false;
                }
                if (typeof el.getClientRects === 'function' && el.getClientRects().length === 0) return false;
                return true;
            }
            function inMenuContainer(el) {
                return !!(el && typeof el.closest === 'function' && el.closest('[role="menu"], [role="listbox"]'));
            }
            function clickTrigger(el) {
                if (!el) return false;
                try { if (typeof el.focus === 'function') el.focus(); } catch (e) {}
                var beforeExpanded = el.getAttribute && el.getAttribute('aria-expanded');
                if (typeof el.click === 'function') {
                    el.click();
                }
                if (beforeExpanded === 'false' && el.getAttribute && el.getAttribute('aria-expanded') === 'false') {
                    try {
                        if (typeof PointerEvent === 'function') {
                            el.dispatchEvent(new PointerEvent('pointerdown', {bubbles: true, cancelable: true, button: 0}));
                        }
                        if (typeof MouseEvent === 'function') {
                            el.dispatchEvent(new MouseEvent('mousedown', {bubbles: true, cancelable: true, button: 0}));
                            el.dispatchEvent(new MouseEvent('mouseup', {bubbles: true, cancelable: true, button: 0}));
                        }
                    } catch (e) {}
                }
                return true;
            }

            // 1. Native <select>
            for (var i = 0; i < ALL.length; i++) {
                var el = ALL[i];
                if ((el.tagName || '').toLowerCase() !== 'select' || !el.options) continue;
                for (var j = 0; j < el.options.length; j++) {
                    var opt = el.options[j];
                    if (TARGET_RE.test(opt.text || '') || TARGET_RE.test(opt.value || '')) {
                        if (opt.selected) return 'already_selected';
                        el.value = opt.value;
                        el.dispatchEvent(new Event('input', {bubbles: true, composed: true}));
                        el.dispatchEvent(new Event('change', {bubbles: true, composed: true}));
                        return 'selected';
                    }
                }
            }

            // 2. Explicit Atmos Rewards / ARIA timeframe menu trigger
            //    (e.g. <button class="pa-time-menu__trigger" aria-haspopup="menu" data-testid="time-menu">Last 3 months</button>)
            for (var k = 0; k < ALL.length; k++) {
                var node = ALL[k];
                var tag = (node.tagName || '').toLowerCase();
                if (tag === 'auro-select') continue;
                var testId = (node.getAttribute && (node.getAttribute('data-testid') || '')).toLowerCase();
                var cls = (node.getAttribute && (node.getAttribute('class') || '')) || '';
                var hasPopup = node.getAttribute && node.getAttribute('aria-haspopup');
                var role = (node.getAttribute && (node.getAttribute('role') || '')).toLowerCase();
                var isDedicatedTimeMenu = testId === 'time-menu' || /time-menu__trigger/i.test(cls);
                var isAriaTrigger = !!(hasPopup || role === 'combobox');
                if (!isDedicatedTimeMenu && !isAriaTrigger) continue;

                var txt = normText(node);
                if (txt && txt.length <= 40 && TARGET_RE.test(txt)) {
                    return 'already_selected';
                }
                if (isDedicatedTimeMenu || (txt && txt.length <= 40 && SHORT_WINDOW_RE.test(txt))) {
                    if (clickTrigger(node)) return 'opened';
                }
            }

            // 3. Auro <auro-select> containing a 24-month option
            for (var m = 0; m < ALL.length; m++) {
                var sel = ALL[m];
                if ((sel.tagName || '').toLowerCase() !== 'auro-select') continue;
                var selText = (sel.textContent || '').replace(/\\s+/g, ' ');
                if (!TARGET_RE.test(selText)) continue;
                var trigger = (sel.shadowRoot && sel.shadowRoot.querySelector('button, [part="trigger"], [role="combobox"]')) || sel;
                var triggerText = trigger !== sel ? normText(trigger) : String(sel.value || '');
                if (triggerText && TARGET_RE.test(triggerText)) {
                    return 'already_selected';
                }
                if (clickTrigger(trigger)) return 'opened';
            }

            // 4. Fallback: visible button/role="button" showing a shorter time range
            //    (never match hidden menu items or option roles).
            var already24 = false;
            for (var n = 0; n < ALL.length; n++) {
                var btn = ALL[n];
                var bTag = (btn.tagName || '').toLowerCase();
                var bRole = (btn.getAttribute && (btn.getAttribute('role') || '')).toLowerCase();
                if (OPTION_ROLES[bRole] || inMenuContainer(btn)) continue;
                if (bTag !== 'button' && bRole !== 'button') continue;
                if (!isVisible(btn)) continue;
                var bTxt = normText(btn);
                if (!bTxt || bTxt.length > 40) continue;
                if (SHORT_WINDOW_RE.test(bTxt)) {
                    if (clickTrigger(btn)) return 'opened';
                } else if (TARGET_RE.test(bTxt)) {
                    already24 = true;
                }
            }
            return already24 ? 'already_selected' : 'not_found';
        })();
        """

        click_option_script = """
        return (function() {
            var TARGET_RE = /\\b24\\s*months?\\b/i;
            var OPTION_ROLES = {
                option: 1,
                menuitem: 1,
                menuitemradio: 1,
                menuitemcheckbox: 1
            };
            var ALL = [];
            function collect(root) {
                if (!root || !root.querySelectorAll) return;
                var els = root.querySelectorAll('*');
                for (var i = 0; i < els.length; i++) {
                    var el = els[i];
                    ALL.push(el);
                    if (el.shadowRoot) collect(el.shadowRoot);
                }
            }
            collect(document);

            function normText(el) {
                return (el && (el.innerText || el.textContent) || '').replace(/\\s+/g, ' ').trim();
            }
            function isVisible(el) {
                if (!el || el.hidden) return false;
                if (typeof window !== 'undefined' && typeof window.getComputedStyle === 'function') {
                    var st = window.getComputedStyle(el);
                    if (st && (st.display === 'none' || st.visibility === 'hidden')) return false;
                }
                if (typeof el.getClientRects === 'function' && el.getClientRects().length === 0) return false;
                return true;
            }
            function isTrigger(el) {
                if (!el || !el.getAttribute) return false;
                if (el.getAttribute('aria-haspopup')) return true;
                if ((el.getAttribute('data-testid') || '').toLowerCase() === 'time-menu') return true;
                if (/time-menu__trigger/i.test(el.getAttribute('class') || '')) return true;
                return false;
            }
            function matches24(el) {
                if (!el || isTrigger(el)) return false;
                var txt = normText(el);
                return !!(txt && txt.length <= 40 && TARGET_RE.test(txt));
            }
            function activate(el) {
                try { if (typeof el.focus === 'function') el.focus(); } catch (e) {}
                if (typeof el.click === 'function') {
                    el.click();
                    return true;
                }
                return false;
            }

            // Pass 1: semantic menu/listbox options (menuitemradio, menuitem, option, auro-menuoption)
            var fallbackSemantic = null;
            for (var i = 0; i < ALL.length; i++) {
                var el = ALL[i];
                var tag = (el.tagName || '').toLowerCase();
                var role = (el.getAttribute && (el.getAttribute('role') || '')).toLowerCase();
                if (tag !== 'auro-menuoption' && !OPTION_ROLES[role]) continue;
                if (!matches24(el)) continue;
                if (isVisible(el)) {
                    if (activate(el)) return true;
                } else if (!fallbackSemantic) {
                    fallbackSemantic = el;
                }
            }
            if (fallbackSemantic && activate(fallbackSemantic)) return true;

            // Pass 2: visible clickable controls (button, li, a, label)
            for (var j = 0; j < ALL.length; j++) {
                var ctrl = ALL[j];
                var cTag = (ctrl.tagName || '').toLowerCase();
                if (cTag !== 'button' && cTag !== 'li' && cTag !== 'a' && cTag !== 'label') continue;
                if (!isVisible(ctrl) || !matches24(ctrl)) continue;
                if (activate(ctrl)) return true;
            }

            // Pass 3: visible leaf/compact items inside an open menu or listbox container
            for (var k = 0; k < ALL.length; k++) {
                var item = ALL[k];
                var iTag = (item.tagName || '').toLowerCase();
                if (iTag !== 'div' && iTag !== 'span' && iTag !== 'p') continue;
                if (!(typeof item.closest === 'function' && item.closest('[role="menu"], [role="listbox"], [class*="time-menu"]'))) continue;
                if (!isVisible(item) || !matches24(item)) continue;
                if (activate(item)) return true;
            }
            return false;
        })();
        """
        try:
            status = sb.execute_script(open_or_select_script)
            self._log_debug(f"Alaska timeframe selector open/select result: {status!r}")
            if not isinstance(status, str):
                return False
            if status == "selected":
                return True
            if status == "opened":
                sb.sleep(1)
                clicked = sb.execute_script(click_option_script)
                self._log_debug(f"Alaska timeframe selector 24-month click result: {clicked!r}")
                return clicked is True
            return False
        except Exception:
            return False

    def _fetch_last_activity_date(self, sb, overview_html: str = "") -> Optional[datetime]:
        """Navigate to Atmos Rewards points activity and extract the latest activity date."""
        try:
            sb.open(self.activity_url)
            saw_html = False
            redirected_to_auth = False

            for _ in range(5):
                sb.sleep(2)
                current_url = sb.get_current_url()
                if isinstance(current_url, str) and (
                    self.is_auth_url(current_url) or self.is_mfa_challenge(sb, current_url)
                ):
                    redirected_to_auth = True
                    break

                activity_html = sb.get_page_source()
                if not isinstance(activity_html, str) or not activity_html.strip():
                    break
                saw_html = True

                last_activity = self._extract_last_activity_date(activity_html)
                if last_activity:
                    self._save_debug_snapshot(sb, "alaska_activity_loaded")
                    self._log_debug(f"Alaska last activity date found on initial load: {last_activity.strftime('%Y-%m-%d')}")
                    return last_activity

                shadow_html = self._extract_shadow_dom_html(sb)
                if shadow_html:
                    last_activity = self._extract_last_activity_date(shadow_html)
                    if last_activity:
                        self._save_debug_snapshot(sb, "alaska_activity_loaded")
                        self._log_debug(f"Alaska last activity date found via Shadow DOM: {last_activity.strftime('%Y-%m-%d')}")
                        return last_activity

                visible_text = html_to_visible_text(shadow_html or activity_html)
                if self._EMPTY_ACTIVITY_RE.search(visible_text):
                    break

            if not redirected_to_auth and saw_html:
                self._save_debug_snapshot(sb, "alaska_activity_initial")
                if self._select_24_month_window(sb):
                    for attempt in range(5):
                        sb.sleep(2)
                        activity_html = sb.get_page_source()
                        if isinstance(activity_html, str) and activity_html.strip():
                            last_activity = self._extract_last_activity_date(activity_html)
                            if last_activity:
                                self._save_debug_snapshot(sb, "alaska_activity_24m")
                                self._log_debug(f"Alaska last activity date found after 24-month filter: {last_activity.strftime('%Y-%m-%d')}")
                                return last_activity
                        shadow_html = self._extract_shadow_dom_html(sb)
                        if shadow_html:
                            last_activity = self._extract_last_activity_date(shadow_html)
                            if last_activity:
                                self._save_debug_snapshot(sb, "alaska_activity_24m")
                                self._log_debug(f"Alaska last activity date found via Shadow DOM after 24-month filter: {last_activity.strftime('%Y-%m-%d')}")
                                return last_activity
                        visible_text = html_to_visible_text(
                            shadow_html or (activity_html if isinstance(activity_html, str) else "")
                        )
                        if attempt >= 2 and self._EMPTY_ACTIVITY_RE.search(visible_text):
                            break
                    self._save_debug_snapshot(sb, "alaska_activity_24m")

            if overview_html:
                return self._extract_last_activity_date(overview_html)
        except Exception as e:
            print(f"Alaska activity date extraction failed (non-fatal): {e}")
        return None

    def fetch_data(self, username: str, password: str, profile_dir: str = None) -> Dict[str, Any]:
        try:
            agent = self.get_consistent_user_agent()
            with SB(**get_sb_kwargs(uc=True, headless=False, user_data_dir=profile_dir, agent=agent)) as sb:
                # Open homepage first so we can inject cookies into the domain context
                sb.open("https://www.alaskaair.com/")
                sb.sleep(2)
                
                if profile_dir:
                    try:
                        self.load_cookies_from_json(sb, profile_dir)
                    except Exception:
                        pass
                
                # Open Alaska dashboard
                sb.open(self.overview_url)
                sb.sleep(5)
                
                current_url = sb.get_current_url().lower()
                if "login" in current_url or "auth0" in current_url:
                    try:
                        print("Alaska Auth0 login page detected. Attempting auto-login...")
                        sb.wait_for_element_visible("input#username", timeout=15)
                        
                        sb.click("input#username")
                        sb.type("input#username", username)
                        sb.sleep(1)
                        
                        sb.click("input#password")
                        sb.type("input#password", password)
                        sb.sleep(1)
                        
                        submit_btn = None
                        for selector in ["button[type='submit']", "button[name='action']"]:
                            if sb.is_element_visible(selector):
                                submit_btn = selector
                                break
                        
                        if submit_btn:
                            print(f"Clicking submit button: {submit_btn}")
                            sb.click(submit_btn)
                            sb.sleep(7)
                        else:
                            print("Submit button not found. Pressing enter on password field...")
                            sb.press_keys("input#password", "\n")
                            sb.sleep(7)
                            
                        current_url = sb.get_current_url().lower()
                        if self.is_mfa_challenge(sb, current_url):
                            raise InteractionRequiredError("Alaska Airlines session expired or login required. Please use Interactive Login.")
                            
                        # Handle potential MFA Setup/Reminder skip prompt
                        if not self.is_mfa_challenge(sb, current_url):
                            for selector in [
                                "button:contains('Not now')", 
                                "a:contains('Not now')", 
                                "button:contains('Skip')", 
                                "a:contains('Skip')", 
                                "button:contains('Skip for now')", 
                                "a:contains('Skip for now')", 
                                "button:contains('No, thanks')",
                                "a:contains('No, thanks')",
                                "button:contains('Remind me later')",
                                "a:contains('Remind me later')"
                            ]:
                                if sb.is_element_visible(selector):
                                    print(f"MFA prompt detected. Skipping via: {selector}")
                                    sb.click(selector)
                                    sb.sleep(5)
                                    break
                            
                        current_url = sb.get_current_url().lower()
                    except InteractionRequiredError:
                        raise
                    except Exception as login_err:
                        print(f"Auto-login attempt failed: {login_err}")
                        login_err_lower = str(login_err).lower()
                        if any(x in login_err_lower for x in ["no such window", "invalid session id", "disconnected", "chrome was closed", "connection refused", "connection reset", "failed to establish a new connection", "max retries exceeded", "urllib3"]):
                            raise InteractionRequiredError("Browser window was closed or disconnected during sync. Please use Interactive Login.")
                        try:
                            current_url = sb.get_current_url().lower()
                        except Exception:
                            pass
                
                if self.is_auth_url(current_url) or self.is_mfa_challenge(sb, current_url):
                    raise InteractionRequiredError("Alaska Airlines session expired or login required. Please use Interactive Login.")
                
                # Check for dashboard load
                for _ in range(15):
                    try:
                        current_url = sb.get_current_url().lower()
                        if self.is_auth_url(current_url) or self.is_mfa_challenge(sb, current_url):
                            raise InteractionRequiredError("Alaska Airlines session expired or login required. Please use Interactive Login.")
                            
                        if (sb.is_element_visible("div:contains('Available')") or 
                            sb.is_element_visible("div.display-xs") or 
                            sb.is_element_visible(".points-value") or 
                            sb.is_element_visible("div.points-value") or 
                            sb.is_element_visible("div.points-label")):
                            break
                        sb.sleep(2)
                    except InteractionRequiredError:
                        raise
                    except Exception as loop_err:
                        loop_err_lower = str(loop_err).lower()
                        if any(x in loop_err_lower for x in ["no such window", "invalid session id", "disconnected", "chrome was closed", "connection refused", "connection reset", "failed to establish a new connection", "max retries exceeded", "urllib3"]):
                            raise InteractionRequiredError("Browser window was closed or disconnected during sync. Please use Interactive Login.")
                        raise loop_err
                    
                sb.sleep(2)
                html = sb.get_page_source()
                balance, status = self._extract_balance_status(html)

                if balance is None:
                    raise PluginError("Could not find balance on the Alaska Airlines dashboard.")
                
                if profile_dir:
                    try:
                        self.save_cookies_to_json(sb, profile_dir)
                    except Exception:
                        pass

                last_activity = self._fetch_last_activity_date(sb, overview_html=html)
                result: Dict[str, Any] = {
                    "balance": balance,
                    "status": status,
                    "expiration_date": None,
                }
                if last_activity:
                    result["last_activity_date"] = last_activity
                return result
        except InteractionRequiredError:
            raise
        except Exception as e:
            err_lower = str(e).lower()
            if any(x in err_lower for x in ["no such window", "invalid session id", "disconnected", "chrome was closed", "connection refused", "connection reset", "failed to establish a new connection", "max retries exceeded", "urllib3"]):
                raise InteractionRequiredError("Browser window was closed or disconnected during sync. Please use Interactive Login.")
            raise PluginError(f"Alaska Airlines scraping failed: {e}")


    def interactive_login(self, username: str, password: str, profile_dir: str = None) -> Optional[Dict[str, Any]]:
        try:
            agent = self.get_consistent_user_agent()
            with SB(**get_sb_kwargs(uc=True, headless=False, user_data_dir=profile_dir, agent=agent)) as sb:
                # Open homepage first to inject any existing cookies
                sb.open("https://www.alaskaair.com/")
                sb.sleep(2)
                
                if profile_dir:
                    try:
                        self.load_cookies_from_json(sb, profile_dir)
                    except Exception:
                        pass
                
                sb.open(self.overview_url)
                sb.sleep(5)
                
                try:
                    sb.wait_for_element_visible("input#username", timeout=15)
                    
                    sb.click("input#username")
                    sb.type("input#username", username)
                    sb.sleep(1)
                    
                    sb.click("input#password")
                    sb.type("input#password", password)
                    sb.sleep(1)
                except Exception as e:
                    print(f"Error pre-filling Alaska Auth0 credentials: {e}")
                    
                print("Please log in manually if needed. Waiting for the dashboard URL...")
                success = False
                try:
                    for _ in range(60):  # Wait up to 5 minutes
                        current_url = sb.get_current_url()
                        # Help the user by auto-clicking any "Not now" or "Skip" MFA buttons
                        if not self.is_mfa_challenge(sb, current_url):
                            for selector in [
                                "button:contains('Not now')",
                                "a:contains('Not now')",
                                "button:contains('Skip')",
                                "a:contains('Skip')",
                                "button:contains('Skip for now')",
                                "a:contains('Skip for now')",
                                "button:contains('No, thanks')",
                                "a:contains('No, thanks')",
                                "button:contains('Remind me later')",
                                "a:contains('Remind me later')"
                            ]:
                                if sb.is_element_visible(selector):
                                    print(f"Interactive: Auto-skipping MFA prompt: {selector}")
                                    sb.click(selector)
                                    sb.sleep(2)
                                    break

                        current_url = sb.get_current_url()
                        if "myaccount" in current_url.lower() or "mileage-plan" in current_url.lower() or "atmosrewards" in current_url.lower():
                            if not self.is_auth_url(current_url):
                                print(f"Detected dashboard URL: {current_url}")
                                sb.sleep(5) # allow page to load and save cookies
                                if profile_dir:
                                    try:
                                        self.save_cookies_to_json(sb, profile_dir)
                                    except Exception:
                                        pass
                                success = True
                                break
                        sb.sleep(5)
                except Exception as e:
                    print(f"Interactive login wait interrupted: {e}")

                if not success:
                    return None

                # Wait for balance-bearing elements to render, matching fetch_data()'s
                # dashboard-load polling -- a single fixed sleep isn't reliable on a
                # slower render of this React SPA.
                for _ in range(15):
                    if (sb.is_element_visible("div:contains('Available')") or
                        sb.is_element_visible("div.display-xs") or
                        sb.is_element_visible(".points-value") or
                        sb.is_element_visible("div.points-value") or
                        sb.is_element_visible("div.points-label")):
                        break
                    sb.sleep(2)

                html = sb.get_page_source()
                balance, status = self._extract_balance_status(html)
                if balance is None:
                    raise PluginError("Logged in successfully, but could not find balance on the Alaska Airlines dashboard.")

                last_activity = self._fetch_last_activity_date(sb, overview_html=html)
                result: Dict[str, Any] = {
                    "balance": balance,
                    "status": status,
                    "expiration_date": None,
                }
                if last_activity:
                    result["last_activity_date"] = last_activity
                return result
        except PluginError:
            raise
        except Exception as e:
            print(f"Interactive login error: {e}")
            return None
