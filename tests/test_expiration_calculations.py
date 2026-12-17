import importlib.util
import unittest
from datetime import date, datetime
import os
import sys

# Ensure project root is in the python path
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from services.expiration import calculate_expiration, get_program_rule_description, add_months

class TestExpirationCalculations(unittest.TestCase):
    def test_add_months_basic(self):
        # 1. Standard addition
        dt = datetime(2026, 1, 15, 12, 0, 0)
        self.assertEqual(add_months(dt, 3), datetime(2026, 4, 15, 12, 0, 0))

    def test_add_months_leap_year(self):
        # 2. Leap year handling: Feb 2024 has 29 days
        dt = datetime(2024, 1, 31)
        # Adding 1 month to Jan 31, 2024 should cap at Feb 29, 2024
        self.assertEqual(add_months(dt, 1), datetime(2024, 2, 29))

        # Adding 12 months to Feb 29, 2024 should cap at Feb 28, 2025 (non-leap)
        dt_leap = datetime(2024, 2, 29)
        self.assertEqual(add_months(dt_leap, 12), datetime(2025, 2, 28))

    def test_universal_exemption(self):
        # Universal exemption always forces None (Never Expires)
        dt = datetime(2026, 5, 20)
        for pid in ['american', 'alaska', 'marriott', 'hilton', 'hyatt', 'ihg', 'avianca', 'korean', 'delta', 'aircanada', 'eva', 'british', 'caesars', 'hertz', 'enterprise', 'national', 'wyndham', 'jetblue']:
            self.assertIsNone(calculate_expiration(pid, 1000, 'Member', dt, has_exemption=True))

    def test_aircanada_aeroplan_rules(self):
        # Standard Aeroplan expires in 18 months of inactivity
        dt = datetime(2026, 5, 20, 10, 30, 0)
        expected_standard = datetime(2027, 11, 20, 10, 30, 0)
        self.assertEqual(calculate_expiration('aircanada', 5000, 'Member', dt, has_exemption=False), expected_standard)

        # Aeroplan Elite status holders (25K, 50K, Super Elite, etc.) never expire
        self.assertIsNone(calculate_expiration('aircanada', 5000, 'Elite 25K', dt, has_exemption=False))
        self.assertIsNone(calculate_expiration('aircanada', 5000, 'Elite 50K', dt, has_exemption=False))
        self.assertIsNone(calculate_expiration('aircanada', 5000, 'Super Elite', dt, has_exemption=False))

    def test_lifetime_programs(self):
        # Delta, Southwest, United, and Virgin Atlantic never expire under any condition
        dt = datetime(2026, 5, 20)
        for pid in ['delta', 'southwest', 'united', 'virgin']:
            self.assertIsNone(calculate_expiration(pid, 5000, 'Gold', dt, has_exemption=False))

    def test_standard_inactivity_based(self):
        # American, Alaska, Marriott, Hilton, Hyatt expire after 24 months of inactivity
        dt = datetime(2026, 5, 20, 10, 30, 0)
        expected = datetime(2028, 5, 20, 10, 30, 0)
        for pid in ['american', 'alaska', 'marriott', 'hilton', 'hyatt']:
            self.assertEqual(calculate_expiration(pid, 5000, 'Member', dt, has_exemption=False), expected)

    def test_ihg_elite_rules(self):
        # Standard IHG expires in 12 months
        dt = datetime(2026, 5, 20)
        expected_standard = datetime(2027, 5, 20)
        self.assertEqual(calculate_expiration('ihg', 1000, 'Club Member', dt, has_exemption=False), expected_standard)

        # IHG Elite (Silver, Gold, Platinum, Diamond) never expires
        self.assertIsNone(calculate_expiration('ihg', 1000, 'Silver Elite', dt, has_exemption=False))
        self.assertIsNone(calculate_expiration('ihg', 1000, 'Gold Elite', dt, has_exemption=False))
        self.assertIsNone(calculate_expiration('ihg', 1000, 'Platinum Elite', dt, has_exemption=False))
        self.assertIsNone(calculate_expiration('ihg', 1000, 'Diamond Elite', dt, has_exemption=False))

    def test_avianca_elite_rules(self):
        # Standard Avianca expires in 12 months
        dt = datetime(2026, 5, 20)
        expected_standard = datetime(2027, 5, 20)
        self.assertEqual(calculate_expiration('avianca', 2000, 'Clásico', dt, has_exemption=False), expected_standard)

        # Avianca Elite (Elite, Silver, Gold, Diamond, Red) has 24 months
        expected_elite = datetime(2028, 5, 20)
        self.assertEqual(calculate_expiration('avianca', 2000, 'Gold', dt, has_exemption=False), expected_elite)
        self.assertEqual(calculate_expiration('avianca', 2000, 'Silver', dt, has_exemption=False), expected_elite)
        self.assertEqual(calculate_expiration('avianca', 2000, 'Diamond', dt, has_exemption=False), expected_elite)
        self.assertEqual(calculate_expiration('avianca', 2000, 'Red Plus', dt, has_exemption=False), expected_elite)

    def test_korean_air_rules(self):
        # Korean Air is calculated strictly on validity page during scraping, calculate_expiration acts as a pass-through
        dt = datetime(2036, 12, 31)
        self.assertEqual(calculate_expiration('korean', 5000, 'SKYPASS Member', dt, has_exemption=False), dt)

    def test_eva_air_rules(self):
        # EVA Air is calculated strictly on page during scraping, calculate_expiration acts as a pass-through
        dt = datetime(2029, 5, 31)
        self.assertEqual(calculate_expiration('eva', 5000, 'Green', dt, has_exemption=False), dt)

    def test_british_airways_rules(self):
        # British Airways expires in 36 months of inactivity
        dt = datetime(2026, 5, 20, 10, 30, 0)
        expected = datetime(2029, 5, 20, 10, 30, 0)
        self.assertEqual(calculate_expiration('british', 5000, 'Member', dt, has_exemption=False), expected)

    def test_caesars_rewards_rules(self):
        # Caesars Rewards expiration calculation is not supported (returns None)
        dt = datetime(2026, 5, 20, 10, 30, 0)
        self.assertIsNone(calculate_expiration('caesars', 5000, 'Gold', dt, has_exemption=False))

    def test_hertz_gold_plus_rules(self):
        # Hertz expiration calculation is not supported (returns None)
        dt = datetime(2026, 5, 20, 10, 30, 0)
        self.assertIsNone(calculate_expiration('hertz', 5000, 'Gold', dt, has_exemption=False))

    def test_enterprise_plus_rules(self):
        # Enterprise expiration calculation is not supported (returns None)
        dt = datetime(2026, 5, 20, 10, 30, 0)
        self.assertIsNone(calculate_expiration('enterprise', 5000, 'Plus', dt, has_exemption=False))

    def test_national_emerald_rules(self):
        # National expiration calculation is not supported (returns None)
        dt = datetime(2026, 5, 20, 10, 30, 0)
        self.assertIsNone(calculate_expiration('national', 5000, 'Emerald Club', dt, has_exemption=False))

    def test_wyndham_rewards_rules(self):
        # Wyndham expiration calculation: 18 months of account inactivity
        dt = datetime(2026, 5, 20, 10, 30, 0)
        expected = datetime(2027, 11, 20, 10, 30, 0)
        self.assertEqual(calculate_expiration('wyndham', 5000, 'BLUE', dt, has_exemption=False), expected)

    def test_jetblue_rules(self):
        # JetBlue TrueBlue points never expire
        dt = datetime(2026, 5, 20, 10, 30, 0)
        self.assertIsNone(calculate_expiration('jetblue', 5000, 'TrueBlue', dt, has_exemption=False))

    def test_program_descriptions(self):
        # Descriptions must provide policy detail for tooltips
        self.assertTrue("never expire" in get_program_rule_description('delta').lower())
        self.assertTrue("24 months" in get_program_rule_description('american').lower())
        self.assertTrue("credit card" in get_program_rule_description('american').lower())
        self.assertTrue("korean air" in get_program_rule_description('korean').lower() or "december 31" in get_program_rule_description('korean').lower())
        self.assertTrue("infinity mileagelands" in get_program_rule_description('eva').lower() or "36 months" in get_program_rule_description('eva').lower())
        self.assertTrue("36 months" in get_program_rule_description('british').lower())
        self.assertTrue("6 months" in get_program_rule_description('caesars').lower())
        self.assertTrue("12 months" in get_program_rule_description('hertz').lower())
        self.assertTrue("36 months" in get_program_rule_description('enterprise').lower())
        self.assertTrue("december 31st" in get_program_rule_description('national').lower() or "free days" in get_program_rule_description('national').lower())
        self.assertTrue("4 years" in get_program_rule_description('wyndham').lower() or "18 consecutive months" in get_program_rule_description('wyndham').lower())
        self.assertTrue("never expire" in get_program_rule_description('jetblue').lower())


class TestMarriottExpirationParsing(unittest.TestCase):
    """
    Tests for Marriott expiration date extraction (Issue #84):
    1. Explicit expiration notices (e.g. "Expires Jun 2028", "Expires Jun 24, 2028",
       Korean "만료" text) take priority over inferred activity dates.
    2. Fallback activity-date inference scopes to qualifying activity records and
       ignores scripts, HTML attributes/URLs (like "Book Again" links), and
       non-activity metadata (like "Member Since").
    """

    def _get_plugin(self):
        import sys, os
        sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        from plugins.marriott import MarriottPlugin
        return MarriottPlugin()

    def test_explicit_english_expiration_notice(self):
        """Explicit English expiry sentence takes priority over activity dates."""
        plugin = self._get_plugin()
        html = """
        <html><body>
          <p>Your Marriott Bonvoy points are set to expire on January 15, 2027.</p>
          <p>Last stay: 2025-01-14</p>
          <p>Bonus points earned: 2025-06-01</p>
        </body></html>
        """
        result = plugin._extract_expiration_date(html)
        self.assertEqual(result, datetime(2027, 1, 15))

    def test_explicit_english_iso_expiration(self):
        """Explicit English ISO expiry takes priority over past activity date."""
        plugin = self._get_plugin()
        html = """
        <html><body>
          <p>Your points will expire on 2029-08-20.</p>
          <p>Stay recorded: 2024-08-19</p>
        </body></html>
        """
        result = plugin._extract_expiration_date(html)
        self.assertEqual(result, datetime(2029, 8, 20))

    def test_explicit_korean_expiration_notice(self):
        """Explicit Korean 만료 notice takes priority over activity dates."""
        plugin = self._get_plugin()
        html = """
        <html><body>
          <p>포인트는 2027년 3월 10일에 만료됩니다.</p>
          <p>최근 숙박: 2025-03-09</p>
        </body></html>
        """
        result = plugin._extract_expiration_date(html)
        self.assertEqual(result, datetime(2027, 3, 10))

    def test_explicit_marriott_ui_library_expires_month_year(self):
        """Exact Marriott DOM snippet from Issue #84: 'Expires Jun 2028' next to points."""
        plugin = self._get_plugin()
        html = """
        <html><body>
          <div class="member-info">Member Since Sep 2016</div>
          <div class="award-card">
            <h4>Free Night Award</h4>
            <div>Expires Dec 2026</div>
          </div>
          <div class="d-none d-md-block">
            <div data-component-name="a-ui-library-Text" data-testid="ui-library-Text" class="t-font-xs t-font-alt-xs m-0">
              Expires Jun 2028
            </div>
            <h3 data-component-name="a-ui-library-Heading" data-testid="ui-library-Heading" class="t-subtitle-xl d-none d-md-block mb-0 my-1">
              45,200 Points
            </h3>
            <div class="d-flex">
              <a href="https://marriott.pxf.io/c/123/456/789?fromDate=2026-12-14">Buy Points</a>
            </div>
          </div>
          <table class="activity">
            <tr><td>2026-11-03</td><td>Hotel Stay Bonus</td><td>+1,500</td></tr>
          </table>
        </body></html>
        """
        result = plugin._extract_expiration_date(html, today=datetime(2026, 12, 14))
        self.assertEqual(result, datetime(2028, 6, 30))

    def test_explicit_marriott_formats(self):
        """Various explicit Marriott expiration wording formats."""
        from plugins.marriott import MarriottPlugin

        self.assertEqual(
            MarriottPlugin.extract_marriott_expiration("<div>Expires Jun 24, 2028</div>"),
            datetime(2028, 6, 24),
        )
        self.assertEqual(
            MarriottPlugin.extract_marriott_expiration("<div>Expires on Jun 24, 2028</div>"),
            datetime(2028, 6, 24),
        )
        self.assertEqual(
            MarriottPlugin.extract_marriott_expiration("<div>Expiring December 2029</div>"),
            datetime(2029, 12, 31),
        )
        self.assertEqual(
            MarriottPlugin.extract_marriott_expiration("<div>2028년 6월 만료</div>"),
            datetime(2028, 6, 30),
        )
        self.assertIsNone(
            MarriottPlugin.extract_marriott_expiration("<div>Member Since Sep 2016</div>"),
        )

    def test_raw_html_script_expires_does_not_trigger_expired(self):
        """JS/cookie 'expires' metadata in raw HTML must not produce a fake expired date."""
        plugin = self._get_plugin()
        html = """
        <html><head>
          <script>
            var cookiePolicy = {"expires": "2020-01-01", "expirationDate": "2024-05-01"};
          </script>
        </head><body>
          <div class="d-none d-md-block">
            <div data-testid="ui-library-Text">Expires Jun 2028</div>
            <h3>12,000 Points</h3>
          </div>
        </body></html>
        """
        result = plugin._extract_expiration_date(html, today=datetime(2026, 12, 14))
        self.assertEqual(result, datetime(2028, 6, 30))

    def test_fallback_html_dashboard_explicit_expiry_takes_priority(self):
        """Explicit expiry on dashboard (default.mi) takes priority when activity page lacks it."""
        plugin = self._get_plugin()
        dashboard_html = """
        <html><body>
          <div class="d-none d-md-block">
            <div data-testid="ui-library-Text">Expires Jun 2028</div>
            <h3>30,000 Points</h3>
          </div>
        </body></html>
        """
        activity_html = """
        <html><body>
          <table class="activity">
            <tr><td>2026-11-03</td><td>Hotel stay</td><td>+2,000 Points</td></tr>
          </table>
          <a href="https://www.marriott.com/reservation/availabilitySearch.mi?fromDate=2026-12-14&toDate=2026-12-15">Book Again</a>
        </body></html>
        """
        result = plugin._extract_expiration_date(
            activity_html, today=datetime(2026, 12, 14), fallback_html=dashboard_html
        )
        self.assertEqual(result, datetime(2028, 6, 30))

    def test_noisy_page_without_explicit_expiry_uses_transaction_dates(self):
        """
        No explicit expiry sentence. Qualifying transaction records are used
        while JS build dates and 'Book Again' URLs are ignored.
        """
        plugin = self._get_plugin()
        html = (
            "<html><head>"
            "<script>var cacheBust = '2026-12-14';</script>"
            "</head><body>"
            "<table class='activity'>"
            "<tr><td>2026-11-03</td><td>Bonus earned at hotel stay</td><td>+500</td></tr>"
            "<tr><td>2024-11-05</td><td>Redeem award night</td><td>-10000</td></tr>"
            "</table>"
            "<a href='https://www.marriott.com/search?fromDate=2026-12-14&toDate=2026-12-15'>Book Again</a>"
            "</body></html>"
        )
        result = plugin._extract_expiration_date(html, today=datetime(2026, 12, 14))
        self.assertEqual(result, datetime(2028, 11, 3))

    def test_non_points_award_expiry_falls_back_to_activity_date(self):
        """Free Night Award or offer 'Expires ...' must not shadow activity-inferred expiry."""
        plugin = self._get_plugin()
        html = """
        <html><body>
          <div class="award-card">
            <h4>Free Night Award</h4>
            <div>Expires Dec 2026</div>
          </div>
          <div class="promo-banner">Offer expires Jan 15, 2027</div>
          <table class="activity">
            <tr><td>2026-11-03</td><td>Hotel Stay Bonus</td><td>+1,500</td></tr>
          </table>
          <a href="https://www.marriott.com/search?fromDate=2026-12-14&toDate=2026-12-15">Book Again</a>
        </body></html>
        """
        result = plugin._extract_expiration_date(html, today=datetime(2026, 12, 14))
        self.assertEqual(result, datetime(2028, 11, 3))

    def test_noisy_page_only_js_dates_returns_none(self):
        """
        Page with only JS/metadata dates and 'Member since' must return None
        rather than a wrong expiration derived from build/booking timestamps.
        """
        plugin = self._get_plugin()
        html = """
        <html><head>
          <script>
            var config = { buildDate: "2026-12-14", version: "2026-12-13" };
          </script>
        </head><body>
          <div class="account">Member since 2020-03-01</div>
          <a href="https://www.marriott.com/search?fromDate=2026-12-14&toDate=2026-12-15">Book a Stay</a>
          <p>No activity on record.</p>
        </body></html>
        """
        result = plugin._extract_expiration_date(html, today=datetime(2026, 12, 14))
        self.assertIsNone(result)


class TestHiltonAndParsingActivityDates(unittest.TestCase):
    """Regression tests for Issue #84 comment #7722173627 (Hilton & parsing.py)."""

    def test_extract_latest_date_ignores_urls_attributes_and_scripts(self):
        from plugins.parsing import extract_latest_date

        today = datetime(2026, 12, 14)
        html = """
        <html>
          <head>
            <script>var state = {"arrivalDate": "2026-12-14", "departureDate": "2026-12-15"};</script>
            <style>/* generated 2026-12-14 */</style>
          </head>
          <body>
            <!-- build 2026-12-14 -->
            <div>Checkout: Nov 3, 2026</div>
            <a href="https://www.hilton.com/en/book/reservation/rooms/?ctyhocn=SFO&arrivalDate=2026-12-14&departureDate=2026-12-15">
              Book Again
            </a>
          </body>
        </html>
        """
        self.assertEqual(extract_latest_date(html, today=today), datetime(2026, 11, 3))

    def test_extract_latest_date_handles_ranges_and_rejects_false_positives(self):
        from plugins.parsing import extract_latest_date

        today = datetime(2026, 12, 14)
        # Same-month range extracts checkout date (Nov 3, 2026)
        self.assertEqual(
            extract_latest_date("<div>Nov 1 - 3, 2026</div>", today=today),
            datetime(2026, 11, 3),
        )
        # Separate block elements must not combine "may" + "2026"
        self.assertIsNone(
            extract_latest_date("<p>Points may</p><p>2026 terms apply</p>", today=today),
        )
        # Word suffix + year must not match month name; numeric IDs must not match YYYY-MM
        self.assertIsNone(
            extract_latest_date("<p>dismay 2026 Confirmation 2026-081234</p>", today=today),
        )

    def test_hilton_book_again_url_does_not_override_last_activity(self):
        """Exact Issue #84 comment #7722173627 scenario for Hilton."""
        from plugins.hilton import HiltonHonorsPlugin

        plugin = HiltonHonorsPlugin()
        today = datetime(2026, 12, 14)
        html = """
        <html>
          <head>
            <script id="__NEXT_DATA__" type="application/json">
              {"generatedAt":"2026-12-14","defaultArrival":"2026-12-14","defaultDeparture":"2026-12-15"}
            </script>
          </head>
          <body>
            <header>
              <p>Updated Dec 14, 2026</p>
            </header>
            <div class="osc-nav-drawer">
              <p>Diamond Status</p>
              <p>85,000 Points total</p>
              <p>Member since May 2019</p>
            </div>
            <main>
              <div class="banner">
                Earn Double Points on stays booked between Dec 1, 2026 and Dec 31, 2026. Learn more.
              </div>
              <section>
                <h2>Past Stays</h2>
                <p>Showing activity from Dec 14, 2025 - Dec 14, 2026</p>
                <ul>
                  <li class="py-4 border-b">
                    <h3>Hilton Garden Inn</h3>
                    <p>Nov 1 - Nov 3, 2026</p>
                    <p>+8,400 Points</p>
                    <a href="https://www.hilton.com/en/book/reservation/rooms/?ctyhocn=SFOGI&arrivalDate=2026-12-14&departureDate=2026-12-15">
                      Book Again
                    </a>
                  </li>
                  <li class="py-4 border-b">
                    <h3>Hilton Downtown</h3>
                    <p>Dec 10 - Dec 12, 2026</p>
                    <p>Canceled</p>
                    <p>0 Points</p>
                  </li>
                </ul>
              </section>
            </main>
            <footer>© 2026 Hilton. Terms updated Dec 14, 2026.</footer>
          </body>
        </html>
        """
        last_activity = plugin._extract_last_activity_date(html, today=today)
        self.assertEqual(last_activity, datetime(2026, 11, 3))
        exp = plugin.calculate_expiration(85000, "Diamond", last_activity)
        self.assertEqual(exp, datetime(2028, 11, 3))

    def test_hilton_empty_activity_with_booking_urls_returns_none(self):
        """Empty Hilton activity page with scripts/URLs must return None (Expiry at Risk)."""
        from plugins.hilton import HiltonHonorsPlugin

        plugin = HiltonHonorsPlugin()
        today = datetime(2026, 12, 14)
        html = """
        <html>
          <head><script>var now = "2026-12-14";</script></head>
          <body>
            <div class="osc-nav-drawer">
              <p>Member Status</p>
              <p>5,000 Points total</p>
            </div>
            <main>
              <div class="activity-section">
                <h2>Account Activity</h2>
                <p>Showing activity from Dec 14, 2025 - Dec 14, 2026</p>
                <div class="no-activity-message">You have no account activity in the last 12 months.</div>
                <a href="https://www.hilton.com/en/book/?arrivalDate=2026-12-14&departureDate=2026-12-15">Book a Stay</a>
              </div>
            </main>
            <footer>© 2026 Hilton</footer>
          </body>
        </html>
        """
        self.assertIsNone(plugin._extract_last_activity_date(html, today=today))

    def test_hilton_promotion_bonus_activity_is_still_counted(self):
        """A qualifying 'Promotion Bonus' activity row must not be excluded as a promo banner."""
        from plugins.hilton import HiltonHonorsPlugin

        plugin = HiltonHonorsPlugin()
        today = datetime(2026, 12, 14)
        html = """
        <html><body>
          <section>
            <h2>Points Activity</h2>
            <ul>
              <li>
                <span>Nov 3, 2026</span>
                <span>Q3 Double Points Promotion Bonus</span>
                <span>+2,500 Points</span>
              </li>
            </ul>
          </section>
        </body></html>
        """
        self.assertEqual(plugin._extract_last_activity_date(html, today=today), datetime(2026, 11, 3))


class TestFormatTimeRemaining(unittest.TestCase):
    """
    Tests for format_time_remaining in app.py.
    Verifies calendar-accurate output using relativedelta.

    The output depends on the calendar (30 days is a month only from a 30-day
    month), so every case runs from a fixed date instead of today.
    """

    TODAY = date(2026, 6, 1)

    def _fmt(self, days):
        import sys, os
        sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        from app import format_time_remaining
        return format_time_remaining(days, today=self.TODAY)

    def test_none_returns_empty(self):
        self.assertEqual(self._fmt(None), "")

    def test_negative_returns_expired(self):
        self.assertEqual(self._fmt(-1), "Expired")
        self.assertEqual(self._fmt(-365), "Expired")

    def test_zero_days(self):
        self.assertIn("0 day", self._fmt(0))

    def test_one_day(self):
        self.assertIn("1 day", self._fmt(1))
        self.assertNotIn("days", self._fmt(1))  # singular

    def test_two_days(self):
        self.assertIn("2 days", self._fmt(2))

    def test_thirty_days(self):
        # June has 30 days, so 30 days from June 1 is exactly one month.
        self.assertEqual(self._fmt(30), "1 mo remaining")

    @unittest.skipUnless(importlib.util.find_spec('dateutil'),
                         'python-dateutil is optional; without it months are 30 days')
    def test_thirty_days_short_of_a_calendar_month(self):
        # From October 24, 30 days lands on November 23: not yet a calendar month.
        from app import format_time_remaining
        self.assertEqual(format_time_remaining(30, today=date(2026, 10, 24)), "30 days remaining")

    def test_one_year_exactly(self):
        result = self._fmt(365)
        self.assertIn("1 yr", result)
        self.assertNotIn("yrs", result)  # singular

    def test_366_days_shows_one_year_one_day(self):
        """
        Regression: old code gave '1 yr remaining' (dropped the extra day).
        New relativedelta code must show '1 yr, 1 day remaining'.
        """
        result = self._fmt(366)
        self.assertIn("1 yr", result)
        self.assertIn("1 day", result)

    def test_700_days_shows_one_year_eleven_months(self):
        """
        Issue #84 scenario: ~1 yr 11 mos must NOT round up to '2 yrs'.
        """
        result = self._fmt(700)
        self.assertIn("1 yr", result)
        self.assertIn("remaining", result)
        # Must not display as 2 years
        self.assertNotIn("2 yr", result)

    def test_730_days_shows_two_years(self):
        # 730 days may or may not equal exactly 2 calendar years depending on whether
        # a leap year falls in the window.  Instead, compute the exact number of days
        # for 2 calendar years from today and test that value.
        today = self.TODAY
        two_years_later = today.replace(year=today.year + 2)
        days_for_two_years = (two_years_later - today).days
        result = self._fmt(days_for_two_years)
        self.assertIn("2 yrs", result)

    def test_one_year_eleven_months_not_shown_as_two_years(self):
        """
        Issue #84: user had accounts with <2yr expiration both showing '2 yrs'.
        Any value < 730 days must not be displayed as '2 yrs remaining'.
        """
        for days in [365, 400, 500, 600, 700, 729]:
            result = self._fmt(days)
            self.assertNotIn("2 yr", result,
                f"{days} days should not display as 2 years (got: '{result}')")




if __name__ == '__main__':
    unittest.main()

