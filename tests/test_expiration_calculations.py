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

    def test_marriott_activity_message_exact_issue84_regression(self):
        """Issue #84 v1.4.5 regression: Marriott myActivity shows activityMessage
        ('Keep your points from expiring... by Feb 27, 2028. Your last qualifying
        activity was on Feb 27, 2026.') while the default 3-month table is empty."""
        plugin = self._get_plugin()
        html = """
        <html>
          <head>
            <script>var dataLayer = {"mr_prof_points_balance":"48159"};</script>
          </head>
          <body>
            <div data-component-name="o-account-memberStatus" data-testid="memberStatus">
              <div class="d-none d-md-block">
                <div data-testid="ui-library-Text">Expires</div>
                <h3>48,159 Points</h3>
              </div>
            </div>
            <div data-component-name="o-account-myActivity" data-testid="myActivity" id="recent-activities">
              <div class="container px-0">
                <p>Keep your points from expiring. Simply earn or redeem points on any
                  <a href="/loyalty/terms/default.mi#earn" target="_self"><u>qualifying activity</u></a>*
                  by Feb 27, 2028. Your last qualifying activity was on Feb 27, 2026.<br />
                </p>
                <p>No account activity posted for the past 30 days. If your last stay was 10 or more days ago and we missed it, please let us know.</p>
              </div>
              <div class="filter-bar">Filter: All Types | Last 3 Months</div>
              <p>You have no account activity to show for the last 3 months.</p>
            </div>
            <a href="https://www.marriott.com/search?fromDate=2026-12-14&toDate=2026-12-15">Book Again</a>
            <footer><span>Points Expiration</span></footer>
          </body>
        </html>
        """
        result = plugin._extract_expiration_date(html, today=datetime(2026, 12, 17))
        self.assertEqual(result, datetime(2028, 2, 27))

    def test_marriott_exact_day_activity_message_beats_month_only_eyebrow(self):
        """When both month-only 'Expires Feb 2028' and exact-day activityMessage
        'by Feb 27, 2028' are present, the exact day takes precedence."""
        plugin = self._get_plugin()
        html = """
        <html><body>
          <div data-component-name="o-account-memberStatus">
            <div class="d-none d-md-block">
              <div data-testid="ui-library-Text">Expires Feb 2028</div>
              <h3>45,000 Points</h3>
            </div>
          </div>
          <div data-component-name="o-account-myActivity" data-testid="myActivity" id="recent-activities">
            <p>Keep your points from expiring. Simply earn or redeem points on any
              <a href="/loyalty/terms/default.mi#earn"><u>qualifying activity</u></a>*
              by Feb 27, 2028. Your last qualifying activity was on Feb 27, 2026.</p>
          </div>
        </body></html>
        """
        result = plugin._extract_expiration_date(html, today=datetime(2026, 12, 17))
        self.assertEqual(result, datetime(2028, 2, 27))

    def test_marriott_before_expiry_treatment_with_free_nights_copy(self):
        """Marriott's beforeExpiryTreatment mentions 'progress towards free nights'
        and 'by earning' before 'by Feb 27, 2027' (with NBSP); it must still parse."""
        plugin = self._get_plugin()
        html = """
        <html><body>
          <div data-component-name="o-account-myActivity" data-testid="myActivity" id="recent-activities">
            <p><b>Your points are about to expire.&nbsp;</b></p>
            <p>Don&#39;t lose progress towards free nights and once-in-a-lifetime experiences.
              Keep your points from expiring by earning or redeeming them on any
              <a title="qualifying activity" href="/loyalty/terms/default.mi#earn"><u>qualifying activity</u></a>&nbsp;by Feb 27, 2027.</p>
          </div>
        </body></html>
        """
        result = plugin._extract_expiration_date(html, today=datetime(2026, 12, 17))
        self.assertEqual(result, datetime(2027, 2, 27))

    def test_marriott_points_expired_treatment(self):
        """Marriott's pointsExpiredTreatment ('Your points expired on Jan 15, 2026')."""
        plugin = self._get_plugin()
        html = """
        <html><body>
          <div data-component-name="o-account-myActivity" data-testid="myActivity" id="recent-activities">
            <p><b>Your points expired on&nbsp;Jan 15, 2026</b></p>
            <p>There&#39;s been no&nbsp;<a href="/loyalty/terms/default.mi#earn"><u>qualifying activity</u></a> on your account for 24 months.</p>
          </div>
        </body></html>
        """
        result = plugin._extract_expiration_date(html, today=datetime(2026, 12, 17))
        self.assertEqual(result, datetime(2026, 1, 15))

    def test_marriott_last_qualifying_activity_notice_without_expiry_deadline(self):
        """If only 'Your last qualifying activity was on Feb 27, 2026.' is present,
        infer 24 months from that date while ignoring Book Again URLs."""
        plugin = self._get_plugin()
        html = """
        <html><body>
          <div data-testid="myActivity" id="recent-activities">
            <p>Your last qualifying activity was on Feb 27, 2026.</p>
            <p>You have no account activity to show for the last 3 months.</p>
          </div>
          <a href="https://www.marriott.com/search?fromDate=2026-12-14&toDate=2026-12-15">Book Again</a>
        </body></html>
        """
        result = plugin._extract_expiration_date(html, today=datetime(2026, 12, 17))
        self.assertEqual(result, datetime(2028, 2, 27))

    def test_marriott_member_status_with_sibling_credit_card_badge(self):
        """A sibling 'Marriott Bonvoy Credit Card' label in the outer memberStatus
        wrapper must not suppress the points-adjacent 'Expires Jun 2028' eyebrow."""
        plugin = self._get_plugin()
        html = """
        <html><body>
          <div class="member-status-outer-container">
            <div>Hi, Member</div>
            <div>Marriott Bonvoy Credit Card</div>
            <div class="member-status-v2__detail">
              <div class="d-none d-md-block">
                <div data-component-name="a-ui-library-Text" data-testid="ui-library-Text">Expires Jun 2028</div>
                <h3>48,159 Points</h3>
                <a href="https://marriott.pxf.io/c/1/2/3">Buy Points</a>
              </div>
            </div>
          </div>
        </body></html>
        """
        result = plugin._extract_expiration_date(html, today=datetime(2026, 12, 17))
        self.assertEqual(result, datetime(2028, 6, 30))

    def test_marriott_one_line_free_night_award_points_expires_rejected(self):
        """A single-line Free Night Award expiry mentioning 'Points' must not be
        mistaken for points balance expiration."""
        plugin = self._get_plugin()
        html = """
        <html><body>
          <p>Free Night Award up to 35,000 Points expires Dec 2026</p>
        </body></html>
        """
        self.assertIsNone(plugin._extract_expiration_date(html, today=datetime(2026, 12, 17)))

    def test_marriott_recent_activities_table_posted_earnings_headers(self):
        """Marriott's activity table with POSTED/TYPE/DESCRIPTION/EARNINGS headers
        (both <table> and <div> flex rows) extracts Feb 27, 2026 -> Feb 27, 2028."""
        plugin = self._get_plugin()
        today = datetime(2026, 12, 17)

        html_table = """
        <html><body>
          <div id="recent-activities">
            <table>
              <thead>
                <tr><th>POSTED</th><th>TYPE</th><th>DESCRIPTION</th><th>EARNINGS</th></tr>
              </thead>
              <tbody>
                <tr><td>Feb 27, 2026</td><td></td><td>PARTNER RIDE</td><td>+ 67 Points</td></tr>
              </tbody>
            </table>
          </div>
          <a href="https://www.marriott.com/search?fromDate=2026-12-14&toDate=2026-12-15">Book Again</a>
        </body></html>
        """
        self.assertEqual(plugin._extract_expiration_date(html_table, today=today), datetime(2028, 2, 27))

        html_div_rows = """
        <html><body>
          <div id="recent-activities" data-testid="myActivity">
            <div class="activity-row">
              <div>Feb 27, 2026</div>
              <div>PARTNER RIDE</div>
              <div>+ 67 Points</div>
            </div>
          </div>
          <a href="https://www.marriott.com/search?fromDate=2026-12-14&toDate=2026-12-15">Book Again</a>
        </body></html>
        """
        self.assertEqual(plugin._extract_expiration_date(html_div_rows, today=today), datetime(2028, 2, 27))

    def test_marriott_korean_activity_message_and_last_activity(self):
        """Korean Marriott activityMessage and last qualifying activity sentences."""
        plugin = self._get_plugin()
        today = datetime(2026, 12, 17)

        html_msg = """
        <html><body>
          <div id="recent-activities">
            <p>포인트 만료를 방지하려면 2028년 2월 27일까지 적격 활동을 통해 포인트를 적립하거나 사용하세요.</p>
          </div>
        </body></html>
        """
        self.assertEqual(plugin._extract_expiration_date(html_msg, today=today), datetime(2028, 2, 27))

        html_last = """
        <html><body>
          <div id="recent-activities">
            <p>마지막 적격 활동일: 2026년 2월 27일</p>
          </div>
        </body></html>
        """
        self.assertEqual(plugin._extract_expiration_date(html_last, today=today), datetime(2028, 2, 27))

    def test_marriott_wait_for_activity_hydration_clears_skeleton_loader(self):
        """_wait_for_activity_hydration waits only when myActivity skeleton loaders are visible."""
        from unittest.mock import MagicMock

        plugin = self._get_plugin()
        skeleton_sel = "[data-testid='myActivity'] [data-testid='account-SkeletonLoaderV2']"

        sb_loading = MagicMock()
        sb_loading.is_element_visible.return_value = True
        plugin._wait_for_activity_hydration(sb_loading)
        sb_loading.wait_for_element_not_visible.assert_called_once_with(skeleton_sel, timeout=8)

        sb_ready = MagicMock()
        sb_ready.is_element_visible.return_value = False
        plugin._wait_for_activity_hydration(sb_ready)
        sb_ready.wait_for_element_not_visible.assert_not_called()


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

    def test_hilton_real_nextjs_layout_hero_h1_and_previous_activity_section(self):
        """Issue #84 v1.4.5 regression: real Hilton /guest/activity/ DOM puts <h1>Activity</h1>
        in a top hero <div class='container-fluid'> separate from <section><p>Previous activity</p>
        <div data-testid='other-row-...'>. The hero must not hijack scoping and return None."""
        from plugins.hilton import HiltonHonorsPlugin

        plugin = HiltonHonorsPlugin()
        today = datetime(2026, 12, 14)
        html = """
        <html>
          <head>
            <script id="__NEXT_DATA__" type="application/json">
              {"props":{"pageProps":{"generatedAt":"2026-12-14","defaultArrival":"2026-12-14"}}}
            </script>
          </head>
          <body>
            <div class="osc-nav-drawer surface-base">
              <p>Silver Status</p>
              <p>75,000 Points total</p>
              <p>Member since May 2019</p>
            </div>
            <main>
              <div class="w-full py-4 lg:mb-6">
                <div class="container-fluid">
                  <h1>Activity</h1>
                  <div data-testid="userInfo">
                    <div>Hi, Alex</div>
                    <div>Silver member</div>
                    <div>75,000</div>
                    <div>Total Points</div>
                  </div>
                </div>
              </div>
              <div>
                <div class="container-fluid mt-4 grid grid-cols-12">
                  <div>Results 1-2 of 2</div>
                  <div>
                    <p>Filters</p>
                    <p>Date range</p>
                    <select><option>All</option><option>Past 12 Months</option></select>
                    <p>We can show up to 12 months of past activity.</p>
                    <label>Upcoming stays</label>
                    <label>Canceled stays</label>
                  </div>
                  <div class="relative col-span-12 lg:col-span-9">
                    <button>Print</button>
                    <section>
                      <p class="font-bold">Previous activity</p>
                      <div class="relative mb-4 flex flex-col rounded-sm bg-light" data-testid="other-row-01b6b934cb9fb869">
                        <div class="mx-2 grid md:grid-cols-12">
                          <div class="flex flex-col md:col-span-3">
                            <div class="flex items-center">
                              <span class="sr-only">May 15, 2026 through May 15, 2026 for 0 nights</span>
                              <span aria-hidden="true">
                                <span class="osc-date-picker-button">15</span>
                                <span>May</span><span>Fri</span>
                              </span>
                            </div>
                          </div>
                          <div class="py-2 md:col-span-9">
                            <p>AMEX CARD POINTS ON ELIGIBLE SPEND</p>
                            <p>Points earned</p>
                            <p>+3,351</p>
                          </div>
                        </div>
                      </div>
                      <div class="relative mb-4 flex flex-col rounded-sm bg-light" data-testid="other-row-295e59c1fed9ff89">
                        <div class="mx-2 grid md:grid-cols-12">
                          <div class="flex flex-col md:col-span-3">
                            <div class="flex items-center">
                              <span class="sr-only">September 14, 2025 through September 14, 2025 for 0 nights</span>
                              <span aria-hidden="true">
                                <span class="osc-date-picker-button">14</span>
                                <span>Sep</span><span>Sun</span>
                              </span>
                            </div>
                          </div>
                          <div class="py-2 md:col-span-9">
                            <p>AMEX CARD POINTS ON ELIGIBLE SPEND</p>
                            <p>Points earned</p>
                            <p>+2,961</p>
                          </div>
                        </div>
                      </div>
                    </section>
                  </div>
                </div>
              </div>
            </main>
            <footer>© 2026 Hilton</footer>
          </body>
        </html>
        """
        last_activity = plugin._extract_last_activity_date(html, today=today)
        self.assertEqual(last_activity, datetime(2026, 5, 15))
        self.assertEqual(plugin.calculate_expiration(75000, "Silver", last_activity), datetime(2028, 5, 15))

    def test_hilton_previous_activity_hotel_stay_variants_and_canceled_two_column_row(self):
        """Issue #84 v1.4.5 regression: all Hilton hotel stay card date formats
        (through-range sr-only, ordinal 'of' fullA11yDate sr-only, aria-label only,
        and yearless '1 NOV SUN / 3 NOV TUE' visual badge) must extract Nov 3, 2026
        while ignoring 2-column Canceled stays, Upcoming activity sections, and
        Book Again URLs."""
        from plugins.hilton import HiltonHonorsPlugin

        plugin = HiltonHonorsPlugin()
        today = datetime(2026, 12, 14)

        def _build_page(stay_date_markup: str, extra_right_markup: str = "") -> str:
            return f"""
            <html>
              <head>
                <script id="__NEXT_DATA__" type="application/json">
                  {{"generatedAt":"2026-12-14","arrivalDate":"2026-12-14"}}
                </script>
              </head>
              <body>
                <main>
                  <div class="container-fluid">
                    <h1>Activity</h1>
                    <div data-testid="userInfo">Hi, Jordan | Diamond member | 92,000 Total Points</div>
                  </div>
                  <div class="grid">
                    <div>
                      <p>Filters</p>
                      <p>Date range</p>
                      <p>We can show up to 12 months of past activity.</p>
                    </div>
                    <div>
                      <section>
                        <p class="font-bold">Upcoming activity</p>
                        <div class="relative mb-4 flex flex-col" data-testid="stay-row-upcoming99">
                          <div class="grid">
                            <div class="flex items-center">
                              <span class="sr-only">December 14, 2026 through December 16, 2026 for 2 nights</span>
                              <span class="osc-date-picker-button">14</span><span>DEC</span><span>MON</span>
                              <span class="osc-date-picker-button">16</span><span>DEC</span><span>WED</span>
                            </div>
                            <div>
                              <p>Hilton Midtown</p>
                              <p>Upcoming stay</p>
                            </div>
                          </div>
                        </div>
                      </section>
                      <section>
                        <p class="font-bold">Previous activity</p>
                        <div class="relative mb-4 flex flex-col" data-testid="stay-row-canceled88">
                          <div class="grid">
                            <div class="flex items-center">
                              <span class="sr-only">December 10, 2026 through December 12, 2026 for 2 nights</span>
                              <span class="osc-date-picker-button">10</span><span>DEC</span><span>THU</span>
                              <span class="osc-date-picker-button">12</span><span>DEC</span><span>SAT</span>
                            </div>
                            <div>
                              <p>Hilton Downtown</p>
                              <p>Canceled stay</p>
                              <p>Points refunded</p>
                            </div>
                          </div>
                        </div>
                        <div class="relative mb-4 flex flex-col" data-testid="stay-row-hampton77">
                          <div class="grid">
                            <div class="flex flex-col">
                              <div class="flex items-center">
                                {stay_date_markup}
                              </div>
                              <p>2 nights</p>
                            </div>
                            <div>
                              <p>Hampton Inn Downtown</p>
                              {extra_right_markup}
                              <a href="https://www.hilton.com/en/book/reservation/rooms/?ctyhocn=SFOGI&arrivalDate=2026-12-14&departureDate=2026-12-15">
                                Book again
                              </a>
                            </div>
                          </div>
                        </div>
                      </section>
                    </div>
                  </div>
                </main>
              </body>
            </html>
            """

        variants = [
            (
                "sr-only through range",
                '<span class="sr-only">November 1, 2026 through November 3, 2026 for 2 nights</span>'
                '<span class="osc-date-picker-button">1</span><span>NOV</span><span>SUN</span>'
                '<span class="osc-date-picker-button">3</span><span>NOV</span><span>TUE</span>',
                "<p>Points earned</p><p>+8,400</p>",
            ),
            (
                "sr-only fullA11yDate ordinal-of",
                '<span class="sr-only">1st of November, 2026 to 3rd of November, 2026</span>'
                '<span class="osc-date-picker-button">1</span><span>NOV</span><span>SUN</span>'
                '<span class="osc-date-picker-button">3</span><span>NOV</span><span>TUE</span>',
                "<p>Points earned</p><p>+8,400</p>",
            ),
            (
                "aria-label linkA11y without sr-only",
                '<span class="osc-date-picker-button">1</span><span>NOV</span><span>SUN</span>'
                '<span class="osc-date-picker-button">3</span><span>NOV</span><span>TUE</span>',
                '<a aria-label="View receipt Hampton Inn Downtown 1st of November, 2026 to 3rd of November, 2026" href="/receipt">View receipt</a>',
            ),
            (
                "yearless visual badge only",
                '<span class="osc-date-picker-button">1</span><span>NOV</span><span>SUN</span>'
                '<span class="osc-date-picker-button">3</span><span>NOV</span><span>TUE</span>',
                "<p>View receipt</p>",
            ),
        ]

        for label, date_markup, right_markup in variants:
            with self.subTest(variant=label):
                page = _build_page(date_markup, right_markup)
                last_act = plugin._extract_last_activity_date(page, today=today)
                self.assertEqual(last_act, datetime(2026, 11, 3))
                self.assertEqual(plugin.calculate_expiration(92000, "Diamond", last_act), datetime(2028, 11, 3))

    def test_hilton_yearless_stay_newer_than_year_bearing_amex_row(self):
        """A newer yearless stay card must not be shadowed by an older year-bearing row,
        and an older year-bearing row from 2024 must keep its explicit year."""
        from plugins.hilton import HiltonHonorsPlugin

        plugin = HiltonHonorsPlugin()
        today = datetime(2026, 12, 14)

        html_mixed = """
        <html><body><main>
          <section>
            <p class="font-bold">Previous activity</p>
            <div data-testid="stay-row-1">
              <span class="osc-date-picker-button">1</span><span>NOV</span><span>SUN</span>
              <span class="osc-date-picker-button">3</span><span>NOV</span><span>TUE</span>
              <p>2 nights</p>
              <p>Hampton Inn</p>
            </div>
            <div data-testid="other-row-2">
              <span class="sr-only">May 15, 2026 through May 15, 2026 for 0 nights</span>
              <p>AMEX CARD POINTS ON ELIGIBLE SPEND</p>
              <p>Points earned +3,351</p>
            </div>
          </section>
        </main></body></html>
        """
        self.assertEqual(plugin._extract_last_activity_date(html_mixed, today=today), datetime(2026, 11, 3))

        # An explicit 2024 row that also carries "15 May Wed" must keep 2024, not infer 2026.
        html_old_explicit = """
        <html><body><main>
          <section>
            <p class="font-bold">Previous activity</p>
            <div data-testid="other-row-old">
              <span class="sr-only">May 15, 2024 through May 15, 2024 for 0 nights</span>
              <span>15</span><span>May</span><span>Wed</span>
              <p>AMEX CARD POINTS</p>
              <p>Points earned +1,000</p>
            </div>
          </section>
        </main></body></html>
        """
        self.assertEqual(plugin._extract_last_activity_date(html_old_explicit, today=today), datetime(2024, 5, 15))

    def test_hilton_yearless_cross_year_boundary_and_canceled_exclusion(self):
        """Yearless Dec 29-31 stay viewed in Jan 2026 resolves to Dec 31, 2025,
        while a canceled yearless Jan 2026 stay is ignored."""
        from plugins.hilton import HiltonHonorsPlugin

        plugin = HiltonHonorsPlugin()
        today = datetime(2026, 1, 15)
        html = """
        <html><body><main>
          <section>
            <p class="font-bold">Previous activity</p>
            <div data-testid="stay-row-canceled">
              <span>10</span><span>JAN</span><span>SAT</span>
              <span>12</span><span>JAN</span><span>MON</span>
              <p>Canceled stay</p>
              <p>Points refunded</p>
            </div>
            <div data-testid="stay-row-dec">
              <span>29</span><span>DEC</span><span>MON</span>
              <span>31</span><span>DEC</span><span>WED</span>
              <p>2 nights</p>
              <p>Hilton Garden Inn</p>
            </div>
          </section>
        </main></body></html>
        """
        self.assertEqual(plugin._extract_last_activity_date(html, today=today), datetime(2025, 12, 31))

    def test_parsing_ordinal_and_of_dates_do_not_shadow_with_month_end(self):
        """Ordinal/of full dates must not also match as Month-Year (month-end)."""
        from plugins.parsing import extract_latest_date

        today = datetime(2026, 12, 14)
        self.assertEqual(extract_latest_date("<div>3rd of November 2026</div>", today=today), datetime(2026, 11, 3))
        self.assertEqual(
            extract_latest_date("<div>1st of November, 2026 to 3rd of November, 2026</div>", today=today),
            datetime(2026, 11, 3),
        )
        self.assertEqual(extract_latest_date("<div>Nov 1st - 3rd, 2026</div>", today=today), datetime(2026, 11, 3))
        self.assertEqual(extract_latest_date("<div>Sept 14, 2026</div>", today=today), datetime(2026, 9, 14))

    def test_two_column_classless_canceled_stay_does_not_leak_or_taint_valid_stay(self):
        """Even without row/card CSS classes, a 2-column canceled stay must be rejected
        without disqualifying a valid sibling stay in the same section."""
        from plugins.hilton import HiltonHonorsPlugin

        plugin = HiltonHonorsPlugin()
        today = datetime(2026, 12, 14)
        html = """
        <html><body><main>
          <section>
            <h2>Past Stays</h2>
            <div>
              <div><span>Nov 1 - Nov 3, 2026</span></div>
              <div><span>Hampton Inn</span><span>+5,000 Points</span></div>
            </div>
            <div>
              <div><span>Dec 10 - Dec 12, 2026</span></div>
              <div><span>Hilton Downtown</span><span>Canceled stay</span></div>
            </div>
          </section>
        </main></body></html>
        """
        self.assertEqual(plugin._extract_last_activity_date(html, today=today), datetime(2026, 11, 3))

    def test_hilton_only_upcoming_and_canceled_stays_returns_none(self):
        """When only upcoming and canceled stays exist, return None (Expiry at Risk)."""
        from plugins.hilton import HiltonHonorsPlugin

        plugin = HiltonHonorsPlugin()
        today = datetime(2026, 12, 14)
        html = """
        <html><body><main>
          <div class="container-fluid">
            <h1>Activity</h1>
            <div data-testid="userInfo">Hi, Alex | Member | 5,000 Total Points</div>
          </div>
          <section>
            <p class="font-bold">Upcoming activity</p>
            <div data-testid="stay-row-up">
              <span class="sr-only">December 14, 2026 through December 16, 2026 for 2 nights</span>
              <p>Upcoming stay</p>
            </div>
          </section>
          <section>
            <p class="font-bold">Previous activity</p>
            <div data-testid="stay-row-cancel">
              <div class="flex items-center">
                <span class="sr-only">December 10, 2026 through December 12, 2026 for 2 nights</span>
              </div>
              <div>
                <p>Canceled stay</p>
                <p>Points refunded</p>
              </div>
            </div>
          </section>
        </main></body></html>
        """
        self.assertIsNone(plugin._extract_last_activity_date(html, today=today))


class TestAlaskaActivityDateParsing(unittest.TestCase):
    """Tests for Alaska Airlines Atmos Rewards activity-date scraping & expiration (Issue #84)."""

    def _get_plugin(self):
        from plugins.alaska import AlaskaAirlinesPlugin
        return AlaskaAirlinesPlugin()

    def test_alaska_atmos_rewards_points_activity_layouts(self):
        """Atmos Rewards /atmosrewards/account/activity layouts extract Jan 9, 2025 -> Jan 9, 2027."""
        plugin = self._get_plugin()
        today = datetime(2026, 4, 17)

        def _wrap_page(body_markup: str) -> str:
            return f"""
            <html>
              <head>
                <script>window.__INITIAL_STATE__ = {{"today": "2026-04-17", "flightDate": "2026-04-18"}};</script>
              </head>
              <body>
                <header><nav>Book | Manage | Atmos Rewards</nav></header>
                <main>
                  <div class="hero-navy">
                    <div>ATMOS REWARDS</div>
                    <h1>Points activity</h1>
                    <div><span>0</span><span>Status points</span></div>
                  </div>
                  <div class="info-strip">How you earn points on flights</div>
                  <div class="page-content">
                    <nav aria-label="breadcrumb">Account &gt; Points activity</nav>
                    <div class="filter-bar">
                      <button class="pa-time-menu__trigger" aria-haspopup="menu" data-testid="time-menu" type="button">Last 24 months</button>
                      <button type="button">Filter</button>
                    </div>
                    {body_markup}
                  </div>
                </main>
                <footer>© 2026 Alaska Airlines, Inc.</footer>
              </body>
            </html>
            """

        variants = [
            (
                "rounded activity card with signed points",
                """
                <div class="rounded-white-card">
                  <div class="date-label">Jan 9, 2025</div>
                  <div class="row-detail">
                    <span>Alaska Airlines AS 123</span>
                    <span>+1,250</span>
                  </div>
                </div>
                """,
            ),
            (
                "date-grouped card with nested card-header and card-body",
                """
                <div class="card">
                  <div class="card-header">Jan 9, 2025</div>
                  <div class="card-body">
                    <span>SEA → LAX</span>
                    <span>500 points</span>
                  </div>
                </div>
                """,
            ),
            (
                "partner credit card earn with redeemable and status points",
                """
                <div class="rounded-white-card">
                  <p>Jan 9, 2025</p>
                  <div>
                    <p>Bank of America Visa Signature</p>
                    <p>1,500 Redeemable points</p>
                    <p>0 Status points</p>
                  </div>
                </div>
                """,
            ),
            (
                "award redemption with negative delta",
                """
                <div class="rounded-white-card">
                  <div>Jan 9, 2025</div>
                  <div>Award redemption</div>
                  <div>-15,000</div>
                </div>
                """,
            ),
            (
                "semantic activity table",
                """
                <table>
                  <thead><tr><th>Date</th><th>Activity</th><th>Points</th></tr></thead>
                  <tbody>
                    <tr><td>Jan 9, 2025</td><td>HawaiianMiles Transfer</td><td>+5,000</td></tr>
                  </tbody>
                </table>
                """,
            ),
            (
                "BEM pa-group card with standalone Redeemable label",
                """
                <div class="pa-list">
                  <div class="pa-group">
                    <div class="pa-group__date">Jan 9, 2025</div>
                    <div class="pa-item">
                      <div class="pa-item__title">Seattle to San Francisco</div>
                      <div class="pa-item__points"><span>1,250</span><span>Redeemable</span></div>
                    </div>
                  </div>
                </div>
                """,
            ),
        ]

        for label, markup in variants:
            with self.subTest(variant=label):
                last_act = plugin._extract_last_activity_date(_wrap_page(markup), today=today)
                self.assertEqual(last_act, datetime(2025, 1, 9))
                self.assertEqual(
                    plugin.calculate_expiration(25000, "Atmos Member", last_act),
                    datetime(2027, 1, 9),
                )

    def test_alaska_picks_latest_non_future_and_ignores_noise(self):
        """Latest valid activity wins while scripts, URLs, member metadata, promos,
        future dates, upcoming flights, and canceled flights are ignored."""
        plugin = self._get_plugin()
        today = datetime(2026, 4, 17)
        html = """
        <html>
          <head>
            <script>var cfg = {"generated": "2026-04-17", "lastSync": "2026-04-16"};</script>
          </head>
          <body>
            <main>
              <div class="hero-navy">
                <h1>Points activity</h1>
                <div>0 Status points</div>
                <div>Member since May 2019</div>
                <div>Atmos Gold status valid through Dec 31, 2026</div>
              </div>
              <div class="promo-banner">
                Earn 60,000 bonus points with the Atmos Rewards Visa. Offer ends Dec 31, 2026. Apply now.
              </div>
              <section>
                <h2>Upcoming flights</h2>
                <div class="card">
                  <div class="card-header">Apr 16, 2026</div>
                  <div class="card-body">Upcoming flight SEA → SFO</div>
                </div>
              </section>
              <div class="results">
                <div class="card">
                  <div class="card-header">Mar 10, 2026</div>
                  <div class="card-body">Canceled flight · Alaska Airlines AS 400</div>
                </div>
                <div class="card">
                  <div class="card-header">Jan 20, 2027</div>
                  <div class="card-body">Alaska Airlines AS 999 · +1,000 points</div>
                </div>
                <div class="card">
                  <div class="card-header">Jan 9, 2025</div>
                  <div class="card-body">Alaska Airlines AS 123 · +1,250 points</div>
                </div>
                <div class="card">
                  <div class="card-header">Aug 20, 2024</div>
                  <div class="card-body">Partner Dining Bonus · +250 points</div>
                </div>
              </div>
              <a href="https://www.alaskaair.com/planbook?departureDate=2026-04-17&returnDate=2026-04-19">
                Book a flight
              </a>
            </main>
            <footer>© 2026 Alaska Airlines, Inc. Updated Apr 17, 2026.</footer>
          </body>
        </html>
        """
        last_act = plugin._extract_last_activity_date(html, today=today)
        self.assertEqual(last_act, datetime(2025, 1, 9))

    def test_alaska_empty_activity_page_returns_none(self):
        """Empty activity page with scripts, booking links, and footer returns None."""
        plugin = self._get_plugin()
        today = datetime(2026, 4, 17)
        html = """
        <html>
          <head><script>var now = "2026-04-17";</script></head>
          <body>
            <main>
              <div class="hero-navy">
                <h1>Points activity</h1>
                <div>0 Status points</div>
                <div>Member since May 2019</div>
              </div>
              <div class="page-content">
                <button>Last 24 months</button>
                <p>You have no points activity in the last 24 months.</p>
                <a href="https://www.alaskaair.com/planbook?departureDate=2026-04-17">Book a flight</a>
              </div>
            </main>
            <footer>© 2026 Alaska Airlines, Inc.</footer>
          </body>
        </html>
        """
        self.assertIsNone(plugin._extract_last_activity_date(html, today=today))

    def test_alaska_fetch_last_activity_date_light_dom(self):
        """_fetch_last_activity_date navigates to /atmosrewards/account/activity and parses light DOM."""
        from unittest.mock import MagicMock

        plugin = self._get_plugin()
        sb = MagicMock()
        sb.is_element_visible.return_value = False
        sb.get_current_url.return_value = plugin.activity_url
        sb.get_page_source.return_value = """
        <html><body><main>
          <div class="card">
            <div>Jan 9, 2025</div>
            <div>Alaska Airlines Flight · +1,250 points</div>
          </div>
        </main></body></html>
        """
        result = plugin._fetch_last_activity_date(sb)
        sb.open.assert_called_once_with(plugin.activity_url)
        self.assertEqual(result, datetime(2025, 1, 9))

    def test_alaska_fetch_last_activity_date_shadow_dom_fallback(self):
        """When activity cards live inside open Shadow DOM (Auro web components),
        _fetch_last_activity_date falls back to serialized Shadow DOM."""
        from unittest.mock import MagicMock

        plugin = self._get_plugin()
        sb = MagicMock()
        sb.is_element_visible.return_value = False
        sb.get_current_url.return_value = plugin.activity_url
        sb.get_page_source.return_value = (
            "<html><body><main><atmos-points-activity></atmos-points-activity></main></body></html>"
        )
        sb.execute_script.return_value = """
        <main>
          <div data-component-name="atmos-points-activity">
            <div class="card">
              <div>Jan 9, 2025</div>
              <div>Alaska Airlines AS 123</div>
              <div>+1,250 points</div>
            </div>
          </div>
        </main>
        """
        result = plugin._fetch_last_activity_date(sb)
        self.assertEqual(result, datetime(2025, 1, 9))

    def test_alaska_fetch_last_activity_date_expands_24_month_filter(self):
        """When the initial filter shows no activity, _select_24_month_window expands
        to 'Last 24 months' and extracts the older Jan 9, 2025 activity."""
        from unittest.mock import MagicMock

        plugin = self._get_plugin()
        empty_12m_html = """
        <html><body><main>
          <h1>Points activity</h1>
          <button>Last 12 months</button>
          <p>You have no points activity in the last 12 months.</p>
        </main></body></html>
        """
        loaded_24m_html = """
        <html><body><main>
          <h1>Points activity</h1>
          <button>Last 24 months</button>
          <div class="card">
            <div>Jan 9, 2025</div>
            <div>Alaska Airlines Flight · +1,250 points</div>
          </div>
        </main></body></html>
        """

        # Case 1: Custom Auro/ARIA dropdown ("opened" -> True)
        sb_custom = MagicMock()
        sb_custom.is_element_visible.return_value = False
        sb_custom.get_current_url.return_value = plugin.activity_url
        sb_custom.get_page_source.side_effect = [empty_12m_html, loaded_24m_html]
        # execute_script calls: 1) _extract_shadow_dom_html on initial poll -> "",
        # 2) open_or_select_script -> "opened", 3) click_option_script -> True
        sb_custom.execute_script.side_effect = ["", "opened", True]
        self.assertEqual(plugin._fetch_last_activity_date(sb_custom), datetime(2025, 1, 9))

        # Case 2: Native <select> ("selected")
        sb_native = MagicMock()
        sb_native.is_element_visible.return_value = False
        sb_native.get_current_url.return_value = plugin.activity_url
        sb_native.get_page_source.side_effect = [empty_12m_html, loaded_24m_html]
        sb_native.execute_script.side_effect = ["", "selected"]
        self.assertEqual(plugin._fetch_last_activity_date(sb_native), datetime(2025, 1, 9))

    def test_alaska_fetch_last_activity_ignores_script_empty_state_until_hydrated(self):
        """i18n 'no activity' copy inside a <script> tag must not abort hydration polling early."""
        from unittest.mock import MagicMock

        plugin = self._get_plugin()
        loading_shell = """
        <html>
          <head><script>var i18n = {"empty": "You have no points activity"};</script></head>
          <body><main><h1>Points activity</h1><div class="spinner">Loading...</div></main></body>
        </html>
        """
        hydrated_html = """
        <html><body><main>
          <h1>Points activity</h1>
          <div class="card">
            <div>Jan 9, 2025</div>
            <div>Alaska Airlines Flight · +1,250 points</div>
          </div>
        </main></body></html>
        """
        sb = MagicMock()
        sb.is_element_visible.return_value = False
        sb.get_current_url.return_value = plugin.activity_url
        sb.get_page_source.side_effect = [loading_shell, hydrated_html]
        sb.execute_script.return_value = ""
        self.assertEqual(plugin._fetch_last_activity_date(sb), datetime(2025, 1, 9))

    def test_alaska_fetch_last_activity_auth_redirect_is_non_fatal(self):
        """An auth redirect on /atmosrewards/account/activity never breaks balance syncing."""
        from unittest.mock import MagicMock

        plugin = self._get_plugin()
        sb = MagicMock()
        sb.get_current_url.return_value = "https://auth0.alaskaair.com/u/login"
        self.assertIsNone(plugin._fetch_last_activity_date(sb))

        # Overview fallback still works if overview contains qualifying activity
        overview = "<div class='activity-list'><div>Jan 9, 2025 · Alaska Airlines +500 points</div></div>"
        self.assertEqual(plugin._fetch_last_activity_date(sb, overview_html=overview), datetime(2025, 1, 9))

    def test_alaska_fetch_data_and_interactive_login_propagate_last_activity_to_sync(self):
        """Both fetch_data() and interactive_login() return last_activity_date so
        sync_service._compute_expiration computes the 24-month expiration date."""
        from unittest.mock import MagicMock, patch
        from services.sync_service import _compute_expiration

        plugin = self._get_plugin()
        overview_html = (
            "<html><body><div class='points-value'>25,000</div>"
            "<span>Atmos Member</span></body></html>"
        )
        activity_html = (
            "<html><body><main>"
            "<div class='card'><div>Jan 9, 2025</div><div>Alaska Airlines +1,250 points</div></div>"
            "</main></body></html>"
        )

        def _make_sb():
            sb = MagicMock()
            sb.is_element_visible.side_effect = lambda sel: sel in (".points-value", "div.points-value")
            sb.get_current_url.side_effect = [
                plugin.overview_url,
                plugin.overview_url,
                plugin.activity_url,
            ]
            sb.get_page_source.side_effect = [overview_html, activity_html]
            ctx = MagicMock()
            ctx.__enter__.return_value = sb
            ctx.__exit__.return_value = False
            return sb, ctx

        # 1. fetch_data()
        sb1, ctx1 = _make_sb()
        with patch("plugins.alaska.SB", return_value=ctx1), \
             patch.object(plugin, "get_consistent_user_agent", return_value="test-agent"):
            data_fetch = plugin.fetch_data("user", "pass", profile_dir=None)
        self.assertEqual(data_fetch["balance"], 25000)
        self.assertEqual(data_fetch["status"], "Atmos Member")
        self.assertEqual(data_fetch["last_activity_date"], datetime(2025, 1, 9))

        # 2. interactive_login()
        sb2 = MagicMock()
        sb2.is_element_visible.side_effect = lambda sel: sel == ".points-value"
        sb2.get_current_url.side_effect = [
            plugin.overview_url,
            plugin.overview_url,
            plugin.activity_url,
        ]
        sb2.get_page_source.side_effect = [overview_html, activity_html]
        ctx2 = MagicMock()
        ctx2.__enter__.return_value = sb2
        ctx2.__exit__.return_value = False
        with patch("plugins.alaska.SB", return_value=ctx2), \
             patch.object(plugin, "get_consistent_user_agent", return_value="test-agent"):
            data_interactive = plugin.interactive_login("user", "pass", profile_dir=None)
        self.assertEqual(data_interactive["balance"], 25000)
        self.assertEqual(data_interactive["status"], "Atmos Member")
        self.assertEqual(data_interactive["last_activity_date"], datetime(2025, 1, 9))

        # 3. sync_service._compute_expiration computes 24-month expiry from last_activity_date
        acct = MagicMock()
        acct.provider.plugin_name = "alaska"
        acct.balance = 25000
        acct.status = "Atmos Member"
        acct.has_exemption = False
        self.assertEqual(_compute_expiration(acct, data_fetch), datetime(2027, 1, 9))

        acct.has_exemption = True
        self.assertIsNone(_compute_expiration(acct, data_fetch))

    def test_alaska_execute_script_payloads_have_explicit_return_and_handle_live_menu(self):
        """Issue #84 v1.4.6-rc.2 regression: Selenium execute_script requires a top-level
        `return` to send values back to Python, and Alaska's live timeframe button
        (<button class="pa-time-menu__trigger" aria-haspopup="menu" data-testid="time-menu">
        Last 3 months</button>) opens menuitemradio options."""
        import json
        import shutil
        import subprocess
        from unittest.mock import MagicMock

        plugin = self._get_plugin()
        captured_scripts = []

        sb = MagicMock()

        def _capture(script, *args, **kwargs):
            captured_scripts.append(script)
            if len(captured_scripts) == 2:
                return "opened"
            if len(captured_scripts) == 3:
                return True
            return ""

        sb.execute_script.side_effect = _capture
        plugin._extract_shadow_dom_html(sb)
        self.assertTrue(plugin._select_24_month_window(sb))

        self.assertEqual(len(captured_scripts), 3)
        shadow_script, open_script, click_script = captured_scripts
        for idx, sc in enumerate(captured_scripts):
            self.assertTrue(
                sc.lstrip().startswith("return "),
                f"Alaska execute_script payload #{idx} must start with 'return ' so WebDriver returns its value",
            )
        self.assertIn("time-menu", open_script)
        self.assertIn("menuitemradio", click_script)
        self.assertIn("menuitemcheckbox", click_script)

        # When Node.js is available, execute the exact scripts via `new Function(...)`
        # (matching Selenium WebDriver's execute_script wrapper) against simulated DOMs.
        node_bin = shutil.which("node")
        if node_bin:
            js_harness = r"""
            const [shadowScript, openScript, clickScript] = JSON.parse(process.argv[1]);
            function runSelenium(script, env) {
              const fn = new Function('document', 'window', 'Event', 'PointerEvent', 'MouseEvent', script);
              return fn(env.document, env.window, env.Event, env.PointerEvent, env.MouseEvent);
            }
            class FakeEvent { constructor(type, opts) { this.type = type; this.opts = opts; } }
            function makeEl(tag, attrs = {}, opts = {}) {
              const el = {
                nodeType: 1,
                tagName: tag.toUpperCase(),
                attrs: { ...attrs },
                hidden: !!opts.hidden,
                display: opts.display || 'block',
                visible: opts.visible !== undefined ? opts.visible : !opts.hidden,
                innerText: opts.text || '',
                textContent: opts.text || '',
                childNodes: opts.childNodes || [],
                shadowRoot: opts.shadowRoot || null,
                options: opts.options || null,
                value: opts.value || '',
                clicked: 0,
                events: [],
                parent: null,
                getAttribute(k) { return k in this.attrs ? this.attrs[k] : null; },
                setAttribute(k, v) { this.attrs[k] = String(v); },
                hasAttribute(k) { return k in this.attrs; },
                getClientRects() { return this.visible ? [{width: 100, height: 30}] : []; },
                focus() {},
                click() { this.clicked++; if (opts.onClick) opts.onClick(this); },
                dispatchEvent(ev) { this.events.push(ev.type); if (opts.onEvent) opts.onEvent(this, ev); },
                closest(sel) {
                  let cur = this;
                  while (cur) {
                    if (sel.includes('[role="menu"]') && cur.attrs.role === 'menu') return cur;
                    if (sel.includes('[role="listbox"]') && cur.attrs.role === 'listbox') return cur;
                    if (sel.includes('time-menu') && (cur.attrs.class || '').includes('time-menu')) return cur;
                    cur = cur.parent;
                  }
                  return null;
                },
                querySelectorAll(sel) {
                  if (sel !== '*') return [];
                  const out = [];
                  (function walk(node) {
                    for (const c of (node.childNodes || [])) {
                      if (c.nodeType === 1) { out.push(c); walk(c); }
                    }
                  })(this);
                  return out;
                },
                querySelector(sel) {
                  return this.querySelectorAll('*').find(c =>
                    (sel.includes('button') && c.tagName === 'BUTTON') ||
                    (sel.includes('main') && c.tagName === 'MAIN')
                  ) || null;
                }
              };
              for (const c of el.childNodes) { if (c && typeof c === 'object') c.parent = el; }
              return el;
            }
            function makeEnv(rootChildren) {
              const body = makeEl('body', {}, { childNodes: rootChildren });
              return {
                document: {
                  body,
                  querySelectorAll: (s) => body.querySelectorAll(s),
                  querySelector: (s) => body.querySelector(s),
                },
                window: { getComputedStyle: (el) => ({ display: el.display, visibility: el.visible ? 'visible' : 'hidden' }) },
                Event: FakeEvent,
                PointerEvent: FakeEvent,
                MouseEvent: FakeEvent,
              };
            }

            // 1. Live pa-time-menu__trigger + hidden menuitemradio option already in DOM
            const opt3 = makeEl('div', { role: 'menuitemradio' }, { text: 'Last 3 months', visible: false, hidden: true });
            const opt24 = makeEl('div', { role: 'menuitemradio' }, { text: 'Last 24 months', visible: false, hidden: true });
            const menu = makeEl('div', { role: 'menu', class: 'pa-time-menu__list' }, { childNodes: [opt3, opt24], visible: false, hidden: true });
            const trigger = makeEl('button', { class: 'pa-time-menu__trigger', 'aria-haspopup': 'menu', 'data-testid': 'time-menu', 'aria-expanded': 'false' }, {
              text: 'Last 3 months',
              onClick(self) {
                self.setAttribute('aria-expanded', 'true');
                for (const x of [menu, opt3, opt24]) { x.hidden = false; x.visible = true; }
              }
            });
            const env1 = makeEnv([trigger, menu]);
            if (runSelenium(openScript, env1) !== 'opened' || trigger.clicked !== 1) {
              throw new Error('Failed to open live pa-time-menu trigger');
            }
            if (runSelenium(clickScript, env1) !== true || opt24.clicked !== 1) {
              throw new Error('Failed to click menuitemradio Last 24 months');
            }

            // 2. Hidden button[role=menuitemradio] must not cause false already_selected
            const hiddenOptBtn = makeEl('button', { role: 'menuitemradio' }, { text: 'Last 24 months', visible: false, hidden: true });
            const plainBtn = makeEl('button', {}, { text: 'Last 3 months', visible: true });
            const env2 = makeEnv([plainBtn, hiddenOptBtn]);
            if (runSelenium(openScript, env2) !== 'opened' || plainBtn.clicked !== 1) {
              throw new Error('Hidden menuitemradio button falsely blocked trigger click');
            }

            // 3. Already-selected trigger returns already_selected
            const trigger24 = makeEl('button', { class: 'pa-time-menu__trigger', 'aria-haspopup': 'menu', 'data-testid': 'time-menu' }, { text: 'Last 24 months' });
            if (runSelenium(openScript, makeEnv([trigger24])) !== 'already_selected') {
              throw new Error('Expected already_selected when trigger shows Last 24 months');
            }

            // 4. Shadow DOM serializer returns string with slotted content and no href
            const slotted = makeEl('div', { class: 'card' }, { childNodes: [{ nodeType: 3, nodeValue: 'Jan 9, 2025 Alaska Airlines +1,250 points' }] });
            const link = makeEl('a', { href: 'https://www.alaskaair.com/book?date=2026-12-19' }, { childNodes: [{ nodeType: 3, nodeValue: 'Book' }] });
            const slot = makeEl('slot', {}, {});
            slot.assignedNodes = () => [slotted, link];
            const comp = makeEl('atmos-points-activity', {}, { shadowRoot: makeEl('div', {}, { childNodes: [slot] }), childNodes: [slotted, link] });
            const htmlOut = runSelenium(shadowScript, makeEnv([makeEl('main', {}, { childNodes: [comp] })]));
            if (typeof htmlOut !== 'string' || !htmlOut.includes('Jan 9, 2025') || htmlOut.includes('2026-12-19')) {
              throw new Error('Shadow DOM script returned unexpected output: ' + htmlOut);
            }
            """
            proc = subprocess.run(
                [node_bin, "-e", js_harness, json.dumps(captured_scripts)],
                capture_output=True,
                text=True,
                timeout=15,
            )
            self.assertEqual(proc.returncode, 0, msg=f"Node JS harness failed:\n{proc.stderr}")

    def test_alaska_fetch_last_activity_captures_hydrated_debug_snapshots(self):
        """Debug snapshots are saved after the React Points activity page hydrates
        (both initially and after expanding to Last 24 months), not only on sb.open()."""
        from unittest.mock import MagicMock, patch

        plugin = self._get_plugin()
        empty_3m_html = """
        <html><body><main>
          <h1>Points activity</h1>
          <button class="pa-time-menu__trigger" aria-haspopup="menu" data-testid="time-menu">Last 3 months</button>
          <p>You have no points activity in the last 3 months.</p>
        </main></body></html>
        """
        loaded_24m_html = """
        <html><body><main>
          <h1>Points activity</h1>
          <button class="pa-time-menu__trigger" aria-haspopup="menu" data-testid="time-menu">Last 24 months</button>
          <div class="card">
            <div>Jan 9, 2025</div>
            <div>Alaska Airlines Flight · +1,250 points</div>
          </div>
        </main></body></html>
        """

        sb = MagicMock()
        sb.is_element_visible.return_value = False
        sb.get_current_url.return_value = plugin.activity_url
        sb.get_page_source.side_effect = [empty_3m_html, loaded_24m_html]
        sb.execute_script.side_effect = ["", "opened", True]

        with patch("core.debug_logger.save_snapshot") as mock_snap:
            result = plugin._fetch_last_activity_date(sb)

        self.assertEqual(result, datetime(2025, 1, 9))
        snapshot_names = [call.args[1] for call in mock_snap.call_args_list]
        self.assertIn("alaska_activity_initial", snapshot_names)
        self.assertIn("alaska_activity_24m", snapshot_names)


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

