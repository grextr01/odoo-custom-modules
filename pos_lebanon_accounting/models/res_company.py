# -*- coding: utf-8 -*-

from odoo import fields, models

class ResCompany(models.Model):
    _inherit = 'res.company'

    counter_currency_id = fields.Many2one(
        'res.currency',
        string='Counter Currency',
        domain="[('id', '!=', currency_id)]",
        help='Secondary currency used for dual-currency POS and cash transactions (e.g., LBP with USD base or vice versa).'
    )
    counter_currency_rate = fields.Float(
        string='Counter Currency Rate',
        digits=(12, 6),
        default=89500.0,
        help='Default conversion rate for the counter currency (e.g., 89,500 LBP per USD).'
    )
