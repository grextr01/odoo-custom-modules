# -*- coding: utf-8 -*-

from odoo import api, fields, models

class PosPaymentMethod(models.Model):
    _inherit = 'pos.payment.method'

    payment_currency_id = fields.Many2one(
        'res.currency',
        string='Payment Currency',
        compute='_compute_payment_currency',
        store=True,
        readonly=False,
        help='Currency of this payment method, derived from its journal or company base currency.'
    )
    is_counter_currency = fields.Boolean(
        string='Is Counter Currency',
        compute='_compute_is_counter_currency',
        store=True,
        help='Indicates whether this payment method operates in the company counter currency.'
    )

    @api.depends('journal_id.currency_id', 'company_id.currency_id')
    def _compute_payment_currency(self):
        for pm in self:
            if pm.journal_id and pm.journal_id.currency_id:
                pm.payment_currency_id = pm.journal_id.currency_id
            elif pm.company_id and pm.company_id.currency_id:
                pm.payment_currency_id = pm.company_id.currency_id
            else:
                pm.payment_currency_id = False

    @api.depends('payment_currency_id', 'company_id.counter_currency_id', 'company_id.currency_id', 'journal_id.currency_id')
    def _compute_is_counter_currency(self):
        for pm in self:
            counter = pm.company_id.counter_currency_id
            if counter and pm.payment_currency_id == counter:
                pm.is_counter_currency = True
            elif pm.journal_id.currency_id and pm.journal_id.currency_id != pm.company_id.currency_id:
                pm.is_counter_currency = True
            else:
                pm.is_counter_currency = False

    @api.model
    def _load_pos_data_fields(self, config_id):
        fields_list = super()._load_pos_data_fields(config_id)
        if fields_list is not None:
            for fname in ['payment_currency_id', 'is_counter_currency']:
                if fname not in fields_list:
                    fields_list.append(fname)
        return fields_list
