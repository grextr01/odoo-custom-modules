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

    def action_open_currency_rates(self):
        self.ensure_one()
        action = self.env.ref('quick_purchase.action_res_currency_rate_quick', raise_if_not_found=False)
        if action:
            res = action.read()[0]
            if self.counter_currency_id:
                ctx = dict(self.env.context)
                ctx.update({'default_currency_id': self.counter_currency_id.id, 'search_default_currency_id': self.counter_currency_id.id})
                res['context'] = ctx
            return res
        return {
            'type': 'ir.actions.act_window',
            'name': _('Currency Rates'),
            'res_model': 'res.currency.rate',
            'view_mode': 'list,form',
            'domain': [('company_id', '=', self.company_id.id)] if self.company_id else [],
            'context': {'default_currency_id': self.counter_currency_id.id if self.counter_currency_id else False},
        }
