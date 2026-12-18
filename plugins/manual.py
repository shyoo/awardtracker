"""
Manual tracking plugins for credit card and other rewards programs.
These accounts do not use any browser automation — balances are entered
manually by the user.  No credentials are ever required or stored.
"""
from abc import abstractmethod
from .base import ProviderPlugin, PluginError


class _ManualBase(ProviderPlugin):
    """Abstract base shared by all manually-tracked providers."""

    @property
    @abstractmethod
    def name(self) -> str:
        pass

    @property
    @abstractmethod
    def plugin_id(self) -> str:
        pass

    @property
    def is_manual(self) -> bool:
        return True

    def fetch_data(self, username: str, password: str, profile_dir: str = None, **kwargs):
        raise PluginError(
            f"{self.name} is a manually-tracked account. "
            "Please use the 'Update Balance' button to record your current balance."
        )

    def interactive_login(self, username: str, password: str, profile_dir: str = None, **kwargs) -> None:
        raise PluginError(
            f"{self.name} is a manually-tracked account and does not require login."
        )


class _CreditCardManualBase(_ManualBase):
    """Manually-tracked credit card programs whose points do not expire while open."""

    def points_never_expire(self, status: str = None, has_exemption: bool = False) -> bool:
        return True

    def get_expiration_policy_description(self, status: str = None) -> str:
        return "Points do not expire as long as your card account remains open."


# ---------------------------------------------------------------------------
# Pre-defined popular credit card reward programs
# ---------------------------------------------------------------------------

class ChaseUltimateRewardsPlugin(_CreditCardManualBase):
    @property
    def name(self) -> str:
        return "Chase Ultimate Rewards"

    @property
    def plugin_id(self) -> str:
        return "chase"

    @property
    def logo_domain(self) -> str:
        return "chase.com"

    @property
    def default_cpp(self) -> float:
        return 2.05

    @property
    def homepage_url(self) -> str:
        return "https://www.chase.com"


class AmexMembershipRewardsPlugin(_CreditCardManualBase):
    @property
    def name(self) -> str:
        return "Amex Membership Rewards"

    @property
    def plugin_id(self) -> str:
        return "amex"

    @property
    def logo_domain(self) -> str:
        return "americanexpress.com"

    @property
    def default_cpp(self) -> float:
        return 2.0

    @property
    def homepage_url(self) -> str:
        return "https://www.americanexpress.com"


class CitiThankYouPlugin(_CreditCardManualBase):
    @property
    def name(self) -> str:
        return "Citi ThankYou Rewards"

    @property
    def plugin_id(self) -> str:
        return "citi"

    @property
    def logo_domain(self) -> str:
        return "citi.com"

    @property
    def default_cpp(self) -> float:
        return 1.9

    @property
    def homepage_url(self) -> str:
        return "https://www.thankyou.com"


class CapitalOneMilesPlugin(_CreditCardManualBase):
    @property
    def name(self) -> str:
        return "Capital One Miles"

    @property
    def plugin_id(self) -> str:
        return "capitalone"

    @property
    def logo_domain(self) -> str:
        return "capitalone.com"

    @property
    def default_cpp(self) -> float:
        return 1.85

    @property
    def homepage_url(self) -> str:
        return "https://www.capitalone.com"


class WellsFargoRewardsPlugin(_CreditCardManualBase):
    @property
    def name(self) -> str:
        return "Wells Fargo Rewards"

    @property
    def plugin_id(self) -> str:
        return "wellsfargo"

    @property
    def logo_domain(self) -> str:
        return "wellsfargo.com"

    @property
    def default_cpp(self) -> float:
        return 0.9

    @property
    def homepage_url(self) -> str:
        return "https://www.wellsfargo.com"


class BiltRewardsPlugin(_CreditCardManualBase):
    @property
    def name(self) -> str:
        return "Bilt Rewards"

    @property
    def plugin_id(self) -> str:
        return "bilt"

    @property
    def logo_domain(self) -> str:
        return "biltrewards.com"

    @property
    def default_cpp(self) -> float:
        return 1.25

    @property
    def homepage_url(self) -> str:
        return "https://www.biltrewards.com"


# ---------------------------------------------------------------------------
# Generic manual entry provider (user-defined programs)
# ---------------------------------------------------------------------------

class ManualEntryPlugin(_ManualBase):
    @property
    def name(self) -> str:
        return "Custom Program Entry"

    @property
    def plugin_id(self) -> str:
        return "manual"

    @property
    def default_cpp(self) -> float:
        return 1.0
