"""Commercial cap and acquired-rights policy: no provider or database writes."""
import unittest

from modules.registry import BUSINESS_MODULE_REGISTRY
from payments.addons import ADDONS_BY_CODE, addon_quantity_change_allowed
from payments.plans import get_plan

class CommercialModulePolicyTest(unittest.TestCase):
    def test_new_module_addon_disabled(self):
        self.assertFalse(ADDONS_BY_CODE["extra_module"].purchase_enabled)
        self.assertFalse(addon_quantity_change_allowed("extra_module", 0, 1))
        self.assertFalse(addon_quantity_change_allowed("extra_module", 2, 3))

    def test_acquired_quantities_not_revoked(self):
        for quantity in (0, 1, 2):
            self.assertTrue(addon_quantity_change_allowed("extra_module", 2, quantity))

    def test_other_addons_and_invalid_inputs(self):
        self.assertTrue(addon_quantity_change_allowed("extra_user", 0, 1))
        self.assertFalse(addon_quantity_change_allowed("unknown", 0, 1))
        self.assertFalse(addon_quantity_change_allowed("extra_module", 1, -1))

    def test_plans_accept_less_than_or_equal_to_max(self):
        for code, limit in (("base", 2), ("professional", 5)):
            plan = get_plan(code)
            modules = sorted(plan.selectable_modules)
            self.assertGreater(len(modules), limit)
            for count in range(limit + 1):
                self.assertTrue(plan.allows_selection(set(modules[:count])))
            self.assertFalse(plan.allows_selection(set(modules[:limit + 1])))
            self.assertFalse(plan.allows_selection({"not_a_module"}))

if __name__ == "__main__":
    unittest.main()
