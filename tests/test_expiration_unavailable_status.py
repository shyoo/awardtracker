"""Tests for explicit 'Data not available' and Hilton 'Data not available (expiry can be at risk)' statuses (Issue #84)."""
import os
import sys
import unittest
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import create_app
from core.extensions import db
from core.models import Account, Person, Provider, Settings
from core.security import security_manager
from services.expiration import annotate_account_expiration, points_never_expire
from services import portfolio


class TestConfig:
    TESTING = True
    SQLALCHEMY_DATABASE_URI = 'sqlite:///:memory:'
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    WTF_CSRF_ENABLED = False
    SECRET_KEY = 'test-key-unavailable-status'
    ROOT_DIR = '.'


class TestPointsNeverExpirePolicy(unittest.TestCase):
    """Verify which programs genuinely never expire vs. those that require a parsed date."""

    def test_lifetime_non_expiring_programs(self):
        for pid in ('delta', 'jetblue', 'southwest', 'united', 'virgin'):
            with self.subTest(plugin_id=pid):
                self.assertTrue(points_never_expire(pid, 'Member', has_exemption=False))
                self.assertTrue(points_never_expire(pid, None, has_exemption=False))

    def test_credit_card_manual_programs_never_expire(self):
        for pid in ('chase', 'amex', 'citi', 'capitalone', 'wellsfargo', 'bilt'):
            with self.subTest(plugin_id=pid):
                self.assertTrue(points_never_expire(pid, None, has_exemption=False))

    def test_generic_manual_requires_exemption_to_claim_never_expires(self):
        self.assertFalse(points_never_expire('manual', None, has_exemption=False))
        self.assertTrue(points_never_expire('manual', None, has_exemption=True))

    def test_expiring_and_unsupported_programs_return_false_without_exemption(self):
        expiring_ids = (
            'hilton', 'marriott', 'hyatt', 'american', 'alaska', 'avianca',
            'british', 'wyndham', 'ana', 'asiana', 'eva', 'jal', 'korean',
            'caesars', 'hertz', 'enterprise', 'national', 'avis',
        )
        for pid in expiring_ids:
            with self.subTest(plugin_id=pid):
                self.assertFalse(points_never_expire(pid, 'Member', has_exemption=False))
                self.assertTrue(points_never_expire(pid, 'Member', has_exemption=True))

    def test_status_dependent_programs(self):
        # IHG: Elite tiers never expire; Club Member does expire
        self.assertFalse(points_never_expire('ihg', 'Club Member', has_exemption=False))
        for tier in ('Silver Elite', 'Gold Elite', 'Platinum Elite', 'Diamond Elite'):
            self.assertTrue(points_never_expire('ihg', tier, has_exemption=False))

        # Air Canada: Elite tiers never expire; standard Aeroplan does expire
        self.assertFalse(points_never_expire('aircanada', 'Aeroplan Member', has_exemption=False))
        for tier in ('Aeroplan 25K', 'Elite 50K', 'Super Elite'):
            self.assertTrue(points_never_expire('aircanada', tier, has_exemption=False))

        # Marriott: Lifetime Elite never expires; standard Elite tiers still expire after 24m inactivity
        self.assertFalse(points_never_expire('marriott', 'Silver Elite', has_exemption=False))
        self.assertFalse(points_never_expire('marriott', 'Titanium Elite', has_exemption=False))
        self.assertTrue(points_never_expire('marriott', 'Lifetime Platinum Elite', has_exemption=False))


class TestExpirationUnavailableRendering(unittest.TestCase):
    """End-to-end verification of annotation, dashboard, detail page, and portfolio API."""

    def setUp(self):
        self.app = create_app(TestConfig)
        self.client = self.app.test_client()
        self.ctx = self.app.app_context()
        self.ctx.push()
        db.create_all()

        self.person = Person(name='Alex', color='#4f46e5')
        db.session.add(self.person)
        db.session.add_all([
            Settings(key='warning_threshold', value='30'),
            Settings(key='advisory_threshold', value='90'),
        ])
        db.session.commit()
        security_manager.initialize_with_password('test-password')

    def tearDown(self):
        security_manager.fernet = None
        db.session.remove()
        db.drop_all()
        self.ctx.pop()

    def _add_account(self, plugin_name, provider_name, balance=10000, status='Member',
                     expiration_date=None, has_exemption=False, expiration_meta=None,
                     is_manual=False):
        provider = Provider.query.filter_by(plugin_name=plugin_name).first()
        if not provider:
            provider = Provider(name=provider_name, plugin_name=plugin_name, enabled=True)
            db.session.add(provider)
            db.session.flush()
        acc = Account(
            provider_id=provider.id,
            person_id=self.person.id,
            username=f'{plugin_name}_user@example.com',
            password_encrypted='enc',
            balance=balance,
            status=status,
            expiration_date=expiration_date,
            has_exemption=has_exemption,
            is_manual=is_manual,
            last_fetch_status='SUCCESS',
        )
        if expiration_meta:
            acc.expiration_meta = expiration_meta
        db.session.add(acc)
        db.session.commit()
        return acc

    def test_marriott_missing_date_renders_data_not_available(self):
        acc = self._add_account('marriott', 'Marriott Bonvoy', balance=48000, status='Silver Elite')
        now = datetime(2026, 12, 17)
        annotate_account_expiration(acc, now, 30, 90)
        self.assertEqual(acc.expiration_status, 'unavailable')
        self.assertIsNone(acc.days_left)

        dash_html = self.client.get('/').data.decode()
        self.assertIn('Data not available', dash_html)
        self.assertNotIn('Never Expires', dash_html)
        self.assertNotIn('expiry can be at risk', dash_html)

        detail_html = self.client.get(f'/accounts/{acc.id}').data.decode()
        self.assertIn('Data not available', detail_html)
        self.assertNotIn('Never Expires', detail_html)

    def test_hilton_missing_date_renders_data_not_available_at_risk(self):
        acc = self._add_account('hilton', 'Hilton Honors', balance=25000, status='Gold')
        now = datetime(2026, 12, 17)
        annotate_account_expiration(acc, now, 30, 90)
        self.assertEqual(acc.expiration_status, 'at_risk')
        self.assertIsNone(acc.days_left)

        dash_html = self.client.get('/').data.decode()
        self.assertIn('Data not available (expiry can be at risk)', dash_html)
        self.assertNotIn('Never Expires', dash_html)

        detail_html = self.client.get(f'/accounts/{acc.id}').data.decode()
        self.assertIn('Data not available (expiry can be at risk)', detail_html)
        self.assertNotIn('Never Expires', detail_html)

    def test_non_expiring_and_exempt_accounts_still_render_never_expires(self):
        ua = self._add_account('united', 'United Airlines', balance=50000, status='Member')
        ihg_elite = self._add_account('ihg', 'IHG One Rewards', balance=30000, status='Diamond Elite')
        marriott_lifetime = self._add_account('marriott', 'Marriott Bonvoy', balance=60000, status='Lifetime Platinum Elite')
        marriott_exempt = self._add_account('marriott', 'Marriott Bonvoy', balance=20000, status='Silver Elite', has_exemption=True)
        hilton_exempt = self._add_account('hilton', 'Hilton Honors', balance=15000, status='Member', has_exemption=True)
        chase = self._add_account('chase', 'Chase Ultimate Rewards', balance=80000, is_manual=True)

        now = datetime(2026, 12, 17)
        for acc, expected_text in (
            (ua, 'Never Expires'),
            (ihg_elite, 'Never Expires (Elite)'),
            (marriott_lifetime, 'Never Expires (Lifetime)'),
            (marriott_exempt, 'Never Expires (Exempt)'),
            (hilton_exempt, 'Never Expires (Exempt)'),
            (chase, 'Never Expires'),
        ):
            with self.subTest(provider=acc.provider.plugin_name, status=acc.status, exempt=acc.has_exemption):
                annotate_account_expiration(acc, now, 30, 90)
                self.assertEqual(acc.expiration_status, 'none')
                detail_html = self.client.get(f'/accounts/{acc.id}').data.decode()
                self.assertIn(expected_text, detail_html)
                self.assertNotIn('Data not available', detail_html)

    def test_non_elite_ihg_and_unsupported_programs_render_data_not_available(self):
        ihg_club = self._add_account('ihg', 'IHG One Rewards', balance=12000, status='Club Member')
        caesars = self._add_account('caesars', 'Caesars Rewards', balance=8000, status='Gold')
        hertz = self._add_account('hertz', 'Hertz Gold+ Rewards', balance=4000, status='Five Star')
        ac_std = self._add_account('aircanada', 'Air Canada Aeroplan', balance=18000, status='Member')

        now = datetime(2026, 12, 17)
        for acc in (ihg_club, caesars, hertz, ac_std):
            with self.subTest(provider=acc.provider.plugin_name):
                annotate_account_expiration(acc, now, 30, 90)
                self.assertEqual(acc.expiration_status, 'unavailable')
                detail_html = self.client.get(f'/accounts/{acc.id}').data.decode()
                self.assertIn('Data not available', detail_html)
                self.assertNotIn('Never Expires', detail_html)

    def test_known_expiration_date_overrides_unavailable(self):
        future_dt = datetime.utcnow() + timedelta(days=400)
        acc = self._add_account('marriott', 'Marriott Bonvoy', balance=48000, status='Silver Elite',
                                expiration_date=future_dt)
        annotate_account_expiration(acc, datetime.utcnow(), 30, 90)
        self.assertEqual(acc.expiration_status, 'safe')
        detail_html = self.client.get(f'/accounts/{acc.id}').data.decode()
        self.assertIn(future_dt.strftime('%Y-%m-%d'), detail_html)
        self.assertNotIn('Data not available', detail_html)

    def test_zero_balance_does_not_claim_unavailable_or_at_risk(self):
        marriott_zero = self._add_account('marriott', 'Marriott Bonvoy', balance=0, status='Member')
        hilton_zero = self._add_account('hilton', 'Hilton Honors', balance=0, status='Member')
        now = datetime(2026, 12, 17)
        for acc in (marriott_zero, hilton_zero):
            annotate_account_expiration(acc, now, 30, 90)
            self.assertEqual(acc.expiration_status, 'none')

    def test_korean_air_earliest_batch_vs_missing_data(self):
        now = datetime(2026, 12, 17)
        ke_with_batch = self._add_account(
            'korean', 'Korean Air', balance=50000, status='SKYPASS',
            expiration_meta={'earliest_expiring_date': '2027-12-31', 'earliest_expiring_amount': 10000},
        )
        annotate_account_expiration(ke_with_batch, now, 30, 90)
        self.assertEqual(ke_with_batch.expiration_status, 'safe')

        ke_missing = self._add_account('korean', 'Korean Air', balance=50000, status='SKYPASS')
        annotate_account_expiration(ke_missing, now, 30, 90)
        self.assertEqual(ke_missing.expiration_status, 'unavailable')

    def test_portfolio_views_expose_unavailable_and_at_risk_cleanly(self):
        mb = self._add_account('marriott', 'Marriott Bonvoy', balance=48000, status='Silver Elite')
        hh = self._add_account('hilton', 'Hilton Honors', balance=25000, status='Gold')
        ua = self._add_account('united', 'United Airlines', balance=50000, status='Premier Gold')

        listed = {a['id']: a for a in portfolio.list_accounts()}
        self.assertEqual(listed[mb.id]['expiration_status'], 'unavailable')
        self.assertEqual(listed[hh.id]['expiration_status'], 'at_risk')
        self.assertEqual(listed[ua.id]['expiration_status'], 'none')

        mb_detail = portfolio.get_account(mb.id)
        hh_detail = portfolio.get_account(hh.id)
        self.assertEqual(mb_detail['expiration_status'], 'unavailable')
        self.assertIsNone(mb_detail['never_expires_reason'])
        self.assertEqual(hh_detail['expiration_status'], 'at_risk')
        self.assertIsNone(hh_detail['never_expires_reason'])


if __name__ == '__main__':
    unittest.main()
