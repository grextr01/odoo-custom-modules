# -*- coding: utf-8 -*-

from odoo import api, fields, models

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
        compute='_compute_counter_currency_rate',
        inverse='_inverse_counter_currency_rate',
        help='Dynamic conversion rate for the counter currency resolved from res.currency.rate (e.g., 89,500 LBP per USD).'
    )

    @api.depends('currency_id', 'counter_currency_id')
    def _compute_counter_currency_rate(self):
        for company in self:
            counter = company.counter_currency_id
            if counter and company.currency_id:
                rate = self.env['res.currency']._get_conversion_rate(
                    from_currency=counter,
                    to_currency=company.currency_id,
                    company=company,
                    date=fields.Date.context_today(company)
                )
                company.counter_currency_rate = rate or 89500.0
            else:
                company.counter_currency_rate = 89500.0

    def _inverse_counter_currency_rate(self):
        Rate = self.env['res.currency.rate']
        for company in self:
            counter = company.counter_currency_id
            val = company.counter_currency_rate
            if not counter or not val:
                continue
            native_rate = 1.0 / val if val > 0 else 1.0
            today = fields.Date.context_today(company)
            existing_rate = Rate.search([
                ('company_id', '=', company.id),
                ('currency_id', '=', counter.id),
                ('name', '=', today),
            ], limit=1)
            if existing_rate:
                existing_rate.write({'rate': native_rate})
            else:
                Rate.create({
                    'company_id': company.id,
                    'currency_id': counter.id,
                    'name': today,
                    'rate': native_rate,
                })
