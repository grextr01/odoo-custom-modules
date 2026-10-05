# -*- coding: utf-8 -*-
from odoo import models, api, _
from odoo.exceptions import AccessError


class AccountAccount(models.Model):
    _inherit = 'account.account'

    def _check_merchant_accounting_restriction(self):
        """Prevent merchant managers from creating, modifying, or unlinking COA accounts."""
        if (
            self.env.user.has_group('lebsouq_core.group_lebsouq_merchant_manager')
            and not self.env.is_superuser()
            and not self.env.user.has_group('base.group_system')
        ):
            raise AccessError(
                _("Merchant managers have read-only access to Chart of Accounts. "
                  "Accounts are centrally governed by LebSouq SAL.")
            )

    @api.model_create_multi
    def create(self, vals_list):
        self._check_merchant_accounting_restriction()
        return super().create(vals_list)

    def write(self, vals):
        self._check_merchant_accounting_restriction()
        return super().write(vals)

    def unlink(self):
        self._check_merchant_accounting_restriction()
        return super().unlink()


class AccountTax(models.Model):
    _inherit = 'account.tax'

    def _check_merchant_accounting_restriction(self):
        """Prevent merchant managers from creating, modifying, or unlinking taxes."""
        if (
            self.env.user.has_group('lebsouq_core.group_lebsouq_merchant_manager')
            and not self.env.is_superuser()
            and not self.env.user.has_group('base.group_system')
        ):
            raise AccessError(
                _("Merchant managers have read-only access to Taxes. "
                  "Tax structures are centrally governed by LebSouq SAL.")
            )

    @api.model_create_multi
    def create(self, vals_list):
        self._check_merchant_accounting_restriction()
        return super().create(vals_list)

    def write(self, vals):
        self._check_merchant_accounting_restriction()
        return super().write(vals)

    def unlink(self):
        self._check_merchant_accounting_restriction()
        return super().unlink()


class AccountFiscalPosition(models.Model):
    _inherit = 'account.fiscal.position'

    def _check_merchant_accounting_restriction(self):
        """Prevent merchant managers from creating, modifying, or unlinking fiscal positions."""
        if (
            self.env.user.has_group('lebsouq_core.group_lebsouq_merchant_manager')
            and not self.env.is_superuser()
            and not self.env.user.has_group('base.group_system')
        ):
            raise AccessError(
                _("Merchant managers have read-only access to Fiscal Positions. "
                  "Fiscal positions are centrally governed by LebSouq SAL.")
            )

    @api.model_create_multi
    def create(self, vals_list):
        self._check_merchant_accounting_restriction()
        return super().create(vals_list)

    def write(self, vals):
        self._check_merchant_accounting_restriction()
        return super().write(vals)

    def unlink(self):
        self._check_merchant_accounting_restriction()
        return super().unlink()
