# -*- coding: utf-8 -*-

from odoo import fields, models, _

class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    counter_currency_id = fields.Many2one(
        related='company_id.counter_currency_id',
        readonly=False,
        string='Counter Currency',
        help='Secondary currency used for POS dual-pricing and cash accounting.'
    )
    counter_currency_rate = fields.Float(
        related='company_id.counter_currency_rate',
        readonly=False,
        string='Counter Currency Rate',
        digits=(12, 6),
        help='Default exchange rate for the counter currency (e.g. 89,500 LBP per USD).'
    )

    def action_provision_pos_currency_journals(self):
        self.ensure_one()
        self.env['account.journal'].provision_dual_currency_journals(self.company_id)
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('Multi-Currency Provisioning Complete'),
                'message': _('Dual-currency POS journals, liquidity accounts (5300xx), and payment methods have been successfully provisioned for %s.') % (self.company_id.name,),
                'type': 'success',
                'sticky': False,
                'next': {'type': 'ir.actions.client', 'tag': 'reload'},
            }
        }
