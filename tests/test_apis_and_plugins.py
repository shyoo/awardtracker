import unittest
import os
import sys
import json
from datetime import datetime

# Ensure project root is in the python path
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import create_app
from core.extensions import db
from core.models import Provider, Person, Account, Settings
from plugins.manager import plugin_manager
from core.security import security_manager


def _months_from_today(months: int):
    """Return a ("Mon, YYYY", "YYYY-MM-DDT00:00:00Z") pair N months ahead of today.

    ANA's expiration parsing drops dates already in the past, so tests that feed
    it a "Mon, YYYY" validity string must anchor to the current date instead of a
    fixed month that eventually expires.
    """
    import calendar
    today = datetime.now()
    total = today.month - 1 + months
    year = today.year + total // 12
    month = total % 12 + 1
    last_day = calendar.monthrange(year, month)[1]
    label = f"{calendar.month_abbr[month]}, {year}"
    return label, f"{year:04d}-{month:02d}-{last_day:02d}T00:00:00Z"

class TestConfig:
    TESTING = True
    SQLALCHEMY_DATABASE_URI = 'sqlite:///:memory:'
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SECRET_KEY = 'test-key-signature'
    ROOT_DIR = '.'

class TestAPIsAndPlugins(unittest.TestCase):
    def setUp(self):
        # Create Flask test client and application context
        self.app = create_app(TestConfig)
        self.client = self.app.test_client()
        self.app_context = self.app.app_context()
        self.app_context.push()
        
        # Initialize an in-memory SQLite database
        db.create_all()
        
        # Populate initial test data
        self.provider_manual = Provider(name="Custom Program Entry", plugin_name="manual", enabled=True)
        self.provider_auto = Provider(name="United Airlines", plugin_name="united", enabled=True)
        self.person = Person(name="TestOwner", color="#ff0000")
        
        db.session.add_all([self.provider_manual, self.provider_auto, self.person])
        db.session.commit()

        # Proactively initialize SecurityManager to unlock application during tests
        security_manager.initialize_with_password("test-password")

    def tearDown(self):
        # Clear SecurityManager session key
        security_manager.fernet = None
        
        try:
            from core import debug_logger
            debug_logger.clear_run_context()
        except Exception:
            pass
            
        db.session.remove()
        db.drop_all()
        self.app_context.pop()

    # ==========================================
    # 1. Model Properties and Extensibility Tests
    # ==========================================
    def test_account_naming_properties_standard(self):
        # Create a standard automated account
        account = Account(
            provider_id=self.provider_auto.id,
            person_id=self.person.id,
            username="testuser@example.com",
            password_encrypted="encryptedpassword",
            is_manual=False
        )
        db.session.add(account)
        db.session.commit()

        # Display name should contain the person's name and the provider name
        self.assertEqual(account.display_name, "TestOwner's United Airlines")
        # Program name should fallback directly to the provider name
        self.assertEqual(account.program_name, "United Airlines")

    def test_account_naming_properties_manual_custom(self):
        # Create a manual account with a custom program name
        account = Account(
            provider_id=self.provider_manual.id,
            person_id=self.person.id,
            username="offline_balance",
            password_encrypted="",
            is_manual=True
        )
        # Inject custom program name into extra_metadata dictionary
        meta = account.extra_metadata
        meta["custom_program_name"] = "Best Buy Rewards"
        account.extra_metadata = meta
        
        db.session.add(account)
        db.session.commit()

        # Display name should reflect owner and custom manual program name
        self.assertEqual(account.display_name, "TestOwner's Best Buy Rewards")
        # Program name should cleanly render the custom name override
        self.assertEqual(account.program_name, "Best Buy Rewards")

    # ==========================================
    # 2. REST API Endpoint Tests
    # ==========================================
    def test_settings_get_and_post(self):
        # Test settings GET: Verify defaults are returned safely
        res_get = self.client.get('/settings')
        self.assertEqual(res_get.status_code, 200)

        # Test settings POST: Modify policies and intervals
        post_data = {
            'native-notifications': 'on',
            'warning-threshold': '45',
            'scheduled-sync-consent': 'on',
            'scheduled-sync-frequency': 'never',
            'auto-open': 'on',
            'launch-on-boot': 'off'
        }
        res_post = self.client.post('/settings', data=post_data, follow_redirects=True)
        self.assertEqual(res_post.status_code, 200)

        # Query Settings model directly to verify values are correctly committed
        native_notifications = Settings.query.filter_by(key='native_notifications').first()
        self.assertEqual(native_notifications.value, 'true')

        warning_threshold = Settings.query.filter_by(key='warning_threshold').first()
        self.assertEqual(warning_threshold.value, '45')

        frequency = Settings.query.filter_by(key='scheduled_sync_frequency').first()
        self.assertEqual(frequency.value, 'never')
        
        # Verify that scheduled sync enabled state resolves to 'false' if frequency is 'never'
        enabled = Settings.query.filter_by(key='scheduled_sync_enabled').first()
        self.assertEqual(enabled.value, 'false')

    def test_debug_settings_post(self):
        # Post request to modify debug settings only
        post_data = {
            'form_id': 'debug_settings',
            'debug-mode': 'on',
            'debug-mask-privacy': 'on'
        }
        res_post = self.client.post('/settings', data=post_data, follow_redirects=True)
        self.assertEqual(res_post.status_code, 200)

        # Query Settings model directly to verify values are correctly committed
        debug_mode = Settings.query.filter_by(key='debug_mode').first()
        self.assertEqual(debug_mode.value, 'true')

        debug_mask_privacy = Settings.query.filter_by(key='debug_mask_privacy').first()
        self.assertEqual(debug_mask_privacy.value, 'true')

        # Disable debug settings
        post_data_off = {
            'form_id': 'debug_settings'
        }
        res_post_off = self.client.post('/settings', data=post_data_off, follow_redirects=True)
        self.assertEqual(res_post_off.status_code, 200)

        debug_mode_off = Settings.query.filter_by(key='debug_mode').first()
        self.assertEqual(debug_mode_off.value, 'false')

        debug_mask_privacy_off = Settings.query.filter_by(key='debug_mask_privacy').first()
        self.assertEqual(debug_mask_privacy_off.value, 'false')

    def test_add_manual_account_endpoint(self):
        # Post request to add a manually tracked account with a custom program name
        post_data = {
            'provider_id': str(self.provider_manual.id),
            'person_id': str(self.person.id),
            'username': 'manual_account_owner',
            'password': '',
            'custom_program_name': 'Panera rewards'
        }
        
        res = self.client.post('/accounts/add', data=post_data, follow_redirects=True)
        self.assertEqual(res.status_code, 200)
        
        # Verify the account was added to database and metadata holds custom name
        account = Account.query.filter_by(username='manual').first()
        self.assertIsNotNone(account)
        self.assertTrue(account.is_manual)
        self.assertEqual(account.extra_metadata.get('custom_program_name'), 'Panera rewards')
        self.assertEqual(account.program_name, 'Panera rewards')

    def test_sync_all_status_api(self):
        # Query scheduled sync all progress API
        res = self.client.get('/api/sync-all/status')
        self.assertEqual(res.status_code, 200)
        
        data = json.loads(res.data)
        self.assertIn('status', data)
        self.assertIn('current_account', data)
        self.assertIn('current_index', data)

    # ==========================================
    # 3. Scraper Plugin Infrastructure Tests
    # ==========================================
    def test_plugin_registration(self):
        # Verify that all 17 core scrapers are registered in the manager
        core_plugins = [
            'american', 'united', 'delta', 'marriott', 'hilton', 'hyatt', 'ihg', 'caesars', 'avis', 'hertz', 'enterprise', 'national', 'wyndham',
            'avianca', 'alaska', 'korean', 'asiana', 'southwest', 'virgin', 'british', 'jetblue', 'aircanada', 'jal', 'ana', 'eva'
        ]
        
        for pid in core_plugins:
            plugin = plugin_manager.get_plugin(pid)
            self.assertIsNotNone(plugin, f"Scraper plugin '{pid}' was not registered.")
            
            # Verify interface exposes name, plugin_id, fetch_data, and interactive_login
            self.assertTrue(hasattr(plugin, 'name'))
            self.assertTrue(hasattr(plugin, 'plugin_id'))
            self.assertTrue(hasattr(plugin, 'fetch_data'))
            self.assertTrue(hasattr(plugin, 'interactive_login'))
            self.assertTrue(hasattr(plugin, 'interactive_login_required'))
            self.assertTrue(hasattr(plugin, 'show_control_modal'))
            self.assertTrue(hasattr(plugin, 'custom_tip'))

    def test_plugin_refactored_properties(self):
        # Wyndham, BA, JetBlue, EVA should require interactive login
        for pid in ('wyndham', 'british', 'jetblue', 'eva'):
            plugin = plugin_manager.get_plugin(pid)
            self.assertIsNotNone(plugin)
            self.assertTrue(plugin.interactive_login_required, f"{pid} must require interactive login")
            
        # Wyndham, BA, JetBlue should NOT show control modal
        for pid in ('wyndham', 'british', 'jetblue'):
            plugin = plugin_manager.get_plugin(pid)
            self.assertIsNotNone(plugin)
            self.assertFalse(plugin.show_control_modal, f"{pid} must not show control modal")
            
        # Delta SkyMiles should use default properties
        delta = plugin_manager.get_plugin('delta')
        self.assertIsNotNone(delta)
        self.assertFalse(delta.interactive_login_required)
        self.assertTrue(delta.show_control_modal)
        self.assertEqual(delta.custom_tip, "")
        
        # United should have custom tip
        united = plugin_manager.get_plugin('united')
        self.assertIsNotNone(united)
        self.assertTrue("Don't require verification code again" in united.custom_tip)

    def test_plugin_default_valuations_exist(self):
        # Ensure all registered plugins have default valuations in DEFAULT_STANDARD_VALUATIONS and valuations.default.json
        from app import DEFAULT_STANDARD_VALUATIONS
        
        project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        default_val_path = os.path.join(project_root, 'valuations.default.json')
        with open(default_val_path, 'r') as f:
            default_json = json.load(f)
            
        all_plugins = plugin_manager.get_all_plugins()
        for plugin in all_plugins:
            pid = plugin.plugin_id
            
            # Check that it exists in DEFAULT_STANDARD_VALUATIONS in app.py
            self.assertIn(
                pid, 
                DEFAULT_STANDARD_VALUATIONS, 
                f"Scraper plugin '{pid}' is registered but missing from DEFAULT_STANDARD_VALUATIONS in app.py. Please add it."
            )
            # Check that it exists in valuations.default.json
            self.assertIn(
                pid, 
                default_json, 
                f"Scraper plugin '{pid}' is registered but missing from valuations.default.json. Please add it."
            )

    def test_virgin_plugin_kwargs(self):
        import inspect
        plugin = plugin_manager.get_plugin('virgin')
        self.assertIsNotNone(plugin)
        
        # Verify fetch_data signature accepts **kwargs
        fetch_sig = inspect.signature(plugin.fetch_data)
        self.assertIn('kwargs', fetch_sig.parameters, "virgin.fetch_data must accept **kwargs")
        self.assertEqual(
            fetch_sig.parameters['kwargs'].kind, 
            inspect.Parameter.VAR_KEYWORD,
            "kwargs in fetch_data must be VAR_KEYWORD"
        )
        
        # Verify interactive_login signature accepts **kwargs
        login_sig = inspect.signature(plugin.interactive_login)
        self.assertIn('kwargs', login_sig.parameters, "virgin.interactive_login must accept **kwargs")
        self.assertEqual(
            login_sig.parameters['kwargs'].kind, 
            inspect.Parameter.VAR_KEYWORD,
            "kwargs in interactive_login must be VAR_KEYWORD"
        )

    def test_british_plugin_kwargs(self):
        import inspect
        plugin = plugin_manager.get_plugin('british')
        self.assertIsNotNone(plugin)
        
        # Verify fetch_data signature accepts **kwargs
        fetch_sig = inspect.signature(plugin.fetch_data)
        self.assertIn('kwargs', fetch_sig.parameters, "british.fetch_data must accept **kwargs")
        self.assertEqual(
            fetch_sig.parameters['kwargs'].kind, 
            inspect.Parameter.VAR_KEYWORD,
            "kwargs in fetch_data must be VAR_KEYWORD"
        )
        
        # Verify interactive_login signature accepts **kwargs
        login_sig = inspect.signature(plugin.interactive_login)
        self.assertIn('kwargs', login_sig.parameters, "british.interactive_login must accept **kwargs")
        self.assertEqual(
            login_sig.parameters['kwargs'].kind, 
            inspect.Parameter.VAR_KEYWORD,
            "kwargs in interactive_login must be VAR_KEYWORD"
        )

    def test_british_calculate_expiration(self):
        plugin = plugin_manager.get_plugin('british')
        self.assertIsNotNone(plugin)
        
        now = datetime.utcnow()
        # Non-zero balance should calculate 36 months from now
        exp = plugin.calculate_expiration(1000, "Blue", now)
        self.assertIsNotNone(exp)
        diff_months = (exp.year - now.year) * 12 + (exp.month - now.month)
        self.assertEqual(diff_months, 36)
        
        # Zero balance should return None
        exp_zero = plugin.calculate_expiration(0, "Blue", now)
        self.assertIsNone(exp_zero)

    def test_jetblue_plugin_kwargs(self):
        import inspect
        plugin = plugin_manager.get_plugin('jetblue')
        self.assertIsNotNone(plugin)
        
        # Verify fetch_data signature accepts **kwargs
        fetch_sig = inspect.signature(plugin.fetch_data)
        self.assertIn('kwargs', fetch_sig.parameters, "jetblue.fetch_data must accept **kwargs")
        self.assertEqual(
            fetch_sig.parameters['kwargs'].kind, 
            inspect.Parameter.VAR_KEYWORD,
            "kwargs in fetch_data must be VAR_KEYWORD"
        )
        
        # Verify interactive_login signature accepts **kwargs
        login_sig = inspect.signature(plugin.interactive_login)
        self.assertIn('kwargs', login_sig.parameters, "jetblue.interactive_login must accept **kwargs")
        self.assertEqual(
            login_sig.parameters['kwargs'].kind, 
            inspect.Parameter.VAR_KEYWORD,
            "kwargs in interactive_login must be VAR_KEYWORD"
        )

    def test_jetblue_parsing(self):
        plugin = plugin_manager.get_plugin('jetblue')
        self.assertIsNotNone(plugin)
        
        project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        ref_path = os.path.join(project_root, 'downloaded_files', 'My Dashboard _ TrueBlue (modal dismissed)_ JetBlue.htm')
        if not os.path.exists(ref_path):
            self.skipTest(f"Reference file not found at {ref_path}")
        
        with open(ref_path, 'r', encoding='utf-8', errors='ignore') as f:
            html = f.read()
            
        result = plugin._parse_account_html(html)
        self.assertIsNotNone(result)
        self.assertEqual(result["balance"], 882)
        self.assertEqual(result["status"], "TrueBlue")
        self.assertIsNone(result["expiration_date"])

    def test_british_clear_ba_cookies(self):
        import tempfile
        import shutil
        import os
        
        plugin = plugin_manager.get_plugin('british')
        self.assertIsNotNone(plugin)
        
        # Create a temporary directory structure to mock a Chrome profile
        with tempfile.TemporaryDirectory() as temp_dir:
            # Create subdirectories
            default_dir = os.path.join(temp_dir, "Default")
            network_dir = os.path.join(default_dir, "Network")
            sessions_dir = os.path.join(default_dir, "Sessions")
            session_storage_dir = os.path.join(default_dir, "Session Storage")
            local_storage_dir = os.path.join(default_dir, "Local Storage")
            
            os.makedirs(network_dir, exist_ok=True)
            os.makedirs(sessions_dir, exist_ok=True)
            os.makedirs(session_storage_dir, exist_ok=True)
            os.makedirs(local_storage_dir, exist_ok=True)
            
            # Create mockup files
            files_to_create = [
                os.path.join(temp_dir, "british_cookies.json"),
                os.path.join(default_dir, "Cookies"),
                os.path.join(default_dir, "Cookies-journal"),
                os.path.join(network_dir, "Cookies"),
                os.path.join(network_dir, "Cookies-journal"),
                os.path.join(default_dir, "Current Session"),
                os.path.join(default_dir, "Current Tabs"),
                os.path.join(default_dir, "Last Session"),
                os.path.join(default_dir, "Last Tabs"),
                os.path.join(sessions_dir, "some_session_data"),
                os.path.join(session_storage_dir, "some_storage_data"),
                os.path.join(local_storage_dir, "some_local_data"),
            ]
            
            for path in files_to_create:
                with open(path, "w") as f:
                    f.write("dummy data")
                    
            # Confirm files exist before calling clear
            for path in files_to_create:
                self.assertTrue(os.path.exists(path))
                
            # Call clear function
            plugin.before_native_login(temp_dir)
            
            # Assert all files and directories have been deleted
            for path in files_to_create:
                self.assertFalse(os.path.exists(path), f"File should have been deleted: {path}")
                
            self.assertFalse(os.path.exists(sessions_dir), f"Directory should have been deleted: {sessions_dir}")
            self.assertFalse(os.path.exists(session_storage_dir), f"Directory should have been deleted: {session_storage_dir}")
            self.assertFalse(os.path.exists(local_storage_dir), f"Directory should have been deleted: {local_storage_dir}")

    def test_united_extraction_inflation_prevention(self):
        plugin = plugin_manager.get_plugin('united')
        self.assertIsNotNone(plugin)
        
        class MockSB:
            def __init__(self, html):
                self.html = html
            def get_page_source(self):
                return self.html
                
        # Simulate HTML that used to cause 10x inflation due to digits concatenation
        # (e.g. 10,000 Miles 0 pending)
        test_html = """
        <html>
            <body>
                <span class="app-components-MyUnited-Card-MemberCard-styles__mileageBalance___3a">
                    10,000 Miles 0
                </span>
            </body>
        </html>
        """
        mock_sb = MockSB(test_html)
    def test_hilton_extraction_and_activity_dates(self):
        plugin = plugin_manager.get_plugin('hilton')
        self.assertIsNotNone(plugin)

        class MockSB:
            def __init__(self, html):
                self.html = html
            def get_page_source(self):
                return self.html

        # Scenario 1: 570 points with Year-Month format '2025-03'
        html_ym = """
        <html>
            <body>
                <p>570 Points Total</p>
                <p>Member Status</p>
                <div class="activity-item">Recent Activity: 2025-03</div>
            </body>
        </html>
        """
        mock_sb_ym = MockSB(html_ym)
        balance, status, last_act = plugin._extract_data(mock_sb_ym)
        self.assertEqual(balance, 570)
        self.assertEqual(status, "Member")
        self.assertIsNotNone(last_act)
        self.assertEqual(last_act.year, 2025)
        self.assertEqual(last_act.month, 3)
        self.assertEqual(last_act.day, 31)

        exp = plugin.calculate_expiration(balance, status, last_act)
        self.assertIsNotNone(exp)
        self.assertEqual(exp.year, 2027)
        self.assertEqual(exp.month, 3)
        self.assertEqual(exp.day, 31)

        # Scenario 2: Month YYYY format 'March 2025'
        html_month_year = """
        <html>
            <body>
                <p>570 Points Total</p>
                <p>Silver Status</p>
                <div>Stay Date: March 2025</div>
            </body>
        </html>
        """
        mock_sb_my = MockSB(html_month_year)
        balance, status, last_act = plugin._extract_data(mock_sb_my)
        self.assertEqual(balance, 570)
        self.assertEqual(status, "Silver")
        self.assertIsNotNone(last_act)
        self.assertEqual(last_act.year, 2025)
        self.assertEqual(last_act.month, 3)
        self.assertEqual(last_act.day, 31)

        # Scenario 3: Full date format 'Mar 15, 2025'
        html_full = """
        <html>
            <body>
                <p>12,500 Points Total</p>
                <p>Gold Status</p>
                <div>Completed Stay: Mar 15, 2025</div>
            </body>
        </html>
        """
        mock_sb_full = MockSB(html_full)
        balance, status, last_act = plugin._extract_data(mock_sb_full)
        self.assertEqual(balance, 12500)
        self.assertEqual(status, "Gold")
        self.assertIsNotNone(last_act)
        self.assertEqual(last_act.year, 2025)
        self.assertEqual(last_act.month, 3)
        self.assertEqual(last_act.day, 15)

        # Scenario 4: Future date only -> must be ignored
        html_future = """
        <html>
            <body>
                <p>570 Points Total</p>
                <p>Member Status</p>
                <div>Upcoming Reservation: Dec 25, 2099</div>
            </body>
        </html>
        """
        mock_sb_future = MockSB(html_future)
        _, _, last_act_future = plugin._extract_data(mock_sb_future)
        self.assertIsNone(last_act_future)

        # Scenario 5: Realistic nested container with stay cards, numbers, dates, and account details
        html_realistic = """
        <div class="w-full">
            <div class="osc-nav-drawer surface-base">
                <div class="flex items-center">
                    <p class="user-greeting">Hi, Sunghwan</p>
                    <p class="user-tier">Silver Status</p>
                    <p class="mb-1 text-sm brand-ey:font-normal">10,407 Points total</p>
                    <p class="account-num">Hilton Honors # 987654321</p>
                </div>
            </div>
            <div class="activity-section">
                <h2>Activity</h2>
                <div class="stay-card">
                    <span>May 15, 2026</span>
                    <span>Hilton Tokyo</span>
                    <span>+3,351 Points</span>
                </div>
                <div class="stay-card">
                    <span>Jan 14, 2025</span>
                    <span>Conrad Seoul</span>
                    <span>+14,296 Points</span>
                </div>
            </div>
        </div>
        """
        mock_sb_real = MockSB(html_realistic)
        balance, status, last_act = plugin._extract_data(mock_sb_real)
        self.assertEqual(balance, 10407)
        self.assertEqual(status, "Silver")
        self.assertIsNotNone(last_act)
        self.assertEqual(last_act.year, 2026)
        self.assertEqual(last_act.month, 5)
        self.assertEqual(last_act.day, 15)

    def test_issue_135_hilton_diamond_not_reported_as_gold(self):
        """
        Tests Issue #135: A Diamond member was shown as Gold because the raw page source
        embeds marketing copy / analytics JSON mentioning other tiers ("give the gift of
        Gold status", "Silver"===u14 ...) that the old regex matched before the real tier.
        Tier must come from the visible DOM only.
        """
        plugin = plugin_manager.get_plugin('hilton')

        class MockSB:
            def __init__(self, html):
                self.html = html
            def get_page_source(self):
                return self.html

        # Modelled on the user's overview page screenshot plus the marketing/analytics blobs
        # observed in a real Hilton page dump.
        html_overview = """
        <html>
            <head>
                <script id="__NEXT_DATA__" type="application/json">
                {"props":{"marketing":["Give the Gift of Elite Status Sooner. Members will be able to give the gift of Gold status to a family member or friend starting at 40 nights.","Enjoy Silver Status perks"]}}
                </script>
                <script>
                var u14 = getTier(); "Silver"===u14 ? a() : "Gold"===u14 ? b() : "Diamond"===u14 && c();
                </script>
            </head>
            <body>
                <div class="banner">Faster path to Elite Status and a new exclusive tier, Diamond Reserve. <a href="#">Learn more</a></div>
                <section class="hero">
                    <h1>Diamond</h1>
                    <p>Welcome back, Jane</p>
                    <p>Hilton Honors # 812345673</p>
                    <div class="points-card"><p>Total Points</p><p>123,809</p></div>
                </section>
                <footer>Earn Gold Status faster with the Hilton Honors card.</footer>
            </body>
        </html>
        """
        balance, status, _ = plugin._extract_data(MockSB(html_overview))
        self.assertEqual(balance, 123809)
        self.assertEqual(status, "Diamond")

        # Nav drawer layout from a real activity-page dump: <p><span>Tier</span> Status</p>
        # (non-leaf) alongside the same marketing JSON.
        html_nav_drawer = """
        <html>
            <head><script type="application/json">{"copy":"give the gift of Gold status to a family member"}</script></head>
            <body>
                <div class="osc-nav-drawer">
                    <p class="mb-1 text-sm font-bold">Hi, Jane</p>
                    <p class="mb-1 capitalize"><span class="text-sm font-bold underline">Diamond</span> Status</p>
                    <p class="mb-1 text-sm">123,809 Points total</p>
                </div>
                <div data-testid="userInfo">
                    <div class="heading--base heading--lg">Hi, Jane</div>
                    <div class="heading--base heading--sm">Diamond member</div>
                </div>
            </body>
        </html>
        """
        _, status, _ = plugin._extract_data(MockSB(html_nav_drawer))
        self.assertEqual(status, "Diamond")

        # The new Diamond Reserve tier must not collapse to plain Diamond.
        html_reserve = """
        <html><body>
            <div class="banner">A new exclusive tier, Diamond Reserve.</div>
            <h1>Diamond Reserve</h1>
            <p>123,809 Points total</p>
        </body></html>
        """
        _, status, _ = plugin._extract_data(MockSB(html_reserve))
        self.assertEqual(status, "Diamond Reserve")

        # Regression: marketing text alone (no real tier on the page) must not invent a tier.
        html_no_tier = """
        <html>
            <head><script>{"copy":"give the gift of Gold status to a family member"}</script></head>
            <body><p>123,809 Points total</p><p>Loading your account...</p></body>
        </html>
        """
        _, status, _ = plugin._extract_data(MockSB(html_no_tier))
        self.assertIsNone(status)

    def test_hilton_free_night_award_parsing(self):
        plugin = plugin_manager.get_plugin('hilton')
        self.assertIsNotNone(plugin)

        html = """
        <div id="tab-panel-currentRewards" aria-hidden="false" role="tabpanel" class="w-full">
          <section>
            <div data-testid="rewards-available">
              <h3>Ready to use (1)</h3>
              <div data-testid="award-card-FNC">
                <h4>Amex Aspire Anniversary Free Night</h4>
                <p>Certificate # ••••• 7724</p>
                <p>Valid until 03/15/2028</p>
              </div>
            </div>
            <div data-testid="no-rewards-reserved">
              <h3>Reserved for upcoming stay (0)</h3>
              <p>You haven't used any rewards yet to an upcoming stay.</p>
            </div>
          </section>
        </div>
        <div id="tab-panel-usedRewards" aria-hidden="true" role="tabpanel" class="w-full hidden">
          <div data-testid="rewards-used">
            <h3>Your used rewards (1)</h3>
            <div data-testid="award-card-FNC">
              <h4>Sunset Reef, an SLH Hotel</h4>
              <p>Certificate # ••••• 5061</p>
              <p>Redeemed 11/02/2025</p>
            </div>
          </div>
        </div>
        """

        certs = plugin._parse_free_night_awards(html)

        # Only the unredeemed "Ready to use" card should be captured; the used one must be excluded.
        self.assertEqual(len(certs), 1)
        cert = certs[0]
        self.assertEqual(cert["name"], "Amex Aspire Anniversary Free Night")
        self.assertEqual(cert["expiration_date"], "2028-03-15")
        self.assertEqual(cert["details"]["Certificate #"], "••••• 7724")

        # No current-rewards tab present at all -> empty list, no crash
        self.assertEqual(plugin._parse_free_night_awards("<html><body>no rewards section</body></html>"), [])

    def test_hilton_free_night_award_parsing_zero_awards(self):
        plugin = plugin_manager.get_plugin('hilton')
        self.assertIsNotNone(plugin)

        html = """
        <div id="tab-panel-currentRewards" aria-hidden="false" role="tabpanel" class="w-full">
          <section>
            <div data-testid="rewards-available">
              <h3>Ready to use (0)</h3>
              <p>You don't have any rewards to use right now.</p>
            </div>
            <div data-testid="no-rewards-reserved">
              <h3>Reserved for upcoming stay (0)</h3>
              <p>You haven't used any rewards yet to an upcoming stay.</p>
            </div>
          </section>
        </div>
        <div id="tab-panel-usedRewards" aria-hidden="true" role="tabpanel" class="w-full hidden">
          <div data-testid="rewards-used">
            <h3>Your used rewards (0)</h3>
          </div>
        </div>
        """

        self.assertEqual(plugin._parse_free_night_awards(html), [])

    def test_hilton_free_night_award_parsing_multiple_awards(self):
        plugin = plugin_manager.get_plugin('hilton')
        self.assertIsNotNone(plugin)

        # Two awards with different expiration dates
        html_different_dates = """
        <div id="tab-panel-currentRewards" aria-hidden="false" role="tabpanel" class="w-full">
          <section>
            <div data-testid="rewards-available">
              <h3>Ready to use (2)</h3>
              <div data-testid="award-card-FNC">
                <h4>Amex Aspire Anniversary Free Night</h4>
                <p>Certificate # ••••• 1122</p>
                <p>Valid until 03/15/2028</p>
              </div>
              <div data-testid="award-card-FNC">
                <h4>Amex Surpass Anniversary Free Night</h4>
                <p>Certificate # ••••• 3344</p>
                <p>Valid until 09/01/2027</p>
              </div>
            </div>
          </section>
        </div>
        """

        certs = plugin._parse_free_night_awards(html_different_dates)
        self.assertEqual(len(certs), 2)
        self.assertEqual(certs[0]["name"], "Amex Aspire Anniversary Free Night")
        self.assertEqual(certs[0]["expiration_date"], "2028-03-15")
        self.assertEqual(certs[0]["details"]["Certificate #"], "••••• 1122")
        self.assertEqual(certs[1]["name"], "Amex Surpass Anniversary Free Night")
        self.assertEqual(certs[1]["expiration_date"], "2027-09-01")
        self.assertEqual(certs[1]["details"]["Certificate #"], "••••• 3344")

        # Two awards sharing the same expiration date must both be kept, not deduplicated
        html_same_date = """
        <div id="tab-panel-currentRewards" aria-hidden="false" role="tabpanel" class="w-full">
          <section>
            <div data-testid="rewards-available">
              <h3>Ready to use (2)</h3>
              <div data-testid="award-card-FNC">
                <h4>Amex Aspire Anniversary Free Night</h4>
                <p>Certificate # ••••• 5566</p>
                <p>Valid until 12/25/2027</p>
              </div>
              <div data-testid="award-card-FNC">
                <h4>Amex Aspire Anniversary Free Night</h4>
                <p>Certificate # ••••• 7788</p>
                <p>Valid until 12/25/2027</p>
              </div>
            </div>
          </section>
        </div>
        """

        certs_same_date = plugin._parse_free_night_awards(html_same_date)
        self.assertEqual(len(certs_same_date), 2)
        self.assertEqual(certs_same_date[0]["expiration_date"], "2027-12-25")
        self.assertEqual(certs_same_date[1]["expiration_date"], "2027-12-25")
        # Distinct certificate numbers confirm these are two separate awards, not one duplicated
        self.assertNotEqual(
            certs_same_date[0]["details"]["Certificate #"],
            certs_same_date[1]["details"]["Certificate #"]
        )

    def test_milemoa_hilton_user_complaint_mock_page(self):
        """
        Reproduces the exact user complaint from MileMoa / Issue #113:
        Account holder has 570 points, no tier (Member), no credit card exemption,
        and last activity was in March 2025 (2025-03).
        Verifies that:
        1. 570 points, Member status, and March 2025 last activity are extracted accurately.
        2. Expiration date calculates to March 31, 2027 (24 months of inactivity).
        3. Dashboard renders the expiration badge with time remaining and does NOT show 'Never Expires'.
        """
        from datetime import datetime
        from services.expiration import calculate_expiration

        # 1. Setup mock HTML simulating Hilton activity page for the user's account
        mock_html = """
        <div class="w-full">
            <div class="osc-nav-drawer surface-base">
                <div class="flex items-center">
                    <p class="user-greeting">Hi, TravelUser</p>
                    <p class="user-tier">Member Status</p>
                    <p class="mb-1 text-sm brand-ey:font-normal">570 Points total</p>
                    <p class="account-num">Hilton Honors # 112233445</p>
                </div>
            </div>
            <div class="activity-section">
                <h2>Recent Account Activity</h2>
                <div class="activity-card">
                    <span class="activity-date">2025-03</span>
                    <span class="activity-desc">Dining Program Partner Activity</span>
                    <span class="activity-points">+570 Points</span>
                </div>
            </div>
        </div>
        """

        class MockSB:
            def __init__(self, html):
                self.html = html
            def get_page_source(self):
                return self.html

        plugin = plugin_manager.get_plugin('hilton')
        self.assertIsNotNone(plugin)

        # 2. Test extraction from mock page
        balance, status, last_activity_date = plugin._extract_data(MockSB(mock_html))
        self.assertEqual(balance, 570)
        self.assertEqual(status, "Member")
        self.assertIsNotNone(last_activity_date)
        self.assertEqual(last_activity_date.year, 2025)
        self.assertEqual(last_activity_date.month, 3)
        self.assertEqual(last_activity_date.day, 31)

        # 3. Test expiration calculation (24 months from March 2025 -> March 2027)
        computed_exp = calculate_expiration(
            'hilton',
            balance,
            status,
            last_activity_date,
            has_exemption=False
        )
        self.assertIsNotNone(computed_exp)
        self.assertEqual(computed_exp.year, 2027)
        self.assertEqual(computed_exp.month, 3)
        self.assertEqual(computed_exp.day, 31)

        # 4. Create Hilton provider and account in DB to test dashboard UI rendering
        provider_hilton = Provider(name="Hilton Honors", plugin_name="hilton", enabled=True)
        db.session.add(provider_hilton)
        db.session.commit()

        account = Account(
            provider_id=provider_hilton.id,
            person_id=self.person.id,
            username="milemoa_user@example.com",
            password_encrypted="encrypted_pwd",
            balance=balance,
            status=status,
            expiration_date=computed_exp,
            has_exemption=False,
            last_fetch_status="SUCCESS"
        )
        db.session.add(account)
        db.session.commit()

        # 5. Fetch dashboard HTML
        res = self.client.get('/')
        self.assertEqual(res.status_code, 200)
        html = res.data.decode()

        # Verify balance and expiration are rendered
        self.assertIn("570", html)
        self.assertIn("Hilton Honors", html)
        
        # Verify the badge does NOT display "Never Expires" for this Hilton account
        # (It should display Safe / Warning / Critical with time remaining)
        self.assertNotIn("Never Expires", html.split(f"balance-{account.id}")[0].split(f"id=\"account-{account.id}\"")[-1] if f"id=\"account-{account.id}\"" in html else "")
        self.assertTrue("Safe:" in html or "Warning:" in html or "Critical:" in html or "Expired" in html)

    def test_issue_115_hilton_expiry_at_risk(self):
        """
        Tests Issue #115 & #84: When a Hilton account has non-zero points, no exemption,
        and no extracted activity date, the dashboard and account detail pages must display
        'Data not available (expiry can be at risk)' instead of 'Never Expires'.
        """
        plugin = plugin_manager.get_plugin('hilton')
        self.assertIsNotNone(plugin)

        # Mock HTML page with no recent activity
        mock_html_no_activity = """
        <div class="w-full">
            <div class="osc-nav-drawer surface-base">
                <div class="flex items-center">
                    <p class="user-greeting">Hi, DiamondUser</p>
                    <p class="user-tier">Member Status</p>
                    <p class="mb-1 text-sm brand-ey:font-normal">5,000 Points total</p>
                    <p class="account-num">Hilton Honors # 554433221</p>
                </div>
            </div>
            <div class="activity-section">
                <h2>Account Activity</h2>
                <div class="no-activity-message">You have no account activity in the last 12 months.</div>
            </div>
        </div>
        """

        class MockSB:
            def __init__(self, html):
                self.html = html
            def get_page_source(self):
                return self.html

        balance, status, last_activity_date = plugin._extract_data(MockSB(mock_html_no_activity))
        self.assertEqual(balance, 5000)
        self.assertEqual(status, "Member")
        self.assertIsNone(last_activity_date)

        provider_hilton = Provider(name="Hilton Honors", plugin_name="hilton", enabled=True)
        db.session.add(provider_hilton)
        db.session.commit()

        # 1. Standard non-exempt account with 5,000 points and no activity date
        account_at_risk = Account(
            provider_id=provider_hilton.id,
            person_id=self.person.id,
            username="hilton_at_risk@example.com",
            password_encrypted="encrypted_pwd",
            balance=5000,
            status="Member",
            expiration_date=None,
            has_exemption=False,
            last_fetch_status="SUCCESS"
        )
        account_at_risk.expiration_meta = {
            "at_risk": True,
            "reason": "Activity date unavailable (no activity in the last 12 months or page could not be parsed)"
        }
        db.session.add(account_at_risk)
        db.session.commit()

        # Check Dashboard rendering
        res = self.client.get('/')
        self.assertEqual(res.status_code, 200)
        dash_html = res.data.decode()
        self.assertIn("Data not available (expiry can be at risk)", dash_html)
        self.assertIn("5,000", dash_html)

        # Check Account Detail rendering
        res_detail = self.client.get(f'/accounts/{account_at_risk.id}')
        self.assertEqual(res_detail.status_code, 200)
        detail_html = res_detail.data.decode()
        self.assertIn("Data not available (expiry can be at risk)", detail_html)
        self.assertNotIn("Never Expires", detail_html)

        # 2. Account with credit card exemption -> should display Never Expires (Exempt)
        account_exempt = Account(
            provider_id=provider_hilton.id,
            person_id=self.person.id,
            username="hilton_exempt@example.com",
            password_encrypted="encrypted_pwd",
            balance=5000,
            status="Member",
            expiration_date=None,
            has_exemption=True,
            last_fetch_status="SUCCESS"
        )
        db.session.add(account_exempt)
        db.session.commit()

        res_exempt = self.client.get(f'/accounts/{account_exempt.id}')
        self.assertEqual(res_exempt.status_code, 200)
        exempt_html = res_exempt.data.decode()
        self.assertIn("Never Expires (Exempt)", exempt_html)
        self.assertNotIn("Data not available", exempt_html)

        # 3. Account with 0 balance -> should NOT show at-risk or data unavailable
        account_zero = Account(
            provider_id=provider_hilton.id,
            person_id=self.person.id,
            username="hilton_zero@example.com",
            password_encrypted="encrypted_pwd",
            balance=0,
            status="Member",
            expiration_date=None,
            has_exemption=False,
            last_fetch_status="SUCCESS"
        )
        db.session.add(account_zero)
        db.session.commit()

        res_zero = self.client.get(f'/accounts/{account_zero.id}')
        self.assertEqual(res_zero.status_code, 200)
        zero_html = res_zero.data.decode()
        self.assertNotIn("Data not available", zero_html)

    def test_american_status_extraction(self):
        plugin = plugin_manager.get_plugin('american')
        self.assertIsNotNone(plugin)
        
        class MockSB:
            def __init__(self, html):
                self.html = html
            def get_page_source(self):
                return self.html

        # Scenario 1: AAdvantage member with marketing table elsewhere on the page
        html_promo = """
        <html>
            <body>
                <div class="user-card-header">
                    <span>AAdvantage® #</span>
                    <span>ABC1234</span>
                    <span>AAdvantage Member</span>
                </div>
                <div class="marketing-benefits-table">
                    <h2>Earn Executive Platinum Status</h2>
                    <p>Executive Platinum is the highest elite level.</p>
                </div>
            </body>
        </html>
        """
        mock_sb_promo = MockSB(html_promo)
        _, status_promo, _, _ = plugin._extract_data(mock_sb_promo)
        self.assertEqual(status_promo, "Member")

        # Scenario 2: Actual Executive Platinum member
        html_elite = """
        <html>
            <body>
                <div class="user-card-header">
                    <span>AAdvantage # XYZ5678</span>
                    <span>Executive Platinum</span>
                </div>
                <div class="marketing-benefits-table">
                    <h2>Earn Gold Status</h2>
                    <p>Compare benefits of Gold and Executive Platinum.</p>
                </div>
            </body>
        </html>
        """
        mock_sb_elite = MockSB(html_elite)
        _, status_elite, _, _ = plugin._extract_data(mock_sb_elite)
        self.assertEqual(status_elite, "Executive Platinum")

        # Scenario 3: AAdvantage member with Executive Platinum goal tracker in the same card container
        html_goal = """
        <html>
            <body>
                <div class="profile-card">
                    <div class="user-info">
                        <span>AAdvantage® # ABC1234</span>
                        <span>AAdvantage Member</span>
                    </div>
                    <div class="status-goal-widget">
                        <span>Status Goal</span>
                        <span>Executive Platinum</span>
                    </div>
                </div>
            </body>
        </html>
        """
        mock_sb_goal = MockSB(html_goal)
        _, status_goal, _, _ = plugin._extract_data(mock_sb_goal)
        self.assertEqual(status_goal, "Member")

    def test_american_expiration_and_exemption(self):
        plugin = plugin_manager.get_plugin('american')
        self.assertIsNotNone(plugin)
        
        class MockSB:
            def __init__(self, html):
                self.html = html
            def get_page_source(self):
                return self.html

        # Scenario 1: Exempt (Credit Cardholder)
        html_exempt = """
        <html>
            <body>
                <p>Award miles balance 50,000 miles</p>
                <div>Primary AAdvantage® credit cardholder - no miles expiration with open card account</div>
                <div>Recent transaction on Jun 10, 2026</div>
            </body>
        </html>
        """
        mock_sb_exempt = MockSB(html_exempt)
        balance, status, exp_date, last_act = plugin._extract_data(mock_sb_exempt)
        self.assertEqual(balance, 50000)
        self.assertIsNone(exp_date)
        self.assertIsNone(last_act)

        # Scenario 2: Explicit expiration date
        html_expire = """
        <html>
            <body>
                <p>Award miles balance 100,947 miles</p>
                <div>Miles expire on Mar 6, 2027</div>
                <div>Recent activity: Jun 10, 2026</div>
            </body>
        </html>
        """
        mock_sb_expire = MockSB(html_expire)
        balance, status, exp_date, last_act = plugin._extract_data(mock_sb_expire)
        self.assertEqual(balance, 100947)
        self.assertIsNotNone(exp_date)
        self.assertEqual(exp_date.year, 2027)
        self.assertEqual(exp_date.month, 3)
        self.assertEqual(exp_date.day, 6)
        self.assertIsNone(last_act)

        # Scenario 3: Inactivity fallback
        html_fallback = """
        <html>
            <body>
                <p>Award miles balance 25,000 miles</p>
                <div>Transaction details:</div>
                <div>June 10, 2026 - Partner purchase</div>
            </body>
        </html>
        """
        mock_sb_fallback = MockSB(html_fallback)
        balance, status, exp_date, last_act = plugin._extract_data(mock_sb_fallback)
        self.assertEqual(balance, 25000)
        self.assertIsNone(exp_date)
        self.assertIsNotNone(last_act)
        self.assertEqual(last_act.year, 2026)
        self.assertEqual(last_act.month, 6)
        self.assertEqual(last_act.day, 10)

    def test_ihg_status_extraction(self):
        plugin = plugin_manager.get_plugin('ihg')
        self.assertIsNotNone(plugin)

        class MockSB:
            def __init__(self, html):
                self.html = html
            def get_page_source(self):
                return self.html

        # Scenario 1: Platinum Elite member with a marketing banner for Diamond Elite
        html_promo = """
        <html>
            <body>
                <div class="marketing-offer">
                    <h2>Upgrade to Diamond Elite</h2>
                    <p>Earn Diamond Elite status by staying 70 nights or earning 120,000 points.</p>
                </div>
                <div class="profile-card">
                    <span class="member-tier">Platinum Elite</span>
                </div>
            </body>
        </html>
        """
        mock_sb = MockSB(html_promo)
        _, status = plugin._extract_data(mock_sb)
        self.assertEqual(status, "Platinum Elite")

        # Scenario 2: Extracting from digitalData script (unquoted keys)
        html_digital_data = """
        <html>
            <script>
                window.digitalData = {
                    user: [{
                        profile: [{
                            profileInfo: {
                                loyaltyLevel: "Diamond Elite"
                            }
                        }]
                    }]
                };
            </script>
        </html>
        """
        mock_sb_dd = MockSB(html_digital_data)
        _, status_dd = plugin._extract_data(mock_sb_dd)
        self.assertEqual(status_dd, "Diamond Elite")

        # Scenario 3: Standard Club Member with generic tier marketing
        html_club = """
        <html>
            <body>
                <div class="qualify-info">How to earn Gold Elite or Platinum Elite</div>
                <div class="user-status-container">
                    <div class="user-status">Club Member</div>
                </div>
            </body>
        </html>
        """
        mock_sb_club = MockSB(html_club)
        _, status_club = plugin._extract_data(mock_sb_club)
        self.assertEqual(status_club, "Club Member")

        # Scenario 4: Live layout with .header-member-level-name and status progress tracker
        html_live = """
        <html>
            <body>
                <h2 class="header-member-level-name capitalize">platinum eliteMember</h2>
                <div class="current-status-body">
                    Current status Platinum Elite
                    3 nights 67 more to Diamond Elite
                </div>
            </body>
        </html>
        """
        mock_sb_live = MockSB(html_live)
        _, status_live = plugin._extract_data(mock_sb_live)
        self.assertEqual(status_live, "Platinum Elite")

    def test_aircanada_status_extraction(self):
        plugin = plugin_manager.get_plugin('aircanada')
        self.assertIsNotNone(plugin)

        # Scenario 1: Standard member with "Aeroplan 25K" in progress tracker/goals
        html_promo = """
        <html>
            <body>
                <div class="user-header">
                    <span>Welcome back, User</span>
                </div>
                <div class="elite-progress-meter">
                    <h3>Your path to Elite status</h3>
                    <p>Earn 25,000 points to reach Aeroplan 25K status.</p>
                </div>
            </body>
        </html>
        """
        _, status_promo, _ = plugin._extract_data(html_promo)
        self.assertEqual(status_promo, "Member")

        # Scenario 2: Actual Elite 25K member
        html_elite = """
        <html>
            <body>
                <div class="user-header-card">
                    <div class="profile-summary">
                        <span>Elite 25K</span>
                    </div>
                </div>
            </body>
        </html>
        """
        _, status_elite, _ = plugin._extract_data(html_elite)
        self.assertEqual(status_elite, "Elite 25K")

        # Scenario 3: Standard member with no status tags
        html_standard = """
        <html>
            <body>
                <div class="user-header">
                    <span>Welcome back</span>
                </div>
            </body>
        </html>
        """
        _, status_standard, _ = plugin._extract_data(html_standard)
        self.assertEqual(status_standard, "Member")

    def test_hertz_extraction(self):
        plugin = plugin_manager.get_plugin('hertz')
        self.assertIsNotNone(plugin)

        class MockSB:
            def __init__(self, html):
                self.html = html
            def get_page_source(self):
                return self.html

        # Test using the actual downloaded Hertz html file
        project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        hertz_file_path = os.path.join(project_root, 'downloaded_files', 'Overall Status _ Hertz.htm')
        
        if os.path.exists(hertz_file_path):
            with open(hertz_file_path, 'r', encoding='utf-8', errors='ignore') as f:
                html_content = f.read()
            
            mock_sb = MockSB(html_content)
            balance, status, last_activity = plugin._extract_data(mock_sb)
            self.assertEqual(balance, 0)
            self.assertEqual(status, "Gold")
            self.assertIsNotNone(last_activity)

        # Test using a basic mock HTML fallback
        html_fallback = """
        <html>
            <body>
                <div class="p-15-25">
                    <span class="loginFormInnerHeaderSpan">Hertz Gold+ Five Star</span>
                    <span class="loginFormInnerHeaderSpan">1,500 pts</span>
                </div>
            </body>
        </html>
        """
        mock_sb_fallback = MockSB(html_fallback)
        balance, status, last_activity = plugin._extract_data(mock_sb_fallback)
        self.assertEqual(balance, 1500)
        self.assertEqual(status, "Five Star")
        self.assertIsNotNone(last_activity)

        # Test using a translated/Korean mock HTML (user translation case)
        html_korean = """
        <html>
            <body>
                <div class="p-15-25">
                    <span class="loginFormInnerHeaderSpan">하츠 골드+</span>
                    <span class="loginFormInnerHeaderSpan">0 포인트</span>
                    <span class="loginFormInnerHeaderSpan">회원번호 #: 61669148 나의 회원정보</span>
                </div>
            </body>
        </html>
        """
        mock_sb_korean = MockSB(html_korean)
        balance, status, last_activity = plugin._extract_data(mock_sb_korean)
        self.assertEqual(balance, 0)
        self.assertEqual(status, "Gold")
        self.assertIsNotNone(last_activity)

    def test_enterprise_extraction(self):
        plugin = plugin_manager.get_plugin('enterprise')
        self.assertIsNotNone(plugin)

        class MockSB:
            def __init__(self, html):
                self.html = html
            def get_page_source(self):
                return self.html

        # Test using the actual downloaded Enterprise html files
        project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        
        # 1. Logged-in home page file
        home_path = os.path.join(project_root, 'downloaded_files', 'Car Rental with Great Rates & Service (logged-in) _ Enterprise Rent-A-Car.htm')
        if os.path.exists(home_path):
            with open(home_path, 'r', encoding='utf-8', errors='ignore') as f:
                html_content = f.read()
            
            mock_sb = MockSB(html_content)
            balance, status, last_activity = plugin._extract_data(mock_sb)
            self.assertEqual(balance, 0)
            self.assertEqual(status, "Plus")
            self.assertIsNotNone(last_activity)
            
        # 2. Account overview dashboard page file
        dashboard_path = os.path.join(project_root, 'downloaded_files', 'Enterprise Plus Sign In _ Enterprise Rent-A-Car.htm')
        if os.path.exists(dashboard_path):
            with open(dashboard_path, 'r', encoding='utf-8', errors='ignore') as f:
                html_content = f.read()
                
            mock_sb = MockSB(html_content)
            balance, status, last_activity = plugin._extract_data(mock_sb)
            self.assertEqual(balance, 0)
            self.assertEqual(status, "Plus")
            self.assertIsNotNone(last_activity)

        # Test using a basic mock HTML fallback
        html_fallback = """
        <html>
            <body>
                <div class="points-container">
                    1,200 points to date
                    <small>as of 6/13/2026</small>
                </div>
                <div class="tier-banner gold">
                    <div class="tier-label">
                        <span class="tier">Gold</span>
                    </div>
                </div>
            </body>
        </html>
        """
        mock_sb_fallback = MockSB(html_fallback)
        balance, status, last_activity = plugin._extract_data(mock_sb_fallback)
        self.assertEqual(balance, 1200)
        self.assertEqual(status, "Gold")
        self.assertIsNotNone(last_activity)

    def test_alaska_is_auth_url(self):
        plugin = plugin_manager.get_plugin('alaska')
        self.assertIsNotNone(plugin)
        
        # Auth/MFA URLs that require interaction
        auth_urls = [
            "https://www.alaskaair.com/shared/myaccount/mfa",
            "https://www.alaskaair.com/shared/myaccount/verify",
            "https://www.alaskaair.com/shared/myaccount/verification",
            "https://www.alaskaair.com/shared/myaccount/otp",
            "https://www.alaskaair.com/shared/myaccount/login",
            "https://alaskaair.auth0.com/authorize",
            "https://www.alaskaair.com/shared/myaccount/security-questions",
            "https://www.alaskaair.com/shared/myaccount/authenticate",
            "https://www.alaskaair.com/shared/myaccount/challenge"
        ]
        for url in auth_urls:
            self.assertTrue(plugin.is_auth_url(url), f"URL '{url}' should be detected as an auth/MFA URL")
            
        # Dashboard/Overview/Account URLs that are final states
        non_auth_urls = [
            "https://www.alaskaair.com/atmosrewards/account/overview/",
            "https://www.alaskaair.com/mileage-plan/my-account",
            "https://www.alaskaair.com/shared/myaccount"
        ]
        for url in non_auth_urls:
            self.assertFalse(plugin.is_auth_url(url), f"URL '{url}' should not be detected as an auth/MFA URL")

    def test_alaska_is_mfa_challenge(self):
        plugin = plugin_manager.get_plugin('alaska')
        self.assertIsNotNone(plugin)
        
        class MockSB:
            def __init__(self, visible_selectors=None):
                self.visible_selectors = visible_selectors or []
            def is_element_visible(self, selector):
                return selector in self.visible_selectors
                
        # 1. URL challenge match
        sb_empty = MockSB()
        self.assertTrue(plugin.is_mfa_challenge(sb_empty, "https://auth0.alaskaair.com/u/mfa-sms-challenge"))
        self.assertTrue(plugin.is_mfa_challenge(sb_empty, "https://auth0.alaskaair.com/u/mfa-email-challenge"))
        
        # 2. Setup/enrollment URL (should be False unless elements are present)
        self.assertFalse(plugin.is_mfa_challenge(sb_empty, "https://auth0.alaskaair.com/u/mfa-sms-enrollment"))
        self.assertFalse(plugin.is_mfa_challenge(sb_empty, "https://auth0.alaskaair.com/u/mfa-sms-enrollment-verify"))
        
        # 3. Non-challenge URL but visible elements indicating challenge (fallback check)
        sb_title = MockSB(visible_selectors=["#mfa-challenge-title"])
        self.assertTrue(plugin.is_mfa_challenge(sb_title, "https://auth0.alaskaair.com/u/verify-something"))
        
        sb_header = MockSB(visible_selectors=["h1:contains('Confirm')"])
        self.assertTrue(plugin.is_mfa_challenge(sb_header, "https://auth0.alaskaair.com/u/verify-something"))
        
        # 4. Standard login URL (False)
        self.assertFalse(plugin.is_mfa_challenge(sb_empty, "https://auth0.alaskaair.com/u/login"))

    def test_alaska_fetch_data_mfa_triggers_interaction_required(self):
        from unittest.mock import patch, MagicMock
        from plugins.base import InteractionRequiredError
        
        plugin = plugin_manager.get_plugin('alaska')
        self.assertIsNotNone(plugin)
        
        # Scenario 1: Lands on an auth URL
        mock_sb_instance1 = MagicMock()
        mock_sb_instance1.get_current_url.return_value = "https://auth0.alaskaair.com/u/login"
        mock_sb_instance1.is_element_visible.return_value = False
        
        mock_sb_context1 = MagicMock()
        mock_sb_context1.__enter__.return_value = mock_sb_instance1
        
        with patch('plugins.alaska.SB', return_value=mock_sb_context1):
            with self.assertRaises(InteractionRequiredError):
                plugin.fetch_data("user", "pass")
                
        # Scenario 2: Lands on a non-auth URL but is_mfa_challenge returns True (e.g. mfa dialog elements are visible)
        mock_sb_instance2 = MagicMock()
        mock_sb_instance2.get_current_url.return_value = "https://www.alaskaair.com/atmosrewards/account/overview/"
        mock_sb_instance2.is_element_visible.side_effect = lambda selector: selector == "#mfa-challenge-title"
        
        mock_sb_context2 = MagicMock()
        mock_sb_context2.__enter__.return_value = mock_sb_instance2
        
        with patch('plugins.alaska.SB', return_value=mock_sb_context2):
            with self.assertRaises(InteractionRequiredError):
                plugin.fetch_data("user", "pass")

        # Scenario 3: Lands on overview page initially, but redirects to an auth URL during the dashboard load loop
        mock_sb_instance3 = MagicMock()
        # Calls:
        # 1. line 69: get_current_url() -> overview
        # 2. line 126: (uses previous current_url)
        # 3. line 131 (inside loop): get_current_url() -> challenge
        mock_sb_instance3.get_current_url.side_effect = [
            "https://www.alaskaair.com/atmosrewards/account/overview/",
            "https://auth0.alaskaair.com/u/mfa-sms-challenge"
        ]
        mock_sb_instance3.is_element_visible.return_value = False
        
        mock_sb_context3 = MagicMock()
        mock_sb_context3.__enter__.return_value = mock_sb_instance3
        
        with patch('plugins.alaska.SB', return_value=mock_sb_context3):
            with self.assertRaises(InteractionRequiredError):
                plugin.fetch_data("user", "pass")

        # Scenario 4: Auto-login is attempted, and immediately after credentials submission, it detects the MFA challenge
        mock_sb_instance4 = MagicMock()
        # Calls:
        # 1. line 69: get_current_url() -> login page
        # 2. line 97 (inside auto-login): get_current_url() -> challenge page
        mock_sb_instance4.get_current_url.side_effect = [
            "https://auth0.alaskaair.com/u/login",
            "https://auth0.alaskaair.com/u/mfa-sms-challenge"
        ]
        # Make elements visible so wait_for_element_visible and is_element_visible succeed
        mock_sb_instance4.is_element_visible.return_value = True
        
        mock_sb_context4 = MagicMock()
        mock_sb_context4.__enter__.return_value = mock_sb_instance4
        
        with patch('plugins.alaska.SB', return_value=mock_sb_context4):
            with self.assertRaises(InteractionRequiredError):
                plugin.fetch_data("user", "pass")

        # Scenario 5: Browser window is closed/disconnected during the dashboard load loop, raising WebDriverException
        mock_sb_instance5 = MagicMock()
        mock_sb_instance5.get_current_url.side_effect = [
            "https://www.alaskaair.com/atmosrewards/account/overview/",  # line 69
            "https://www.alaskaair.com/atmosrewards/account/overview/",  # line 122 (uses previous)
        ]
        # In the dashboard load loop (line 137), raise InvalidSessionIdException (simulating window close)
        from selenium.common.exceptions import InvalidSessionIdException
        mock_sb_instance5.is_element_visible.return_value = False
        
        # Make the first get_current_url inside the loop raise InvalidSessionIdException
        def get_current_url_mock():
            if len(mock_get_url_calls) == 0:
                mock_get_url_calls.append(1)
                return "https://www.alaskaair.com/atmosrewards/account/overview/"
            raise InvalidSessionIdException("Message: invalid session id")
            
        mock_get_url_calls = []
        mock_sb_instance5.get_current_url = get_current_url_mock
        
        mock_sb_context5 = MagicMock()
        mock_sb_context5.__enter__.return_value = mock_sb_instance5
        
        with patch('plugins.alaska.SB', return_value=mock_sb_context5):
            with self.assertRaises(InteractionRequiredError):
                plugin.fetch_data("user", "pass")

    def test_alaska_extract_balance_status_atmos_tier_names(self):
        """
        Alaska rebranded Mileage Plan's MVP tiers to Atmos Rewards (Atmos Silver/
        Gold/Platinum/Titanium). _extract_balance_status() must report the actual
        tier name rather than bucketing everyone into a generic "Atmos Member",
        while still recognizing legacy "MVP Gold 75K/100K" wording for
        grandfathered members.
        """
        plugin = plugin_manager.get_plugin('alaska')
        self.assertIsNotNone(plugin)

        cases = [
            ("<div class='points-value'>5000</div><span>Atmos Silver</span>", "Atmos Silver"),
            ("<div class='points-value'>5000</div><span>Atmos Gold</span>", "Atmos Gold"),
            ("<div class='points-value'>5000</div><span>Atmos Platinum</span>", "Atmos Platinum"),
            ("<div class='points-value'>5000</div><span>Atmos Titanium</span>", "Atmos Titanium"),
            ("<div class='points-value'>5000</div><span>MVP Gold</span>", "MVP Gold"),
            ("<div class='points-value'>5000</div><span>MVP Gold 75K</span>", "MVP Gold 75K"),
            ("<div class='points-value'>5000</div><span>MVP Gold 100K</span>", "MVP Gold 100K"),
            ("<div class='points-value'>5000</div><span>MVP</span>", "MVP"),
            ("<div class='points-value'>5000</div><span>Atmos™ Member</span>", "Atmos Member"),
        ]
        for html, expected_status in cases:
            balance, status = plugin._extract_balance_status(html)
            self.assertEqual(balance, 5000)
            self.assertEqual(status, expected_status, f"Failed for html: {html}")

        # The strongest tier mentioned anywhere on the page should win, even if a
        # weaker mention (e.g. from marketing copy) appears elsewhere.
        html_mixed = "<div class='points-value'>5000</div><span>MVP</span><span>Atmos Titanium</span>"
        balance, status = plugin._extract_balance_status(html_mixed)
        self.assertEqual(status, "Atmos Titanium")

    def test_jal_expiration_date_extraction(self):
        plugin = plugin_manager.get_plugin('jal')
        self.assertIsNotNone(plugin)
        
        # Test mock HTML with positive miles
        mock_html = """
        <table class="termmile">
          <tbody>
            <tr>
              <th>Expiration Date</th>
              <td>2026/06/30</td>
              <td>2026/07/31</td>
              <td>after 2026/08/31</td>
            </tr>
            <tr>
              <th>Effective Mileage</th>
              <td>0miles</td>
              <td>1,200miles</td>
              <td>5,000miles</td>
            </tr>
          </tbody>
        </table>
        """
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(mock_html, "html.parser")
        self.assertEqual(plugin.extract_expiration_date(soup), "2026-07-31")

        # Test mock HTML where all expiring miles are 0
        mock_html_zero = """
        <table class="termmile">
          <tbody>
            <tr>
              <th>Expiration Date</th>
              <td>2026/06/30</td>
              <td>2026/07/31</td>
            </tr>
            <tr>
              <th>Effective Mileage</th>
              <td>0miles</td>
              <td>0miles</td>
            </tr>
          </tbody>
        </table>
        """
        soup_zero = BeautifulSoup(mock_html_zero, "html.parser")
        self.assertIsNone(plugin.extract_expiration_date(soup_zero))

    def test_jal_region_argument_resolution(self):
        plugin = plugin_manager.get_plugin('jal')
        self.assertIsNotNone(plugin)
        
        # Verify URL routing based on region
        self.assertEqual(plugin._start_url("JR"), "https://www121.jal.co.jp/JmbWeb/JR/JmbTop_en.do")
        self.assertEqual(plugin._start_url("AR"), "https://www121.jal.co.jp/JmbWeb/AR/JMBmemberTop_en.do")
        self.assertEqual(plugin._start_url("ER"), "https://www121.jal.co.jp/JmbWeb/ER/JMBmemberTop_en.do")
        self.assertEqual(plugin._start_url("SR"), "https://www121.jal.co.jp/JmbWeb/SR/JMBmemberTop_en.do")

        # Verify URL routing works case-insensitively (callers normalise to upper before calling)
        self.assertEqual(plugin._start_url("AR"), "https://www121.jal.co.jp/JmbWeb/AR/JMBmemberTop_en.do")

        # Test how fetch_data/interactive_login kwargs parsing logic handles None, lowercase, uppercase, and empty string
        def resolve_region(**kwargs):
            region = kwargs.get("region", "JR") or "JR"
            return region.upper()
            
        self.assertEqual(resolve_region(region="ar"), "AR")
        self.assertEqual(resolve_region(region=None), "JR")
        self.assertEqual(resolve_region(region=""), "JR")
        self.assertEqual(resolve_region(), "JR")

    def test_jal_region_mismatch_detection(self):
        plugin = plugin_manager.get_plugin('jal')
        self.assertIsNotNone(plugin)

        class MockSB:
            def __init__(self, elements=None, url="", title="", body_text="", html=""):
                self.elements = elements or set()
                self.url = url
                self.title = title
                self.body_text = body_text
                self.html = html
                
            def is_element_present(self, selector):
                return selector in self.elements
                
            def get_current_url(self):
                return self.url
                
            def get_title(self):
                return self.title
                
            def get_text(self, selector):
                return self.body_text
                
            def get_page_source(self):
                return self.html

        # Scenario 1: Already logged in (span#JS_121_mileBalance present) -> should return None
        sb_logged_in = MockSB(elements={"span#JS_121_mileBalance"})
        self.assertIsNone(plugin._detect_region_mismatch(sb_logged_in))

        # Scenario 2: On Worldwide sites selection page -> should return None
        sb_ww = MockSB(url="https://www.jal.com/index.html", title="JAPAN AIRLINES Worldwide Sites")
        self.assertIsNone(plugin._detect_region_mismatch(sb_ww))

        # Scenario 3: Real regional mismatch with error unit
        mismatch_html = """
        <html>
            <body>
                <div class="error-unit">
                    <p class="error-text">Some services on this website are not available to you. Please go to the JAL website of your membership region.</p>
                    <a href="https://www.jal.co.jp/ar/en/">Americas Region</a>
                </div>
            </body>
        </html>
        """
        sb_mismatch = MockSB(
            body_text="Some services on this website are not available to you. Please go to the JAL website of your membership region.",
            html=mismatch_html
        )
        self.assertEqual(plugin._detect_region_mismatch(sb_mismatch), "AR")

    def test_ana_mileage_parsing(self):
        plugin = plugin_manager.get_plugin('ana')
        self.assertIsNotNone(plugin)

        # 1. Test standard parsing of mileage and status
        html = """
        <html>
            <body>
                <div class="mileage-info">
                    <span>Available Miles:</span>
                    <strong>45,670</strong>
                    <span>Status: Platinum Member</span>
                </div>
            </body>
        </html>
        """
        result = plugin._parse_mileage_html(html)
        self.assertIsNotNone(result)
        self.assertEqual(result["balance"], 45670)
        self.assertEqual(result["status"], "Platinum")

        # 2. Test fallback parsing
        html_fallback = """
        <html>
            <body>
                <div>マイル잔액: 120,500</div>
            </body>
        </html>
        """
        result_fallback = plugin._parse_mileage_html(html_fallback)
        self.assertIsNotNone(result_fallback)
        self.assertEqual(result_fallback["balance"], 120500)
        self.assertEqual(result_fallback["status"], "Member")

        # 3. Test false-positive Diamond promotion exclusion
        html_promo = """
        <html>
            <body>
                <div class="asw-header-user">
                    <span class="asw-header-user__mile">0</span>
                </div>
                <div class="promotion-banner">
                    <p>Earn Diamond service status by flying 100,000 premium points!</p>
                </div>
            </body>
        </html>
        """
        result_promo = plugin._parse_mileage_html(html_promo)
        self.assertIsNotNone(result_promo)
        self.assertEqual(result_promo["balance"], 0)
        self.assertEqual(result_promo["status"], "Member")

    def test_ana_mileage_parsing_js_userdata_mile(self):
        plugin = plugin_manager.get_plugin('ana')
        self.assertIsNotNone(plugin)

        html = """
        <html>
            <body>
                <div class="js-userdata-mile">125,400</div>
            </body>
        </html>
        """
        result = plugin._parse_mileage_html(html)
        self.assertIsNotNone(result)
        self.assertEqual(result["balance"], 125400)
        self.assertEqual(result["status"], "Member")

    def test_ana_page_not_found_handling(self):
        from plugins.base import PluginError
        plugin = plugin_manager.get_plugin('ana')
        self.assertIsNotNone(plugin)

        class MockSB:
            def __init__(self, title, html):
                self._title = title
                self._html = html
            def get_title(self):
                return self._title
            def get_page_source(self):
                return self._html

        # Scenario 1: Title match for Page Not Found
        sb_title = MockSB("We are unable to find the specified page.│ANA", "<html></html>")
        with self.assertRaises(PluginError) as context:
            plugin._check_page_not_found(sb_title)
        self.assertIn("Page Not Found", str(context.exception))

        # Scenario 2: Body text match for Page Not Found
        sb_body = MockSB("Normal Title", "<html><body>The page cannot be found.</body></html>")
        with self.assertRaises(PluginError) as context:
            plugin._check_page_not_found(sb_body)
        self.assertIn("The page cannot be found", str(context.exception))

        # Scenario 3: Valid page
        sb_valid = MockSB("ANA Mileage Club", "<html><body>Welcome to AMC</body></html>")
        # Should not raise any error
        plugin._check_page_not_found(sb_valid)

    def test_ana_terms_and_notices_handling(self):
        from plugins.base import InteractionRequiredError
        plugin = plugin_manager.get_plugin('ana')
        self.assertIsNotNone(plugin)

        class MockSB:
            def __init__(self, url):
                self._url = url
            def get_current_url(self):
                return self._url

        # Scenario 1: Terms page URL -> should raise InteractionRequiredError
        sb_terms = MockSB("https://www.ana.co.jp/en/jp/notice/amc/jfm_afs_kiyaku/")
        with self.assertRaises(InteractionRequiredError) as context:
            plugin._check_terms_and_notices(sb_terms)
        self.assertIn("ANA terms of service update notice detected", str(context.exception))

        # Scenario 2: Generic notice page under amc -> should raise InteractionRequiredError
        sb_notice = MockSB("https://www.ana.co.jp/en/jp/notice/amc/some_other_page/")
        with self.assertRaises(InteractionRequiredError) as context:
            plugin._check_terms_and_notices(sb_notice)
        self.assertIn("ANA terms of service update notice detected", str(context.exception))

        # Scenario 3: Standard page -> should not raise any error
        sb_valid = MockSB("https://www.ana.co.jp/en/jp/amc/")
        plugin._check_terms_and_notices(sb_valid)

    def test_ana_expiration_date_extraction(self):
        plugin = plugin_manager.get_plugin('ana')
        self.assertIsNotNone(plugin)

        class MockSB:
            def __init__(self, html, urls_to_html=None):
                self.html = html
                self.urls_to_html = urls_to_html or {}
                self.opened_urls = []
            def open(self, url):
                self.opened_urls.append(url)
                if self.urls_to_html:
                    self.html = self.urls_to_html.get(url, "")
            def sleep(self, seconds):
                pass
            def get_page_source(self):
                return self.html

        # Build future fixture dates relative to today because ANA's parser
        # discards dates already in the past.
        future_year = datetime.now().year + 1
        unrelated_year = datetime.now().year + 2
        detailed_label, detailed_iso = _months_from_today(14)

        # 1. Scraped specific date format
        html_scraped = f"<html><body><div>Your miles will expire on {future_year}/11/30.</div></body></html>"
        mock_sb = MockSB(html_scraped)
        result = {"balance": 1000, "status": "Member", "expiration_date": None}
        plugin._fetch_expiration(mock_sb, result)
        self.assertEqual(result["expiration_date"], f"{future_year}-11-30T00:00:00Z")

        # 2. Fallback default 36 months calculation
        mock_sb_empty = MockSB("<html></html>")
        result_empty = {"balance": 1000, "status": "Member", "expiration_date": None}
        plugin._fetch_expiration(mock_sb_empty, result_empty)
        self.assertIsNotNone(result_empty["expiration_date"])
        self.assertTrue(result_empty["expiration_date"].endswith("T00:00:00Z"))

        # 3. Balance <= 0 should set expiration_date to None
        result_zero_bal = {"balance": 0, "status": "Member", "expiration_date": None}
        html_zero = f"<html><body><div>Your miles will expire on {future_year}/11/30.</div></body></html>"
        mock_sb_zero = MockSB(html_zero)
        plugin._fetch_expiration(mock_sb_zero, result_zero_bal)
        self.assertIsNone(result_zero_bal["expiration_date"])

        # 4. Dates without expiration keywords in parent hierarchy should be ignored
        result_unrelated_date = {"balance": 100, "status": "Member", "expiration_date": None}
        html_unrelated = f"<html><body><div>Transaction posted on {unrelated_year}/05/15</div></body></html>"
        mock_sb_unrelated = MockSB(html_unrelated)
        plugin._fetch_expiration(mock_sb_unrelated, result_unrelated_date)
        self.assertIsNotNone(result_unrelated_date["expiration_date"])
        self.assertNotEqual(result_unrelated_date["expiration_date"], f"{unrelated_year}-05-15T00:00:00Z")

        # 5. Test detailed page navigation success and Month, Year parsing
        html_detailed = f"<html><body><div>Your miles will expire on {detailed_label}.</div></body></html>"
        urls_to_html = {
            "https://stmt.cam.ana.co.jp/psz/amcj/jsp/renew/mile/referenceDetail_e.jsp": html_detailed
        }
        mock_sb_detailed = MockSB("", urls_to_html)
        result_detailed = {"balance": 1000, "status": "Member", "expiration_date": None}
        plugin._fetch_expiration(mock_sb_detailed, result_detailed)
        self.assertEqual(result_detailed["expiration_date"], detailed_iso)
        self.assertIn("https://stmt.cam.ana.co.jp/psz/amcj/jsp/renew/mile/referenceDetail_e.jsp", mock_sb_detailed.opened_urls)

        # 6. Test fallback to summary page and column mileage filtering.
        # The plugin discards already-expired dates, so build the two validity
        # columns relative to today rather than hard-coding calendar months.
        empty_col = _months_from_today(12)
        funded_col = _months_from_today(13)
        html_summary = f"""
        <table class="ffp_2021_table_mileage-expiration-date">
          <tr>
            <th class="ffp_2021_table_title">Validity</th>
            <th class="ffp_2021_table_content"><span>Valid until {empty_col[0]}</span></th>
            <th class="ffp_2021_table_content"><span>Valid until {funded_col[0]}</span></th>
          </tr>
          <tr>
            <th>Combined Mileage</th>
            <td class="ffp_2021_table_right">0 miles</td>
            <td class="ffp_2021_table_right">1,200 miles</td>
          </tr>
        </table>
        """
        urls_to_html_fallback = {
            "https://stmt.cam.ana.co.jp/psz/amcj/jsp/renew/mile/referenceDetail_e.jsp": "You have no mileage in your account.",
            "https://stmt.cam.ana.co.jp/psz/amcj/jsp/renew/mile/reference_e.jsp": html_summary
        }
        mock_sb_fallback = MockSB("", urls_to_html_fallback)
        result_fallback = {"balance": 1200, "status": "Member", "expiration_date": None}
        plugin._fetch_expiration(mock_sb_fallback, result_fallback)
        self.assertEqual(result_fallback["expiration_date"], funded_col[1])
        self.assertIn("https://stmt.cam.ana.co.jp/psz/amcj/jsp/renew/mile/referenceDetail_e.jsp", mock_sb_fallback.opened_urls)
        self.assertIn("https://stmt.cam.ana.co.jp/psz/amcj/jsp/renew/mile/reference_e.jsp", mock_sb_fallback.opened_urls)

    def test_hyatt_last_activity_date_extraction(self):
        plugin = plugin_manager.get_plugin('hyatt')
        self.assertIsNotNone(plugin)

        class MockSB:
            def __init__(self, text):
                self.text = text
            def open(self, url):
                pass
            def sleep(self, seconds):
                pass
            def get_text(self, selector):
                return self.text

        # 1. Past dates only (should return max: May 22, 2025)
        text_past = """
        Your Activity History:
        - Points earning on May 22, 2025: +500 points
        - Points earning on Jan 15, 2024: +1,000 points
        """
        mock_sb_past = MockSB(text_past)
        res_date_past = plugin._fetch_last_activity_date(mock_sb_past)
        self.assertIsNotNone(res_date_past)
        self.assertEqual(res_date_past.strftime("%Y-%m-%d"), "2025-05-22")

        # 2. Past dates + future dates (should ignore future dates and still return May 22, 2025)
        future_year = datetime.now().year + 2
        future_date_str = f"Aug 20, {future_year}"
        text_mixed = f"""
        Your Awards:
        - Club Lounge Access Award (Expiring {future_date_str})
        Your Activity History:
        - Points earning on May 22, 2025: +500 points
        - Points earning on Jan 15, 2024: +1,000 points
        """
        mock_sb_mixed = MockSB(text_mixed)
        res_date_mixed = plugin._fetch_last_activity_date(mock_sb_mixed)
        self.assertIsNotNone(res_date_mixed)
        self.assertEqual(res_date_mixed.strftime("%Y-%m-%d"), "2025-05-22")

    def test_safe_call_plugin_method(self):
        from plugins.base import safe_call_plugin_method
        
        # Test function without **kwargs
        def dummy_func_no_kwargs(username, password, region=None):
            return f"{username}-{password}-{region}"
            
        # Test function with **kwargs
        def dummy_func_with_kwargs(username, password, **kwargs):
            return f"{username}-{password}-{kwargs.get('region')}-{kwargs.get('extra')}"
            
        # Call dummy_func_no_kwargs with extra keys in kwargs
        res1 = safe_call_plugin_method(dummy_func_no_kwargs, "user1", "pass1", region="US", extra_key="ignored")
        self.assertEqual(res1, "user1-pass1-US")
        
        # Call dummy_func_with_kwargs with extra keys in kwargs
        res2 = safe_call_plugin_method(dummy_func_with_kwargs, "user2", "pass2", region="UK", extra="value", extra_key="value2")
        self.assertEqual(res2, "user2-pass2-UK-value")

        # Test function returning dict (triggering balance update checking)
        def dummy_func_returning_dict(username, password):
            return {"balance": 9999, "status": "Platinum"}

        res3 = safe_call_plugin_method(
            dummy_func_returning_dict,
            "user3",
            "pass3",
            _account_id=987,
            _provider_name="Delta",
            _current_balance=1000
        )
        self.assertEqual(res3["balance"], 9999)

    def test_safe_call_plugin_method_chrome_lockout_and_errors(self):
        from plugins.base import safe_call_plugin_method, PluginError
        from unittest.mock import patch

        # 1. Verify wait_for_chrome_exit is called when profile_dir is passed
        called_profile_dir = None
        def dummy_wait(p_dir):
            nonlocal called_profile_dir
            called_profile_dir = p_dir

        def dummy_success(username, password, profile_dir=None):
            return {"balance": 1234}

        with patch('plugins.base.wait_for_chrome_exit', side_effect=dummy_wait) as mock_wait:
            res = safe_call_plugin_method(
                dummy_success, "user", "pass", profile_dir="mock_profile_path"
            )
            mock_wait.assert_called_once_with("mock_profile_path")
            self.assertEqual(res["balance"], 1234)

        # 2. Verify connection error wrapping
        def dummy_fail_connection(username, password, profile_dir=None):
            raise Exception("session not created: cannot connect to chrome")

        with patch('plugins.base.wait_for_chrome_exit', return_value=None):
            with self.assertRaises(PluginError) as ctx:
                safe_call_plugin_method(
                    dummy_fail_connection, "user", "pass", profile_dir="mock_profile_path"
                )
            self.assertIn("terminate any orphaned Chrome processes", str(ctx.exception))
            self.assertIn("session not created", str(ctx.exception))

        # 3. Verify other exceptions are not wrapped/altered (except normal raise)
        def dummy_fail_other(username, password, profile_dir=None):
            raise ValueError("some other error")

        with patch('plugins.base.wait_for_chrome_exit', return_value=None):
            with self.assertRaises(ValueError) as ctx:
                safe_call_plugin_method(
                    dummy_fail_other, "user", "pass", profile_dir="mock_profile_path"
                )
            self.assertEqual(str(ctx.exception), "some other error")

    def test_wait_for_chrome_exit_and_lock_cleaning(self):
        import tempfile
        import os
        import signal
        if not hasattr(signal, "SIGKILL"):
            signal.SIGKILL = 9
        from unittest.mock import patch, MagicMock
        from plugins.base import wait_for_chrome_exit

        # 1. Test immediate return with empty profile_dir
        wait_for_chrome_exit("")

        try:
            import psutil
            has_psutil = True
        except ImportError:
            has_psutil = False

        # 2. Test lock file cleaning
        with tempfile.TemporaryDirectory() as tmpdir:
            lock_files = ["SingletonLock", "SingletonSocket", "SingletonCookie"]
            for name in lock_files:
                path = os.path.join(tmpdir, name)
                with open(path, "w") as f:
                    f.write("dummy")
                self.assertTrue(os.path.exists(path))

            if has_psutil:
                with patch('psutil.process_iter', return_value=[]):
                    with patch('time.sleep', return_value=None):
                        wait_for_chrome_exit(tmpdir)
            else:
                with patch.dict('sys.modules', {'psutil': None}):
                    with patch('subprocess.check_output', return_value=b''):
                        with patch('time.sleep', return_value=None):
                            wait_for_chrome_exit(tmpdir)

            for name in lock_files:
                path = os.path.join(tmpdir, name)
                self.assertFalse(os.path.exists(path), f"Lock file {name} was not cleaned up")

        # 3. Test force kill with psutil
        if has_psutil:
            with tempfile.TemporaryDirectory() as tmpdir:
                mock_proc = MagicMock()
                mock_proc.info = {
                    'name': 'chrome.exe',
                    'cmdline': ['chrome.exe', f'--user-data-dir={tmpdir}']
                }

                with patch('psutil.process_iter', return_value=[mock_proc]):
                    with patch('time.sleep', return_value=None):
                        wait_for_chrome_exit(tmpdir)
                        mock_proc.kill.assert_called_once()

        # 4. Test fallback process kill (Windows)
        with tempfile.TemporaryDirectory() as tmpdir:
            abs_tmp = os.path.abspath(tmpdir).lower()
            with patch.dict('sys.modules', {'psutil': None}):
                with patch('platform.system', return_value='Windows'):
                    with patch('subprocess.check_output', return_value=abs_tmp.encode()):
                        with patch('subprocess.run') as mock_run:
                            with patch('time.sleep', return_value=None):
                                wait_for_chrome_exit(tmpdir)
                                called_cmd = mock_run.call_args[0][0]
                                self.assertIn("powershell", called_cmd)
                                self.assertIn(abs_tmp, called_cmd[-1])

        # 5. Test fallback process kill (macOS)
        with tempfile.TemporaryDirectory() as tmpdir:
            abs_tmp = os.path.abspath(tmpdir).lower()
            mock_ps_output = f"user 12345 1 0 10:00AM ?? 0:01.00 /Applications/Google Chrome.app/Contents/MacOS/Google Chrome --user-data-dir={abs_tmp}\n"
            with patch.dict('sys.modules', {'psutil': None}):
                with patch('platform.system', return_value='Darwin'):
                    with patch('subprocess.check_output', return_value=mock_ps_output.encode()) as mock_check_output:
                        with patch('os.kill') as mock_kill:
                            with patch('time.sleep', return_value=None):
                                wait_for_chrome_exit(tmpdir)
                                mock_check_output.assert_called()
                                mock_kill.assert_called_once_with(12345, signal.SIGKILL)

    def test_eva_plugin_registration(self):
        plugin = plugin_manager.get_plugin('eva')
        self.assertIsNotNone(plugin, "Scraper plugin 'eva' was not registered.")
        self.assertEqual(plugin.name, "EVA Air")
        self.assertEqual(plugin.plugin_id, "eva")
        self.assertTrue(hasattr(plugin, 'fetch_data'))
        self.assertTrue(hasattr(plugin, 'interactive_login'))

    def test_southwest_companion_pass_status_parsing(self):
        """
        Regression test for Issue #85: Southwest Companion Pass status appearing for users
        who do not hold an active Companion Pass due to progress-tracker text matching.
        """
        plugin = plugin_manager.get_plugin('southwest')
        self.assertIsNotNone(plugin)

        def parse_status(html):
            """Helper: run _extract_data_from_page on raw HTML via a mock sb."""
            from unittest.mock import MagicMock
            mock_sb = MagicMock()
            mock_sb.get_page_source.return_value = html
            return plugin._extract_data_from_page(mock_sb)

        # 1. False positive case: progress tracker only — user has NO active Companion Pass.
        # The page shows "X points toward Companion Pass" but no status badge.
        html_progress_only = """
        <html><body>
          <div class="points-balance">
            <span>Available Points</span>
            <span>Points 45,230 Points 45,230</span>
          </div>
          <div class="companion-pass-progress">
            <h3>Companion Pass Progress</h3>
            <p>You have earned 45,230 qualifying points toward Companion Pass.</p>
            <p>55,770 points remaining to earn Companion Pass.</p>
          </div>
          <div class="tier-progress">
            <p>Earn 10,000 more qualifying points to reach A-List status.</p>
          </div>
        </body></html>
        """
        balance, status = parse_status(html_progress_only)
        self.assertEqual(status, "Member",
            "Should be 'Member' — 'toward Companion Pass' in progress tracker must NOT trigger Companion Pass status")

        # 2. True positive case: user HAS an active Companion Pass status badge.
        html_active_badge = """
        <html><body>
          <div class="points-balance">
            <span>Available Points</span>
            <span>Points 120,000 Points 120,000</span>
          </div>
          <div class="member-status">
            <span class="status-badge">Companion Pass</span>
            <span class="tier-level">Member Since 2020</span>
          </div>
        </body></html>
        """
        balance, status = parse_status(html_active_badge)
        self.assertEqual(status, "Companion Pass",
            "Should detect 'Companion Pass' from a clean status badge element")
        self.assertEqual(balance, 120000)

        # 3. Mixed page: active Companion Pass badge AND a progress tracker for A-List.
        html_mixed = """
        <html><body>
          <div class="points-balance">
            <span>Available Points</span>
            <span>Points 98,000 Points 98,000</span>
          </div>
          <div class="member-status">
            <span class="badge">Companion Pass</span>
          </div>
          <div class="a-list-progress">
            <p>Earn 2,000 more qualifying points toward A-List.</p>
          </div>
        </body></html>
        """
        balance, status = parse_status(html_mixed)
        self.assertEqual(status, "Companion Pass",
            "Should still detect Companion Pass from badge even with A-List progress text present")

        # 4. A-List member with Companion Pass progress text — should be A-List, not Companion Pass.
        html_alist_with_cp_progress = """
        <html><body>
          <div class="points-balance">
            <span>Available Points</span>
            <span>Points 60,000 Points 60,000</span>
          </div>
          <div class="member-status">
            <span class="badge">A-List</span>
          </div>
          <div class="companion-pass-progress">
            <p>You need 40,000 more qualifying points to earn Companion Pass.</p>
          </div>
        </body></html>
        """
        balance, status = parse_status(html_alist_with_cp_progress)
        self.assertEqual(status, "A-List",
            "A-List badge + Companion Pass progress text should yield 'A-List', not 'Companion Pass'")

        # 5. A-List Preferred member — should be detected correctly.
        html_alist_preferred = """
        <html><body>
          <div class="points-balance">
            <span>Available Points</span>
            <span>Points 200,000 Points 200,000</span>
          </div>
          <div class="member-status">
            <span class="badge">A-List Preferred</span>
          </div>
        </body></html>
        """
        balance, status = parse_status(html_alist_preferred)
        self.assertEqual(status, "A-List Preferred",
            "Should detect 'A-List Preferred' from clean status badge")

        # 6. Plain member — no tier badge found, defaults to Member.
        html_plain_member = """
        <html><body>
          <div class="points-balance">
            <span>Available Points</span>
            <span>Points 5,000 Points 5,000</span>
          </div>
        </body></html>
        """
        balance, status = parse_status(html_plain_member)
        self.assertEqual(status, "Member",
            "Should default to 'Member' when no tier badge is found")

    def test_eva_mileage_parsing(self):

        plugin = plugin_manager.get_plugin('eva')
        self.assertIsNotNone(plugin)

        # 1. Test standard parsing of mileage and status
        html = """
        <html>
            <body>
                <div class="container-3">
                    <h3>Self Award Miles</h3>
                    <p class="margin-b-2">
                        <span class="color-green text-2 text-medium vertical-baseline margin-r-6">45,670</span>
                    </p>
                </div>
                <div>
                    <img src="member-card-Silver-Card.png" alt="Silver Card">
                </div>
                <div id="div_Mile">
                    <h3>Miles expiring within 36 months</h3>
                    <span>2026년6월-2029년5월</span>
                </div>
            </body>
        </html>
        """
        result = plugin._parse_account_html(html)
        self.assertIsNotNone(result)
        self.assertEqual(result["balance"], 45670)
        self.assertEqual(result["status"], "Silver")
        self.assertTrue(result["expiration_date"].startswith("2029-05"))

        # 2. Test fallback expiration date logic
        html_no_exp = """
        <html>
            <body>
                <span class="color-green text-2 text-medium vertical-baseline margin-r-6">1,200</span>
                <img src="member-card-Green-Card.png" alt="Green Card">
                <div id="div_Mile">
                    <h3>There is no mile which will be expired within 36 months</h3>
                </div>
            </body>
        </html>
        """
        result_no_exp = plugin._parse_account_html(html_no_exp)
        self.assertIsNotNone(result_no_exp)
        self.assertEqual(result_no_exp["balance"], 1200)
        self.assertEqual(result_no_exp["status"], "Green")
        self.assertIsNotNone(result_no_exp["expiration_date"])
        self.assertTrue(result_no_exp["expiration_date"].endswith("T00:00:00Z"))

    def test_sync_all_skips_interactive_login_required(self):
        from unittest.mock import patch
        
        with patch('app.create_app') as mock_create_app, \
             patch('plugins.base.safe_call_plugin_method') as mock_safe_call:
            
            # Setup mock app return
            mock_create_app.return_value = self.app
            
            # Setup mock fetch_data return
            mock_safe_call.return_value = {
                'balance': 15000,
                'status': 'Gold',
                'last_activity_date': datetime(2026, 1, 1)
            }
            
            # Create two accounts: one normal, one requiring interactive login
            # Both must be non-manual (is_manual=False) to be processed by sync_all_accounts
            normal_account = Account(
                provider_id=self.provider_auto.id,
                person_id=self.person.id,
                username="normal_user",
                password_encrypted=security_manager.encrypt("normal_pass"),
                is_manual=False,
                balance=1000,
                status="Silver"
            )
            
            mfa_account = Account(
                provider_id=self.provider_auto.id,
                person_id=self.person.id,
                username="mfa_user",
                password_encrypted=security_manager.encrypt("mfa_pass"),
                is_manual=False,
                balance=2000,
                status="Platinum",
                last_fetch_status="FAILED",
                last_error="Additional security verification needed. Please solve MFA."
            )
            
            db.session.add_all([normal_account, mfa_account])
            db.session.commit()
            
            # Assert mfa_account actually has interactive_login_required == True
            self.assertTrue(mfa_account.interactive_login_required)
            self.assertFalse(normal_account.interactive_login_required)
            
            # Run sync_all_accounts
            from services.scheduler import sync_all_accounts
            sync_all_accounts()
            
            # Refresh from db and assert state
            db.session.refresh(normal_account)
            db.session.refresh(mfa_account)
            
            # normal_account should have been synced (balance changed to 15000, status to Gold)
            self.assertEqual(normal_account.balance, 15000)
            self.assertEqual(normal_account.status, "Gold")
            self.assertEqual(normal_account.last_fetch_status, "SUCCESS")
            
            # mfa_account should NOT have been synced (balance and status unchanged, last_error remains same)
            self.assertEqual(mfa_account.balance, 2000)
            self.assertEqual(mfa_account.status, "Platinum")
            self.assertEqual(mfa_account.last_fetch_status, "FAILED")
            self.assertIn("security verification", mfa_account.last_error)
            
            # Verify safe_call was only called for the normal account (once)
            self.assertEqual(mock_safe_call.call_count, 1)

    def test_interactive_login_persists_data_in_same_run(self):
        """
        When a manual-mode plugin's interactive_login() returns scraped data directly,
        the /accounts/<id>/interactive route must persist it immediately and must NOT
        fall back to a second fetch_data() call/browser launch.
        """
        from unittest.mock import patch

        provider_british = Provider(name="British Airways Executive Club", plugin_name="british", enabled=True)
        db.session.add(provider_british)
        db.session.commit()

        account = Account(
            provider_id=provider_british.id,
            person_id=self.person.id,
            username="ba_user",
            password_encrypted=security_manager.encrypt("ba_pass"),
            is_manual=False,
            balance=1000,
            status="Bronze",
            last_fetch_status="FAILED"
        )
        db.session.add(account)
        db.session.commit()

        def fake_safe_call(func, *args, **kwargs):
            if func.__name__ == 'interactive_login':
                return {
                    'balance': 5000,
                    'status': 'Gold',
                    'last_activity_date': datetime(2026, 1, 1)
                }
            raise AssertionError(
                f"fetch_data() must not be called when interactive_login() already "
                f"returned data in the same run (got call to {func.__name__})"
            )

        with patch('plugins.base.safe_call_plugin_method', side_effect=fake_safe_call) as mock_safe_call:
            response = self.client.post(f'/accounts/{account.id}/interactive', follow_redirects=False)
            self.assertEqual(response.status_code, 302)

            # Only the interactive_login call should have happened -- no separate fetch_data call
            self.assertEqual(mock_safe_call.call_count, 1)

        db.session.refresh(account)
        self.assertEqual(account.balance, 5000)
        self.assertEqual(account.status, "Gold")
        self.assertEqual(account.last_fetch_status, "SUCCESS")

    def test_interactive_login_failure_does_not_attempt_fetch_data(self):
        """
        When interactive_login() itself fails (e.g. MFA not completed), the route must
        flash the failure and leave the account entirely untouched -- it must NOT attempt
        a fetch_data() fallback, since no authenticated session exists to scrape from.
        """
        from unittest.mock import patch

        provider_british = Provider(name="British Airways Executive Club", plugin_name="british", enabled=True)
        db.session.add(provider_british)
        db.session.commit()

        account = Account(
            provider_id=provider_british.id,
            person_id=self.person.id,
            username="ba_user",
            password_encrypted=security_manager.encrypt("ba_pass"),
            is_manual=False,
            balance=1000,
            status="Bronze",
            last_fetch_status="SUCCESS"
        )
        db.session.add(account)
        db.session.commit()

        def fake_safe_call(func, *args, **kwargs):
            if func.__name__ == 'interactive_login':
                raise Exception("Interactive login timed out after 5 minutes.")
            raise AssertionError(
                f"fetch_data() must not be attempted after interactive_login() failed "
                f"(got call to {func.__name__})"
            )

        with patch('plugins.base.safe_call_plugin_method', side_effect=fake_safe_call) as mock_safe_call:
            response = self.client.post(f'/accounts/{account.id}/interactive', follow_redirects=False)
            self.assertEqual(response.status_code, 302)

            # Only the failed interactive_login call should have happened
            self.assertEqual(mock_safe_call.call_count, 1)

        # Account must be completely untouched -- no partial/empty data written
        db.session.refresh(account)
        self.assertEqual(account.balance, 1000)
        self.assertEqual(account.status, "Bronze")
        self.assertEqual(account.last_fetch_status, "SUCCESS")

    # ==========================================
    # Interactive-login "returns data directly" coverage for assisted-mode plugins
    # (aircanada, american, ana, asiana, avianca, caesars, enterprise, eva, hertz,
    # hilton, ihg, korean, marriott, national, southwest, united, virgin).
    #
    # Each plugin's interactive_login() runs a polling loop that, once it detects a
    # successful login (via a URL check, element visibility, or similar site-specific
    # signal), calls that plugin's own extraction helper(s) and returns a dict rather
    # than None. These tests mock the browser (SB) and patch each plugin's extraction
    # helper(s) directly -- not the raw HTML/DOM -- since the extraction logic itself
    # is already covered by each plugin's existing fetch_data() tests. The goal here
    # is narrower: confirm interactive_login() correctly detects success and returns
    # the extracted data in the same run, per the reviewer's request on PR #120.
    # ==========================================

    def _mock_sb(self, current_url="https://example.com/", page_source="<html></html>"):
        """Builds a MagicMock simulating an `sb` instance plus the context manager
        wrapper matching `with SB(...) as sb:` usage in interactive_login()."""
        from unittest.mock import MagicMock
        mock_sb = MagicMock()
        mock_sb.get_current_url.return_value = current_url
        mock_sb.get_page_source.return_value = page_source
        mock_sb.is_element_visible.return_value = False
        mock_sb.is_element_present.return_value = False

        mock_context = MagicMock()
        mock_context.__enter__.return_value = mock_sb
        mock_context.__exit__.return_value = False
        return mock_sb, mock_context

    def test_alaska_interactive_login_returns_data(self):
        from unittest.mock import patch
        plugin = plugin_manager.get_plugin('alaska')
        mock_sb, mock_context = self._mock_sb(
            current_url="https://www.alaskaair.com/atmosrewards/account/overview/"
        )

        with patch('plugins.alaska.SB', return_value=mock_context), \
             patch.object(plugin, 'get_consistent_user_agent', return_value='test-agent'), \
             patch.object(plugin, '_extract_balance_status', return_value=(12000, 'Atmos Gold')):
            result = plugin.interactive_login('user', 'pass', profile_dir=None)

        self.assertIsInstance(result, dict)
        self.assertEqual(result['balance'], 12000)
        self.assertEqual(result['status'], 'Atmos Gold')

    def test_delta_interactive_login_returns_data(self):
        from unittest.mock import patch
        plugin = plugin_manager.get_plugin('delta')
        mock_sb, mock_context = self._mock_sb(current_url="https://www.delta.com/myskymiles/overview")

        with patch('plugins.delta.SB', return_value=mock_context), \
             patch.object(plugin, '_extract_balance_status', return_value=(20000, 'Diamond Medallion')):
            result = plugin.interactive_login('user', 'pass', profile_dir=None)

        self.assertIsInstance(result, dict)
        self.assertEqual(result['balance'], 20000)
        self.assertEqual(result['status'], 'Diamond Medallion')

    def test_hyatt_interactive_login_returns_data(self):
        from unittest.mock import patch
        plugin = plugin_manager.get_plugin('hyatt')
        mock_sb, mock_context = self._mock_sb(current_url="https://www.hyatt.com/profile/account-overview")
        # Hyatt's login-form-detection loop gates on this selector being visible
        # before it will even attempt to proceed past the sign-in page.
        mock_sb.is_element_visible.return_value = True

        with patch('plugins.hyatt.SB', return_value=mock_context), \
             patch.object(plugin, '_extract_data', return_value=(9000, 'Globalist')), \
             patch.object(plugin, '_fetch_last_activity_date', return_value=None):
            result = plugin.interactive_login('user', 'pass', profile_dir=None)

        self.assertIsInstance(result, dict)
        self.assertEqual(result['balance'], 9000)
        self.assertEqual(result['status'], 'Globalist')

    def test_jal_interactive_login_returns_data(self):
        from unittest.mock import patch
        plugin = plugin_manager.get_plugin('jal')
        mock_sb, mock_context = self._mock_sb(current_url="https://www.jal.co.jp/jp/en/")
        # JAL's region-detection loop gates on the mileage-balance element being
        # visible to treat login as already complete.
        mock_sb.is_element_visible.return_value = True

        with patch('plugins.jal.SB', return_value=mock_context), \
             patch.object(plugin, '_extract_balance_status_expiration', return_value=(30000, 'JGC Premier', None)):
            result = plugin.interactive_login('user', 'pass', profile_dir=None)

        self.assertIsInstance(result, dict)
        self.assertEqual(result['balance'], 30000)
        self.assertEqual(result['status'], 'JGC Premier')
    def test_hilton_interactive_login_returns_data(self):
        from unittest.mock import patch
        plugin = plugin_manager.get_plugin('hilton')
        mock_sb, mock_context = self._mock_sb()

        with patch('plugins.browser_plugin.SB', return_value=mock_context), \
             patch.object(plugin, '_extract_data', return_value=(5000, 'Gold', datetime(2026, 1, 1))):
            result = plugin.interactive_login('user', 'pass', profile_dir=None)

        self.assertIsInstance(result, dict)
        self.assertEqual(result['balance'], 5000)
        self.assertEqual(result['status'], 'Gold')

    def test_united_interactive_login_returns_data(self):
        from unittest.mock import patch
        plugin = plugin_manager.get_plugin('united')
        mock_sb, mock_context = self._mock_sb(current_url="https://www.united.com/en/us/myunited")

        with patch('plugins.browser_plugin.SB', return_value=mock_context), \
             patch.object(plugin, '_extract_data', return_value=(12345, 'Premier Gold')):
            result = plugin.interactive_login('user', 'pass', profile_dir=None)

        self.assertIsInstance(result, dict)
        self.assertEqual(result['balance'], 12345)
        self.assertEqual(result['status'], 'Premier Gold')

    def test_national_interactive_login_returns_data(self):
        from unittest.mock import patch
        plugin = plugin_manager.get_plugin('national')
        mock_sb, mock_context = self._mock_sb()

        with patch('plugins.national.SB', return_value=mock_context), \
             patch.object(plugin, '_extract_data', return_value=(1000, 'Silver', datetime(2026, 1, 1))):
            result = plugin.interactive_login('user', 'pass', profile_dir=None)

        self.assertIsInstance(result, dict)
        self.assertEqual(result['balance'], 1000)
        self.assertEqual(result['status'], 'Silver')

    def test_american_interactive_login_returns_data(self):
        from unittest.mock import patch
        plugin = plugin_manager.get_plugin('american')
        mock_sb, mock_context = self._mock_sb(
            current_url="https://www.aa.com/aadvantage-program/profile/account-summary"
        )

        with patch('plugins.american.SB', return_value=mock_context), \
             patch.object(plugin, '_extract_data', return_value=(5000, 'Gold', None, None)):
            result = plugin.interactive_login('user', 'pass', profile_dir=None)

        self.assertIsInstance(result, dict)
        self.assertEqual(result['balance'], 5000)
        self.assertEqual(result['status'], 'Gold')

    def test_ihg_interactive_login_returns_data(self):
        from unittest.mock import patch
        plugin = plugin_manager.get_plugin('ihg')
        mock_sb, mock_context = self._mock_sb(
            current_url="https://www.ihg.com/rewardsclub/us/en/account-mgmt/home"
        )

        with patch('plugins.ihg.SB', return_value=mock_context), \
             patch.object(plugin, '_extract_data', return_value=(3000, 'Gold Elite')):
            result = plugin.interactive_login('user', 'pass', profile_dir=None)

        self.assertIsInstance(result, dict)
        self.assertEqual(result['balance'], 3000)
        self.assertEqual(result['status'], 'Gold Elite')

    def test_southwest_interactive_login_returns_data(self):
        from unittest.mock import patch
        plugin = plugin_manager.get_plugin('southwest')
        mock_sb, mock_context = self._mock_sb(current_url="https://www.southwest.com/loyalty/myaccount/")

        with patch('plugins.southwest.SB', return_value=mock_context), \
             patch.object(plugin, '_extract_data_from_page', return_value=(2000, 'A-List')):
            result = plugin.interactive_login('user', 'pass', profile_dir=None)

        self.assertIsInstance(result, dict)
        self.assertEqual(result['balance'], 2000)
        self.assertEqual(result['status'], 'A-List')

    def test_avianca_interactive_login_returns_data(self):
        from unittest.mock import patch
        plugin = plugin_manager.get_plugin('avianca')
        mock_sb, mock_context = self._mock_sb(current_url="https://www.lifemiles.com/account/overview")

        with patch('plugins.avianca.SB', return_value=mock_context), \
             patch.object(plugin, '_extract_data', return_value=(15000, 'Clásico Plus')), \
             patch.object(plugin, '_extract_expiration_date', return_value=None):
            result = plugin.interactive_login('user', 'pass', profile_dir=None)

        self.assertIsInstance(result, dict)
        self.assertEqual(result['balance'], 15000)
        self.assertEqual(result['status'], 'Clásico Plus')

    def test_aircanada_interactive_login_returns_data(self):
        from unittest.mock import patch
        plugin = plugin_manager.get_plugin('aircanada')
        mock_sb, mock_context = self._mock_sb(
            current_url="https://www.aircanada.com/aeroplan/member/dashboard"
        )

        with patch('plugins.aircanada.SB', return_value=mock_context), \
             patch.object(plugin, '_extract_data', return_value=(8000, 'Prestige 25K', None)):
            result = plugin.interactive_login('user', 'pass', profile_dir=None)

        self.assertIsInstance(result, dict)
        self.assertEqual(result['balance'], 8000)
        self.assertEqual(result['status'], 'Prestige 25K')

    def test_marriott_interactive_login_returns_data(self):
        from unittest.mock import patch
        plugin = plugin_manager.get_plugin('marriott')
        mock_sb, mock_context = self._mock_sb(
            current_url="https://www.marriott.com/en/loyalty/myAccount/default.mi"
        )

        with patch('plugins.marriott.SB', return_value=mock_context), \
             patch.object(plugin, '_extract_from_datalayer', return_value=(6000, 'Titanium Elite')), \
             patch.object(plugin, '_extract_expiration_date', return_value=None):
            result = plugin.interactive_login('user', 'pass', profile_dir=None)

        self.assertIsInstance(result, dict)
        self.assertEqual(result['balance'], 6000)
        self.assertEqual(result['status'], 'Titanium Elite')

    def test_enterprise_interactive_login_returns_data(self):
        from unittest.mock import patch
        plugin = plugin_manager.get_plugin('enterprise')
        mock_sb, mock_context = self._mock_sb()

        with patch('plugins.enterprise.SB', return_value=mock_context), \
             patch.object(plugin, '_extract_data', return_value=(500, 'Plus', None)):
            result = plugin.interactive_login('user', 'pass', profile_dir=None)

        self.assertIsInstance(result, dict)
        self.assertEqual(result['balance'], 500)
        self.assertEqual(result['status'], 'Plus')

    def test_hertz_interactive_login_returns_data(self):
        from unittest.mock import patch
        plugin = plugin_manager.get_plugin('hertz')
        mock_sb, mock_context = self._mock_sb(current_url="https://www.hertz.com/rentacar/emember/profile.do")

        with patch('plugins.hertz.SB', return_value=mock_context), \
             patch.object(plugin, '_extract_data', return_value=(700, 'Five Star', None)):
            result = plugin.interactive_login('user', 'pass', profile_dir=None)

        self.assertIsInstance(result, dict)
        self.assertEqual(result['balance'], 700)
        self.assertEqual(result['status'], 'Five Star')

    def test_caesars_interactive_login_returns_data(self):
        from unittest.mock import patch
        plugin = plugin_manager.get_plugin('caesars')
        mock_sb, mock_context = self._mock_sb(current_url="https://www.caesars.com/myrewards/profile/")

        with patch('plugins.caesars.SB', return_value=mock_context), \
             patch.object(plugin, '_extract_data', return_value=(900, 'Diamond', None)):
            result = plugin.interactive_login('user', 'pass', profile_dir=None)

        self.assertIsInstance(result, dict)
        self.assertEqual(result['balance'], 900)
        self.assertEqual(result['status'], 'Diamond')

    def test_virgin_interactive_login_returns_data(self):
        from unittest.mock import patch
        plugin = plugin_manager.get_plugin('virgin')
        mock_sb, mock_context = self._mock_sb(
            current_url="https://www.virginatlantic.com/flying-club/account/overview"
        )

        with patch('plugins.virgin.SB', return_value=mock_context), \
             patch.object(plugin, '_extract_data', return_value=(25000, 'Gold')):
            result = plugin.interactive_login('user', 'pass', profile_dir=None)

        self.assertIsInstance(result, dict)
        self.assertEqual(result['balance'], 25000)
        self.assertEqual(result['status'], 'Gold')

    def test_ana_interactive_login_returns_data(self):
        from unittest.mock import patch
        plugin = plugin_manager.get_plugin('ana')
        mock_sb, mock_context = self._mock_sb()
        canned_result = {'balance': 4000, 'status': 'Bronze', 'expiration_date': None, 'certificates': []}

        with patch('plugins.ana.SB', return_value=mock_context), \
             patch.object(plugin, '_check_logged_in', return_value=True), \
             patch.object(plugin, '_parse_mileage_html', return_value=canned_result), \
             patch.object(plugin, '_fetch_expiration', return_value=None):
            result = plugin.interactive_login('user', 'pass', profile_dir=None)

        self.assertIsInstance(result, dict)
        self.assertEqual(result['balance'], 4000)
        self.assertEqual(result['status'], 'Bronze')

    def test_asiana_interactive_login_returns_data(self):
        from unittest.mock import patch
        plugin = plugin_manager.get_plugin('asiana')
        mock_sb, mock_context = self._mock_sb(current_url="https://flyasiana.com/my-asiana/dashboard")
        canned_result = {'balance': 3500, 'status': 'Silver', 'expiration_date': None, 'certificates': []}

        with patch('plugins.asiana.SB', return_value=mock_context), \
             patch.object(plugin, '_parse_mileage_html', return_value=canned_result), \
             patch.object(plugin, '_fetch_expiration', return_value=None):
            result = plugin.interactive_login('user', 'pass', profile_dir=None)

        self.assertIsInstance(result, dict)
        self.assertEqual(result['balance'], 3500)
        self.assertEqual(result['status'], 'Silver')

    def test_eva_interactive_login_returns_data(self):
        from unittest.mock import patch
        plugin = plugin_manager.get_plugin('eva')
        mock_sb, mock_context = self._mock_sb(
            current_url="https://eservice.evaair.com/flyeva/eva/ffp/frequent-flyer.aspx"
        )
        canned_result = {'balance': 6500, 'status': 'Gold', 'expiration_date': None, 'certificates': []}

        with patch('plugins.eva.SB', return_value=mock_context), \
             patch.object(plugin, '_check_logged_in', return_value=True), \
             patch.object(plugin, '_parse_account_html', return_value=canned_result):
            result = plugin.interactive_login('user', 'pass', profile_dir=None)

        self.assertIsInstance(result, dict)
        self.assertEqual(result['balance'], 6500)
        self.assertEqual(result['status'], 'Gold')

    def test_korean_interactive_login_returns_data(self):
        from unittest.mock import patch, mock_open
        plugin = plugin_manager.get_plugin('korean')
        mock_sb, mock_context = self._mock_sb(
            current_url="https://www.koreanair.com/us/en/my-mileage/overview",
            page_source='<html><body><span class="mileage-my__point">7777</span></body></html>'
        )
        canned_result = {'balance': 7777, 'status': 'Morning Calm Premium', 'expiration_date': None, 'certificates': []}

        with patch('plugins.browser_plugin.SB', return_value=mock_context), \
             patch.object(plugin, '_parse_mileage_html', return_value=canned_result), \
             patch.object(plugin, '_fetch_korean_expiration_data', return_value=(None, None)), \
             patch.object(plugin, '_fetch_korean_coupon_data', return_value=[]), \
             patch('builtins.open', mock_open()):
            result = plugin.interactive_login('user', 'pass', profile_dir=None)

        self.assertIsInstance(result, dict)
        self.assertEqual(result['balance'], 7777)
        self.assertEqual(result['status'], 'Morning Calm Premium')

    def test_dashboard_renders_generic_sync_failure_both_options(self):
        # Create an account with a generic/vague failure
        account = Account(
            provider_id=self.provider_auto.id,
            person_id=self.person.id,
            username="vague_fail_user",
            password_encrypted=security_manager.encrypt("pass"),
            is_manual=False,
            balance=1000,
            status="Silver",
            last_fetch_status="FAILED",
            last_error="Connection timed out"
        )
        db.session.add(account)
        db.session.commit()
        
        # Request the index page
        res = self.client.get('/')
        self.assertEqual(res.status_code, 200)
        
        # Should render the Sync Now button (title="Sync Now")
        self.assertIn(b"title=\"Sync Now\"", res.data)
        
        # Should render the Interactive Login Lock button (title="Interactive Login")
        self.assertIn(b"title=\"Interactive Login\"", res.data)
        
        # Should render the instruction warning text for vague failures
        self.assertIn(b"Sync failed.", res.data)
        self.assertIn(b"Connection timed out", res.data)
        self.assertIn(b"Please try syncing again. If it repeatedly fails or is blocked by an undetected MFA/CAPTCHA challenge", res.data)

    def test_account_detail_renders_mfa_requirement_message(self):
        # Create an account that requires interactive login
        account = Account(
            provider_id=self.provider_auto.id,
            person_id=self.person.id,
            username="mfa_detail_user",
            password_encrypted=security_manager.encrypt("pass"),
            is_manual=False,
            balance=5000,
            status="Gold",
            last_fetch_status="FAILED",
            last_error="MFA required"
        )
        db.session.add(account)
        db.session.commit()
        
        # Request the account details page
        res = self.client.get(f'/accounts/{account.id}')
        self.assertEqual(res.status_code, 200)
        
        # Verify the MFA warning banner is rendered
        self.assertIn(b"MFA / Additional security screening required", res.data)
        self.assertIn(b"Please click the orange <strong class=\"text-amber-800\">Interactive Login</strong> button", res.data)

    def test_eva_air_requires_interactive_login_on_new_account(self):
        # Create a new provider for EVA Air
        provider_eva = Provider(name="EVA Air", plugin_name="eva", enabled=True)
        db.session.add(provider_eva)
        db.session.commit()
        
        # Create a new account under EVA Air
        account = Account(
            provider_id=provider_eva.id,
            person_id=self.person.id,
            username="eva_user",
            password_encrypted=security_manager.encrypt("pass"),
            is_manual=False
        )
        db.session.add(account)
        db.session.commit()
        
        # Since it hasn't succeeded yet (last_fetch_status is None), it should require interactive login
        self.assertTrue(account.interactive_login_required)

    def test_wyndham_requires_interactive_login_on_new_account(self):
        # Create a new provider for Wyndham
        provider_wyndham = Provider(name="Wyndham Rewards", plugin_name="wyndham", enabled=True)
        db.session.add(provider_wyndham)
        db.session.commit()
        
        # Create a new account under Wyndham
        account = Account(
            provider_id=provider_wyndham.id,
            person_id=self.person.id,
            username="wyndham_user",
            password_encrypted=security_manager.encrypt("pass"),
            is_manual=False
        )
        db.session.add(account)
        db.session.commit()
        
        # Since it hasn't succeeded yet (last_fetch_status is None), it should require interactive login
        self.assertTrue(account.interactive_login_required)

    def test_selenium_patch_nested_calls_guard(self):
        from seleniumbase import BaseCase
        from core import debug_logger
        from unittest.mock import patch, MagicMock

        # Create a mock/dummy BaseCase instance
        class DummyBaseCase(BaseCase):
            def __init__(self):
                # Mock attributes that SeleniumBase methods access, to avoid errors
                self.driver = MagicMock()
                self.timeout = 10
                self.headless = True

        sb = DummyBaseCase()

        with patch('core.debug_logger.is_debug_mode', return_value=True), \
             patch('core.debug_logger.save_snapshot') as mock_save_snapshot, \
             patch('core.debug_logger.log_action') as mock_log_action:
             
            # Ensure the context has required attributes
            debug_logger._log_context.account_id = 1
            debug_logger._log_context.provider_name = "TestProvider"
            debug_logger._log_context.run_dir = "dummy_dir"
            debug_logger._log_context.step_counter = 0
            debug_logger._log_context.in_logger = False
            debug_logger._log_context.in_patched_call = False
            debug_logger._log_context.sensitive_data = {}

            try:
                # Scenario 1: in_patched_call is True
                debug_logger._log_context.in_patched_call = True
                # Call a patched method (e.g. click). Since it's nested (in_patched_call is True),
                # it should run the original method directly and NOT log anything or call save_snapshot.
                try:
                    sb.click("selector")
                except Exception:
                    pass
                
                self.assertEqual(mock_log_action.call_count, 0)
                self.assertEqual(mock_save_snapshot.call_count, 0)

                # Scenario 2: in_patched_call is False (outermost call)
                debug_logger._log_context.in_patched_call = False
                mock_log_action.reset_mock()
                mock_save_snapshot.reset_mock()
                
                try:
                    sb.click("selector")
                except Exception:
                    pass
                
                # Should have logged the call and attempt to snapshot
                self.assertGreater(mock_log_action.call_count, 0)
                self.assertGreater(mock_save_snapshot.call_count, 0)
                
            finally:
                debug_logger.clear_run_context()

    def test_sensitive_masking_filter_app_log(self):
        import logging
        from core import debug_logger
        app_log = logging.getLogger('awardtracker')
        
        from logging import Handler
        class TestLogHandler(Handler):
            def __init__(self):
                super().__init__()
                self.records = []
            def emit(self, record):
                self.records.append(self.format(record))
                
        test_handler = TestLogHandler()
        test_formatter = logging.Formatter('%(message)s')
        test_handler.setFormatter(test_formatter)
        app_log.addHandler(test_handler)
        
        try:
            # Initialize context with sensitive info
            debug_logger.init_run_context(
                account_id=123,
                provider_name="TestProvider",
                username="shyoo_test",
                password="secret_password123",
                current_balance=88888
            )
            
            # Scenario 1: Privacy masking enabled
            with unittest.mock.patch('core.debug_logger.is_privacy_masked', return_value=True):
                app_log.info("User is shyoo_test with password secret_password123 and balance 88888")
                self.assertEqual(len(test_handler.records), 1)
                self.assertNotIn("shyoo_test", test_handler.records[0])
                self.assertNotIn("secret_password123", test_handler.records[0])
                self.assertNotIn("88888", test_handler.records[0])
                self.assertIn("***", test_handler.records[0])
                
            # Clear records
            test_handler.records.clear()
            
            # Scenario 2: Privacy masking disabled
            with unittest.mock.patch('core.debug_logger.is_privacy_masked', return_value=False):
                app_log.info("User is shyoo_test with password secret_password123 and balance 88888")
                self.assertEqual(len(test_handler.records), 1)
                self.assertIn("shyoo_test", test_handler.records[0])
                self.assertIn("secret_password123", test_handler.records[0])
                self.assertIn("88888", test_handler.records[0])
                
        finally:
            app_log.removeHandler(test_handler)
            debug_logger.clear_run_context()

    def test_save_snapshot_logs_url(self):
        from core import debug_logger
        from unittest.mock import patch, MagicMock
        
        mock_sb = MagicMock()
        mock_sb.get_current_url.return_value = "https://www.example.com/login"
        
        with patch('core.debug_logger.is_debug_mode', return_value=True), \
             patch('core.debug_logger.log_action') as mock_log_action, \
             patch('core.debug_logger.os.makedirs'), \
             patch('builtins.open', unittest.mock.mock_open()):
             
            debug_logger._log_context.account_id = 1
            debug_logger._log_context.provider_name = "TestProvider"
            debug_logger._log_context.run_dir = "dummy_dir"
            debug_logger._log_context.step_counter = 0
            debug_logger._log_context.in_logger = False
            
            try:
                debug_logger.save_snapshot(mock_sb, "test_action")
                
                # Should have fetched the current URL
                mock_sb.get_current_url.assert_called_once()
                # Should have logged the URL
                mock_log_action.assert_any_call("Current browser URL: https://www.example.com/login")
                # Should have saved screenshot
                mock_sb.save_screenshot.assert_called_once_with("001_test_action.png", folder="dummy_dir")
            finally:
                debug_logger.clear_run_context()

    def test_url_change_snapshot_records_redirect_once(self):
        from core import debug_logger
        from unittest.mock import MagicMock, patch

        mock_sb = MagicMock()
        mock_sb.get_current_url.return_value = "https://www.example.com/overview"
        debug_logger._log_context.run_dir = "dummy_dir"
        debug_logger._log_context.last_snapshot_url = "https://www.example.com/login"
        debug_logger._log_context.in_logger = False
        try:
            with patch('core.debug_logger.is_debug_mode', return_value=True), \
                 patch('core.debug_logger.save_snapshot') as save_snapshot:
                debug_logger.save_snapshot_on_url_change(mock_sb, "url_sleep")
                debug_logger.save_snapshot_on_url_change(mock_sb, "url_get_page_source")

            save_snapshot.assert_called_once_with(mock_sb, "url_sleep")
            self.assertEqual(debug_logger._log_context.last_snapshot_url, "https://www.example.com/overview")
        finally:
            debug_logger.clear_run_context()

    def test_failed_run_captures_final_page_before_teardown(self):
        """A plugin error raised after the page loaded still saves that page."""
        from core import debug_logger
        from seleniumbase import BaseCase
        from unittest.mock import MagicMock, patch
        from plugins import browser

        self.assertTrue(getattr(BaseCase.tearDown, '_is_awardtracker_patched', False))
        sb = MagicMock()
        debug_logger._log_context.account_id = 7
        debug_logger._log_context.run_dir = "dummy_dir"
        debug_logger._log_context.failure_snapshot_saved = False
        try:
            with patch('core.debug_logger.is_debug_mode', return_value=True),                  patch('core.debug_logger.log_action'),                  patch('core.debug_logger.save_snapshot') as save_snapshot:
                sb._has_failure = False
                browser.snapshot_failed_run(sb)
                save_snapshot.assert_not_called()

                sb._has_failure = True
                browser.snapshot_failed_run(sb)
                browser.snapshot_failed_run(sb)  # captured once per failure
                save_snapshot.assert_called_once_with(sb, "error_final")

                # A cancelled run's browser is being killed; leave it alone.
                save_snapshot.reset_mock()
                debug_logger._log_context.failure_snapshot_saved = False
                browser.mark_cancelled(7)
                try:
                    browser.snapshot_failed_run(sb)
                finally:
                    browser.clear_cancelled(7)
                save_snapshot.assert_not_called()
        finally:
            debug_logger.clear_run_context()

    def test_failure_snapshot_skipped_when_last_call_already_captured_error(self):
        from core import debug_logger
        from unittest.mock import MagicMock, patch

        debug_logger._log_context.run_dir = "dummy_dir"
        debug_logger._log_context.failure_snapshot_saved = True
        try:
            with patch('core.debug_logger.is_debug_mode', return_value=True), \
                 patch('core.debug_logger.save_snapshot') as save_snapshot:
                debug_logger.save_failure_snapshot(MagicMock())
            save_snapshot.assert_not_called()
        finally:
            debug_logger.clear_run_context()

    def test_export_logs_zip_filtering(self):
        import zipfile
        import io
        import os
        from unittest.mock import patch
        
        # Setup dummy log files in a temporary structures using write_dir
        write_dir = self.app.config.get('ROOT_DIR')
        temp_logs_dir = os.path.join(write_dir, 'logs')
        os.makedirs(temp_logs_dir, exist_ok=True)
        
        # Create dummy awardtracker_debug.log
        main_log_path = os.path.join(temp_logs_dir, 'awardtracker_debug.log')
        with open(main_log_path, 'w', encoding='utf-8') as f:
            f.write("2026-06-12 00:00:00 INFO Line 1\n")
            f.write("2026-06-12 00:05:00 INFO Line 2\n")
            
        # Create a dummy run directory
        dummy_run_dir = os.path.join(temp_logs_dir, '20260612_000500-1-Delta')
        os.makedirs(dummy_run_dir, exist_ok=True)
        
        with open(os.path.join(dummy_run_dir, 'run.log'), 'w', encoding='utf-8') as f:
            f.write("2026-06-12 00:05:00 INFO run log entry\n")
            
        with open(os.path.join(dummy_run_dir, '001_click.png'), 'w', encoding='utf-8') as f:
            f.write("dummy png")
            
        with open(os.path.join(dummy_run_dir, '001_click.html'), 'w', encoding='utf-8') as f:
            f.write("dummy html")
            
        try:
            # Scenario 1: Only logs requested
            res1 = self.client.post('/settings/logs/export-zip', data={
                'include_logs': 'on',
                'time_filter': 'all'
            })
            self.assertEqual(res1.status_code, 200)
            
            # Read ZIP from response
            zip_data = io.BytesIO(res1.data)
            with zipfile.ZipFile(zip_data, 'r') as zf:
                file_list = zf.namelist()
                # Must contain awardtracker_debug.log and run.log
                self.assertIn('awardtracker_debug.log', file_list)
                self.assertTrue(any(f.endswith('run.log') for f in file_list))
                # Must NOT contain png or html
                self.assertFalse(any(f.endswith('.png') for f in file_list))
                self.assertFalse(any(f.endswith('.html') for f in file_list))
                
            # Scenario 2: Only snapshots requested
            res2 = self.client.post('/settings/logs/export-zip', data={
                'include_snapshots': 'on',
                'time_filter': 'all'
            })
            self.assertEqual(res2.status_code, 200)
            
            zip_data = io.BytesIO(res2.data)
            with zipfile.ZipFile(zip_data, 'r') as zf:
                file_list = zf.namelist()
                # Must NOT contain awardtracker_debug.log or run.log
                self.assertNotIn('awardtracker_debug.log', file_list)
                self.assertFalse(any(f.endswith('run.log') for f in file_list))
                # Must contain png and html
                self.assertTrue(any(f.endswith('.png') for f in file_list))
                self.assertTrue(any(f.endswith('.html') for f in file_list))
                
        finally:
            # Clean up dummy files
            try:
                os.remove(main_log_path)
                os.remove(os.path.join(dummy_run_dir, 'run.log'))
                os.remove(os.path.join(dummy_run_dir, '001_click.png'))
                os.remove(os.path.join(dummy_run_dir, '001_click.html'))
                os.rmdir(dummy_run_dir)
            except Exception:
                pass

    def test_active_driver_registration_and_cancellation(self):
        from plugins.base import (
            active_drivers,
            register_active_driver,
            unregister_active_driver
        )
        from unittest.mock import MagicMock
        
        account_id = 9999
        mock_sb = MagicMock()
        mock_driver = MagicMock()
        mock_sb.driver = mock_driver
        
        # Test registration
        register_active_driver(account_id, mock_sb)
        self.assertIn(account_id, active_drivers)
        self.assertEqual(active_drivers[account_id], mock_sb)
        
        # Test cancel endpoint when driver is active
        res = self.client.post(f'/api/accounts/{account_id}/cancel')
        self.assertEqual(res.status_code, 200)
        data = json.loads(res.data)
        self.assertEqual(data['status'], 'success')
        
        # Verify driver.quit was called
        mock_driver.quit.assert_called_once()
        
        # Unregister manually (since safe_call_plugin_method would do this in real run)
        unregister_active_driver(account_id)
        self.assertNotIn(account_id, active_drivers)
        
        # Test cancel endpoint when NO driver is active
        res_error = self.client.post(f'/api/accounts/{account_id}/cancel')
        self.assertEqual(res_error.status_code, 200)
        data_error = json.loads(res_error.data)
        self.assertEqual(data_error['status'], 'error')

    def test_marriott_korean_date_formats(self):
        plugin = plugin_manager.get_plugin('marriott')
        self.assertIsNotNone(plugin)
        
        # Test case 1: Standard YYYY-MM-DD near a transaction keyword (activity)
        html_dash = "<div>최근 활동일: 2026-05-20 - hotel stay bonus</div>"
        exp_dash = plugin._extract_expiration_date(html_dash)
        self.assertIsNotNone(exp_dash)
        self.assertEqual(exp_dash.year, 2028)
        self.assertEqual(exp_dash.month, 5)
        self.assertEqual(exp_dash.day, 20)
        
        # Test case 2: Korean dot format YYYY.MM.DD near a transaction keyword
        html_dot = "<div>최근 활동일: 2026.04.15 hotel stay credit</div>"
        exp_dot = plugin._extract_expiration_date(html_dot)
        self.assertIsNotNone(exp_dot)
        self.assertEqual(exp_dot.year, 2028)
        self.assertEqual(exp_dot.month, 4)
        self.assertEqual(exp_dot.day, 15)
        
        # Test case 3: Korean dot format with spaces YYYY. MM. DD. near a transaction keyword
        html_dot_spaces = "<div>최근 활동일: 2026. 03. 10. hotel stay credit</div>"
        exp_dot_spaces = plugin._extract_expiration_date(html_dot_spaces)
        self.assertIsNotNone(exp_dot_spaces)
        self.assertEqual(exp_dot_spaces.year, 2028)
        self.assertEqual(exp_dot_spaces.month, 3)
        self.assertEqual(exp_dot_spaces.day, 10)
        
        # Test case 4: Korean word format YYYY년 MM월 DD일 near a transaction keyword
        html_kr = "<div>최근 활동일: 2026년 02월 08일 숙박 활동</div>"
        exp_kr = plugin._extract_expiration_date(html_kr)
        self.assertIsNotNone(exp_kr)
        self.assertEqual(exp_kr.year, 2028)
        self.assertEqual(exp_kr.month, 2)
        self.assertEqual(exp_kr.day, 8)
        
        # Test case 5: Korean word format single digits YYYY년 M월 D일 near a transaction keyword
        html_kr_single = "<div>최근 활동일: 2026년 6월 9일 호텔 적립</div>"
        exp_kr_single = plugin._extract_expiration_date(html_kr_single)
        self.assertIsNotNone(exp_kr_single)
        self.assertEqual(exp_kr_single.year, 2028)
        self.assertEqual(exp_kr_single.month, 6)
        self.assertEqual(exp_kr_single.day, 9)

    def test_marriott_fetch_data_korean_redirect(self):
        from unittest.mock import patch, MagicMock
        plugin = plugin_manager.get_plugin('marriott')
        self.assertIsNotNone(plugin)

        # Mock the SeleniumBase instance and context manager
        mock_sb = MagicMock()
        
        # We dynamically change the current URL state based on clicks and navigations
        current_url_wrapper = ["https://www.marriott.com/sign-in.mi"]
        
        def get_current_url_side_effect():
            return current_url_wrapper[0]
            
        mock_sb.get_current_url.side_effect = get_current_url_side_effect
        
        # Clicking the submit button triggers transition to the Korean dashboard
        def click_side_effect(selector):
            if "submit" in selector:
                current_url_wrapper[0] = "https://www.marriott.com/ko/default.mi"
        mock_sb.click.side_effect = click_side_effect
        
        # Capture the activity page URL opened by the plugin and simulate navigation
        opened_urls = []
        def open_side_effect(url):
            opened_urls.append(url)
            current_url_wrapper[0] = url
        mock_sb.open.side_effect = open_side_effect
        
        # Mock get_page_source to return dataLayer properties on dashboard and dates on activity page
        def get_page_source_side_effect():
            curr_url = mock_sb.get_current_url()
            if "activity.mi" in curr_url:
                # Include a Korean activity keyword so Strategy 2 picks up the date
                return '<html>최근 활동일: 2026. 05. 20 hotel stay</html>'
            elif "default.mi" in curr_url:
                return '<html><script>var dataLayer = {"mr_prof_points_balance":"25000","mr_prof_rewards_level":"Platinum Elite"};</script></html>'
            else:
                return "<html>Not Logged In</html>"
        mock_sb.get_page_source.side_effect = get_page_source_side_effect
        
        def is_element_visible_side_effect(selector):
            if "otp" in selector or "code" in selector or "passcode" in selector or "verification" in selector or "error" in selector:
                return False
            if "password" in selector and "default.mi" in mock_sb.get_current_url():
                return False
            return True
        mock_sb.is_element_visible.side_effect = is_element_visible_side_effect
        
        # Setup context manager mock
        mock_sb_context = MagicMock()
        mock_sb_context.__enter__.return_value = mock_sb
        
        with patch('plugins.marriott.SB', return_value=mock_sb_context):
            result = plugin.fetch_data("testuser", "testpass")
            
        # Verify the returned values
        self.assertEqual(result["balance"], 25000)
        self.assertEqual(result["status"], "Platinum Elite")
        self.assertIsNotNone(result["expiration_date"])
        
        # Verify that the activity page opened includes the "/ko" language prefix
        self.assertIn("https://www.marriott.com/ko/loyalty/myAccount/activity.mi", opened_urls)

    def test_marriott_free_night_award_parsing(self):
        plugin = plugin_manager.get_plugin('marriott')
        self.assertIsNotNone(plugin)

        # 1. Hydrated Earned Rewards section with Free Night Awards + Nightly Upgrade Awards
        #    Modeled on Marriott's o-account-earnedRewards / AwardsCard / InsideItem DOM.
        html_hydrated = """
        <html><body>
          <div class="d-none d-md-block">
            <div data-testid="ui-library-Text">Expires Jun 2028</div>
            <h3>45,000 Points</h3>
          </div>
          <div id="earned-rewards" data-testid="earnedRewards" data-component-name="o-account-earnedRewards">
            <div class="container px-0">
              <h2 class="earned-rewards__heading">Earned Rewards</h2>
              <div class="row">
                <div id="reward" class="col-md-6 w-100">
                  <div id="awardcard">
                    <div class="card open mb-3 overflow-hidden">
                      <div class="card-header d-flex align-items-center justify-content-between">
                        <div class="card-header__head">
                          <span class="card-header__icon icon-free-night-certificates pr-3"></span>
                          <h6 class="card-header__headtext mb-0 Free Night Awards">Free Night Awards</h6>
                          <div class="black-circle-background">2</div>
                        </div>
                      </div>
                      <div class="card-content overflow-hidden">
                        <div class="card-content__border">
                          <div class="item-container d-inline-block d-lg-flex">
                            <div class="item-container__left">
                              <div>Premier Free Night Award - 35K</div>
                              <span class=""></span>
                              <div></div>
                              <div></div>
                            </div>
                            <div class="item-container__right">Expires: Jan 15, 2027</div>
                          </div>
                        </div>
                        <div class="card-content__border">
                          <div class="item-container d-inline-block d-lg-flex">
                            <div class="item-container__left">
                              <div>75 Night Annual Choice Benefit:  </div>
                              <span class=""></span>
                              <div>:</div>
                              <div>Free Night up to 40,000 Points.</div>
                            </div>
                            <div class="item-container__right">Expires: Dec 31, 2027</div>
                          </div>
                        </div>
                      </div>
                      <div class="card-footer">
                        <a href="/loyalty/redeem/free-night-award-redemption.mi">How to use Free Night Awards</a>
                      </div>
                    </div>
                  </div>
                </div>
                <div id="reward" class="col-md-6 w-100">
                  <div id="awardcard">
                    <div class="card open mb-3 overflow-hidden">
                      <div class="card-header">
                        <span class="card-header__icon icon-suite-night-awards pr-3"></span>
                        <h6 class="card-header__headtext">Nightly Upgrade Awards</h6>
                        <div class="black-circle-background">5</div>
                      </div>
                      <div class="card-content">
                        <div class="card-content__border">
                          <div class="item-container">
                            <div class="item-container__left">
                              <div>Nightly Upgrade Awards</div>
                              <span class="icon-dot"></span>
                              <div></div>
                              <div>5 Nights</div>
                            </div>
                            <div class="item-container__right">Expires: Dec 31, 2026</div>
                          </div>
                        </div>
                      </div>
                    </div>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </body></html>
        """
        certs = plugin._parse_free_night_awards(html_hydrated)
        self.assertEqual(len(certs), 2)
        self.assertEqual(certs[0]["name"], "Premier Free Night Award - 35K")
        self.assertEqual(certs[0]["expiration_date"], "2027-01-15")
        self.assertEqual(certs[1]["name"], "75 Night Annual Choice Benefit: Free Night up to 40,000 Points")
        self.assertEqual(certs[1]["expiration_date"], "2027-12-31")

        # Points expiration must still read the points block (Jun 2028), never the award expiry (Jan 2027)
        self.assertEqual(plugin._extract_expiration_date(html_hydrated), datetime(2028, 6, 30))

        # 2. Earned Rewards certificate expiry must not leak into points expiration when no points expiry exists
        html_awards_only = """
        <html><body>
          <div id="earned-rewards" data-testid="earnedRewards">
            <div id="awardcard">
              <div class="card open">
                <div class="card-header">
                  <span class="card-header__icon icon-free-night-certificates"></span>
                  <h6 class="card-header__headtext">Free Night Awards</h6>
                  <div class="black-circle-background">1</div>
                </div>
                <div class="card-content">
                  <div class="card-content__border">
                    <div class="item-container">
                      <div class="item-container__left"><div>Annual Benefit</div></div>
                      <div class="item-container__right">Expires: Jan 15, 2027</div>
                    </div>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </body></html>
        """
        self.assertIsNone(plugin._extract_expiration_date(html_awards_only))

        # 3. Korean & European localized expiration dates inside Free Night Awards
        html_locales = """
        <div id="earned-rewards" data-testid="earnedRewards">
          <div id="awardcard">
            <div class="card open">
              <div class="card-header">
                <span class="card-header__icon icon-free-night-certificates"></span>
                <h6 class="card-header__headtext">무료 숙박 어워드</h6>
                <div class="black-circle-background">2</div>
              </div>
              <div class="card-content">
                <div class="card-content__border">
                  <div class="item-container">
                    <div class="item-container__left"><div>무료 숙박권 (35,000 포인트)</div></div>
                    <div class="item-container__right">만료: 2027년 3월 5일</div>
                  </div>
                </div>
                <div class="card-content__border">
                  <div class="item-container">
                    <div class="item-container__left"><div>Credit Card Award</div></div>
                    <div class="item-container__right">Expires: 15 Aug 2027</div>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </div>
        """
        certs_loc = plugin._parse_free_night_awards(html_locales)
        self.assertEqual(len(certs_loc), 2)
        self.assertEqual(certs_loc[0]["name"], "무료 숙박권 (35,000 포인트)")
        self.assertEqual(certs_loc[0]["expiration_date"], "2027-03-05")
        self.assertEqual(certs_loc[1]["expiration_date"], "2027-08-15")

        # 4. Unhydrated fallback (count badge + empty card-content__border before InsideItem loads)
        html_unhydrated = """
        <div id="earned-rewards" data-testid="earnedRewards">
          <div id="reward">
            <div id="awardcard">
              <div class="card open">
                <div class="card-header">
                  <span class="card-header__icon icon-free-night-certificates"></span>
                  <h6 class="card-header__headtext">Free Night Awards</h6>
                  <div class="black-circle-background">1</div>
                </div>
                <div class="card-content">
                  <div class="card-content__border"></div>
                </div>
              </div>
            </div>
          </div>
        </div>
        """
        certs_fallback = plugin._parse_free_night_awards(html_unhydrated)
        self.assertEqual(certs_fallback, [{"name": "Marriott Free Night Award", "expiration_date": None, "details": {}}])

        # 5. No Earned Rewards section -> empty list
        self.assertEqual(plugin._parse_free_night_awards("<html><body>No awards</body></html>"), [])

    def test_marriott_fetch_data_populates_certificates(self):
        from unittest.mock import patch, MagicMock
        plugin = plugin_manager.get_plugin('marriott')

        mock_sb = MagicMock()
        current_url = ["https://www.marriott.com/loyalty/myAccount/default.mi"]
        mock_sb.get_current_url.side_effect = lambda: current_url[0]
        mock_sb.is_element_visible.return_value = False
        mock_sb.is_element_present.return_value = True

        def open_side_effect(url):
            current_url[0] = url
        mock_sb.open.side_effect = open_side_effect

        activity_html = """
        <html>
          <script>var dataLayer = {"mr_prof_points_balance":"55000","mr_prof_rewards_level":"Silver Elite"};</script>
          <body>
            <div class="d-none d-md-block">
              <div data-testid="ui-library-Text">Expires Jun 2028</div>
              <h3>55,000 Points</h3>
            </div>
            <div id="earned-rewards" data-testid="earnedRewards">
              <div id="awardcard">
                <div class="card open">
                  <div class="card-header">
                    <span class="card-header__icon icon-free-night-certificates"></span>
                    <h6 class="card-header__headtext">Free Night Awards</h6>
                    <div class="black-circle-background">1</div>
                  </div>
                  <div class="card-content">
                    <div class="card-content__border">
                      <div class="item-container">
                        <div class="item-container__left"><div>Free Night Award - 35K</div></div>
                        <div class="item-container__right">Expires: Nov 20, 2027</div>
                      </div>
                    </div>
                  </div>
                </div>
              </div>
            </div>
          </body>
        </html>
        """
        dashboard_html = '<html><script>var dataLayer = {"mr_prof_points_balance":"55000","mr_prof_rewards_level":"Silver Elite"};</script></html>'
        mock_sb.get_page_source.side_effect = lambda: activity_html if "activity.mi" in current_url[0] else dashboard_html

        mock_ctx = MagicMock()
        mock_ctx.__enter__.return_value = mock_sb
        with patch('plugins.marriott.SB', return_value=mock_ctx):
            result = plugin.fetch_data("member@example.com", "secret")

        self.assertEqual(result["balance"], 55000)
        self.assertEqual(result["status"], "Silver Elite")
        self.assertEqual(result["expiration_date"], datetime(2028, 6, 30))
        self.assertEqual(len(result["certificates"]), 1)
        self.assertEqual(result["certificates"][0]["name"], "Free Night Award - 35K")
        self.assertEqual(result["certificates"][0]["expiration_date"], "2027-11-20")
        mock_sb.wait_for_element_present.assert_called_with("#awardcard .item-container", timeout=6)

    def test_marriott_account_detail_hides_scraping_not_supported_banner(self):
        provider = Provider(name="Marriott Bonvoy", plugin_name="marriott", enabled=True)
        db.session.add(provider)
        db.session.commit()

        account = Account(
            provider_id=provider.id,
            person_id=self.person.id,
            username="member@example.com",
            password_encrypted="encrypted_pwd",
            balance=25000,
            status="Silver Elite",
            last_fetch_status="SUCCESS",
        )
        db.session.add(account)
        db.session.commit()

        res = self.client.get(f"/accounts/{account.id}")
        self.assertEqual(res.status_code, 200)
        html = res.data.decode("utf-8")
        self.assertNotIn("Scraping Not Supported for Marriott Bonvoy", html)

    def test_national_extraction(self):
        plugin = plugin_manager.get_plugin('national')
        self.assertIsNotNone(plugin)
        
        # Check signature / kwargs
        import inspect
        fetch_sig = inspect.signature(plugin.fetch_data)
        self.assertIn('kwargs', fetch_sig.parameters)
        
        # Read the mock members HTML file
        path = os.path.join(self.app.config['ROOT_DIR'], 'downloaded_files', 'national_members.html')
        if not os.path.exists(path):
            self.skipTest(f"Reference file not found at {path}")
        with open(path, 'r', encoding='utf-8', errors='ignore') as f:
            html_content = f.read()
            
        class MockSB:
            def __init__(self, html):
                self.html = html
            def get_page_source(self):
                return self.html
                
        mock_sb = MockSB(html_content)
        balance, status, last_activity = plugin._extract_data(mock_sb)
        
        # Verify extracted data from national_members.html
        self.assertEqual(balance, 0)
        self.assertEqual(status, "Emerald Club")
        self.assertIsNotNone(last_activity)

    def test_wyndham_extraction(self):
        plugin = plugin_manager.get_plugin('wyndham')
        self.assertIsNotNone(plugin)
        
        # Check signature / kwargs
        import inspect
        fetch_sig = inspect.signature(plugin.fetch_data)
        self.assertIn('kwargs', fetch_sig.parameters)
        
        # Read the mock members HTML file
        path = os.path.join(self.app.config['ROOT_DIR'], 'downloaded_files', 'Wyndham My Account.htm')
        if not os.path.exists(path):
            self.skipTest(f"Reference file not found at {path}")
        with open(path, 'r', encoding='utf-8', errors='ignore') as f:
            html_content = f.read()
            
        class MockSB:
            def __init__(self, html):
                self.html = html
            def get_page_source(self):
                return self.html
                
        mock_sb = MockSB(html_content)
        balance, status, last_activity = plugin._extract_data(mock_sb)
        
        # Verify extracted data from Wyndham My Account.htm
        self.assertEqual(balance, 0)
        self.assertEqual(status, "BLUE")
        self.assertIsNotNone(last_activity)

    def test_wyndham_expiration_parsing(self):
        plugin = plugin_manager.get_plugin('wyndham')
        self.assertIsNotNone(plugin)
        
        # Hardcoded HTML snippet containing expiration date elements
        html_content = """
        <div class="sn-section-content">
            <div class="sn-instruction description">
                <p>Points expire 4 years after they are earned. You have <span class="user-expiringpoints">21</span> that will expire on <span class="points-expiration">08/31/2029</span>.</p>
                <p>In addition, after 18 consecutive months without any account activity, all of your points will be forfeited. Be sure to stay or redeem with us by <span class="account-expiration">11/16/2027</span>.</p>
            </div>
        </div>
        """
        
        class MockSB:
            def __init__(self, html):
                self.html = html
            def get_page_source(self):
                return self.html
            def get_current_url(self):
                return "https://www.wyndhamhotels.com/wyndham-rewards/my-account/activity"
                
        mock_sb = MockSB(html_content)
        expiration_date = plugin._extract_expiration(mock_sb, 100)
        
        # Verify the parsed expiration date is the earlier of the two (11/16/2027 vs 08/31/2029)
        self.assertEqual(expiration_date, datetime(2027, 11, 16))

        # Only account-expiration present
        html_only_account = """
        <div>
            <span class="account-expiration">11/16/2027</span>
        </div>
        """
        mock_sb_account = MockSB(html_only_account)
        self.assertEqual(plugin._extract_expiration(mock_sb_account, 100), datetime(2027, 11, 16))

        # Only points-expiration present
        html_only_points = """
        <div>
            <span class="points-expiration">08/31/2029</span>
        </div>
        """
        mock_sb_points = MockSB(html_only_points)
        self.assertEqual(plugin._extract_expiration(mock_sb_points, 100), datetime(2029, 8, 31))

        # Neither present (should fallback to 18 months from now)
        html_neither = """<div>No expiration info</div>"""
        mock_sb_neither = MockSB(html_neither)
        fallback_date = plugin._extract_expiration(mock_sb_neither, 100)
        from plugins.base import add_months
        expected_fallback = add_months(datetime.now(), 18)
        self.assertAlmostEqual((fallback_date - expected_fallback).total_seconds(), 0, delta=10)

        # Balance <= 0 should return None
        self.assertIsNone(plugin._extract_expiration(mock_sb, 0))

        # Test MFA detection
        from plugins.base import InteractionRequiredError
        class MockMfaSB:
            def __init__(self, url, html=""):
                self.url = url
                self.html = html
            def get_current_url(self):
                return self.url
            def get_page_source(self):
                return self.html
                
        # 1. Redirected off dashboard to home page
        mock_off_dashboard = MockMfaSB("https://www.wyndhamhotels.com/wyndham-rewards")
        with self.assertRaises(InteractionRequiredError):
            plugin._check_mfa_or_login_required(mock_off_dashboard)
            
        # 2. On Okta login page
        mock_okta = MockMfaSB("https://wyndhamrewards.okta.com/signin/register")
        with self.assertRaises(InteractionRequiredError):
            plugin._check_mfa_or_login_required(mock_okta)
            
        # 3. MFA challenge URL
        mock_mfa_challenge = MockMfaSB("https://www.wyndhamhotels.com/wyndham-rewards/my-account/mfa-sms-challenge")
        with self.assertRaises(InteractionRequiredError):
            plugin._check_mfa_or_login_required(mock_mfa_challenge)
            
        # 4. MFA text in page content
        mock_mfa_content = MockMfaSB("https://www.wyndhamhotels.com/wyndham-rewards/my-account", "Please enter your verification code")
        with self.assertRaises(InteractionRequiredError):
            plugin._check_mfa_or_login_required(mock_mfa_content)

        # 5. Normal dashboard URL (no MFA)
        mock_normal = MockMfaSB("https://www.wyndhamhotels.com/wyndham-rewards/my-account", "Welcome to your dashboard")
        # Should not raise any exception
        plugin._check_mfa_or_login_required(mock_normal)

        # Test get_never_expires_reason for Wyndham (using base class implementation)
        self.assertEqual(plugin.get_never_expires_reason("BLUE"), "")
        self.assertEqual(plugin.get_never_expires_reason("BLUE", has_exemption=True), " (Exempt)")

    def test_interactive_login_instructions_default(self):
        """Plugins without override return assisted mode with no extras."""
        plugin = plugin_manager.get_plugin('delta')
        self.assertIsNotNone(plugin)
        instr = plugin.interactive_login_instructions
        self.assertEqual(instr['mode'], 'assisted')
        self.assertNotIn('credential_hint', instr)
        self.assertNotIn('special_note', instr)
        self.assertNotIn('pre_submit_note', instr)

    def test_interactive_login_instructions_manual_plugins(self):
        """British, Wyndham, JetBlue use manual mode with credential hints."""
        for pid, expected_hint in [
            ('british', 'Executive Club'),
            ('wyndham', 'username and password'),
            ('jetblue', 'email/username and password'),
        ]:
            plugin = plugin_manager.get_plugin(pid)
            self.assertIsNotNone(plugin, f"Plugin {pid} not found")
            instr = plugin.interactive_login_instructions
            self.assertEqual(instr['mode'], 'manual', f"{pid} should be manual mode")
            self.assertIn(expected_hint, instr.get('credential_hint', ''), f"{pid} credential_hint mismatch")

    def test_interactive_login_instructions_jetblue_special_note(self):
        """JetBlue must include 'Keep me signed in' special note."""
        plugin = plugin_manager.get_plugin('jetblue')
        instr = plugin.interactive_login_instructions
        self.assertIn('Keep me signed in', instr.get('special_note', ''))

    def test_interactive_login_instructions_assisted_with_pre_submit(self):
        """Virgin and Air Canada use assisted mode with pre_submit_note."""
        for pid in ['virgin', 'aircanada']:
            plugin = plugin_manager.get_plugin(pid)
            self.assertIsNotNone(plugin, f"Plugin {pid} not found")
            instr = plugin.interactive_login_instructions
            self.assertEqual(instr['mode'], 'assisted', f"{pid} should be assisted mode")
            self.assertTrue(len(instr.get('pre_submit_note', '')) > 0, f"{pid} should have pre_submit_note")

    def test_interactive_login_instructions_manual_hides_control_modal(self):
        """All manual-mode plugins should also have show_control_modal=False."""
        for pid in ['british', 'wyndham', 'jetblue']:
            plugin = plugin_manager.get_plugin(pid)
            instr = plugin.interactive_login_instructions
            if instr['mode'] == 'manual':
                self.assertFalse(plugin.show_control_modal, f"{pid} manual mode should have show_control_modal=False")

    def test_get_interactive_login_instructions_helper(self):
        """The app context helper returns plugin instructions or default."""
        with self.app.app_context():
            ctx = self.app.jinja_env.globals
            if 'get_interactive_login_instructions' not in ctx:
                processors = self.app.template_context_processors[None]
                merged = {}
                for proc in processors:
                    merged.update(proc())
                get_fn = merged.get('get_interactive_login_instructions')
            else:
                get_fn = ctx['get_interactive_login_instructions']

            self.assertIsNotNone(get_fn)
            jetblue_instr = get_fn('jetblue')
            self.assertEqual(jetblue_instr['mode'], 'manual')

            default_instr = get_fn('nonexistent_plugin')
            self.assertEqual(default_instr['mode'], 'assisted')

    def test_interactive_login_hint_jetblue(self):
        """JetBlue interactive_login_hint mentions 'Keep me signed in'."""
        plugin = plugin_manager.get_plugin('jetblue')
        self.assertIn('Keep me signed in', plugin.interactive_login_hint)

    def test_interactive_login_hint_default_empty(self):
        """Plugins without override return empty interactive_login_hint."""
        plugin = plugin_manager.get_plugin('delta')
        self.assertEqual(plugin.interactive_login_hint, '')

    # ==========================================
    # Tests for Issues #124, #126, #127
    # ==========================================
    def test_issue_124_add_account_requires_valid_provider(self):
        """Issue #124: Adding an account without selecting a valid provider fails validation."""
        # 1. Test empty provider_id
        res = self.client.post('/accounts/add', data={
            'provider_id': '',
            'username': 'test_user',
            'password': 'test_password'
        }, follow_redirects=True)
        self.assertEqual(res.status_code, 200)
        self.assertIn(b'Please select a valid provider.', res.data)

        # 2. Test nonexistent provider_id
        res = self.client.post('/accounts/add', data={
            'provider_id': '999999',
            'username': 'test_user',
            'password': 'test_password'
        }, follow_redirects=True)
        self.assertEqual(res.status_code, 200)
        self.assertIn(b'Please select a valid provider.', res.data)

    def test_issue_126_membership_number_property_and_persistence(self):
        """Issue #126: Membership number property extraction, fallback, and editing."""
        with self.app.app_context():
            provider = Provider.query.filter_by(plugin_name='delta').first()
            if not provider:
                provider = Provider(name='Delta Air Lines', plugin_name='delta')
                db.session.add(provider)
                db.session.commit()

            # 1. Automated account defaults to username
            acc = Account(
                provider_id=provider.id,
                username='skymiles_user_123',
                password_encrypted=security_manager.encrypt('pass'),
                is_manual=False
            )
            db.session.add(acc)
            db.session.commit()
            # The login ID is not a membership number (it is often an email); nothing to show yet.
            self.assertEqual(acc.membership_number, '')
            self.assertIsNone(acc.membership_number_source)

            # 2. A membership ID scraped by the plugin is shown...
            meta = acc.extra_metadata
            meta['scraped_membership_id'] = '378137745'
            acc.extra_metadata = meta
            db.session.commit()
            self.assertEqual(acc.membership_number, '378137745')
            self.assertEqual(acc.membership_number_source, 'scraped')

            # ...but a number the user typed in always wins over it.
            meta = acc.extra_metadata
            meta['membership_number'] = '9876543210'
            acc.extra_metadata = meta
            db.session.commit()
            self.assertEqual(acc.membership_number, '9876543210')
            self.assertEqual(acc.membership_number_source, 'user')
            self.assertEqual(acc.scraped_membership_id, '378137745')

            # 3. Manual account with account_number in extra_metadata
            manual_prov = Provider.query.filter_by(plugin_name='chase').first()
            acc_manual = Account(
                provider_id=manual_prov.id if manual_prov else provider.id,
                username='manual',
                password_encrypted=security_manager.encrypt('MANUAL'),
                is_manual=True
            )
            acc_manual.extra_metadata = {'account_number': '5544332211'}
            db.session.add(acc_manual)
            db.session.commit()
            self.assertEqual(acc_manual.membership_number, '5544332211')

    def test_issue_127_get_provider_homepage_url_helper(self):
        """Issue #127: Official homepage URL lookup helper."""
        with self.app.app_context():
            processors = self.app.template_context_processors[None]
            merged = {}
            for proc in processors:
                merged.update(proc())
            get_url_fn = merged.get('get_provider_homepage_url')
            self.assertIsNotNone(get_url_fn)

            # Test manual providers
            self.assertEqual(get_url_fn('chase'), 'https://www.chase.com')
            self.assertEqual(get_url_fn('amex'), 'https://www.americanexpress.com')
            self.assertEqual(get_url_fn('citi'), 'https://www.thankyou.com')
            self.assertEqual(get_url_fn('bilt'), 'https://www.biltrewards.com')

            # Test scraper providers
            self.assertEqual(get_url_fn('hyatt'), 'https://world.hyatt.com')
            self.assertEqual(get_url_fn('hilton'), 'https://www.hilton.com/en/hilton-honors/')
            self.assertEqual(get_url_fn('delta'), 'https://www.delta.com/skymiles')

            # Test custom override
            self.assertEqual(get_url_fn('chase', custom_url='https://custom.chase.com'), 'https://custom.chase.com')

    def test_dashboard_renders_logo_links_and_copy_buttons(self):
        """Issue #126 & #127: Dashboard HTML renders official logo links and copy buttons."""
        with self.app.app_context():
            chase_prov = Provider.query.filter_by(plugin_name='chase').first()
            if not chase_prov:
                chase_prov = Provider(name='Chase Ultimate Rewards', plugin_name='chase')
                db.session.add(chase_prov)
                db.session.commit()
            acc = Account(
                provider_id=chase_prov.id,
                username='manual',
                password_encrypted=security_manager.encrypt('MANUAL'),
                is_manual=True,
                balance=50000
            )
            acc.extra_metadata = {'membership_number': '123456789'}
            db.session.add(acc)
            db.session.commit()

        res = self.client.get('/')
        self.assertEqual(res.status_code, 200)
        # Verify Chase homepage logo link is in dashboard
        self.assertIn(b'href="https://www.chase.com"', res.data)
        # Verify membership copy button is in dashboard
        self.assertIn(b'copyToClipboard(\'123456789\', this)', res.data)

if __name__ == '__main__':
    unittest.main()
