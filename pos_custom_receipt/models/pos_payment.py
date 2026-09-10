from odoo import models, fields, api

class PosPayment(models.Model):
    _inherit = 'pos.payment'

    is_lbp = fields.Boolean(string='Paid in Counter Currency')
    amount_paid = fields.Float(string='Amount Paid')
    paid_currency_id = fields.Many2one('res.currency', string='Paid Currency')
    exchange_rate = fields.Float(string='Payment Exchange Rate')

    paid_amount_base = fields.Float(string='Amount Paid (Base)')
    paid_amount_counter = fields.Float(string='Amount Paid (Counter)')
    change_base = fields.Float(string='Change Returned (Base)')
    change_counter = fields.Float(string='Change Returned (Counter)')
    counter_currency_id = fields.Many2one('res.currency', string='Counter Currency')

    @api.model
    def _load_pos_data_fields(self, config_id):
        fields_list = super()._load_pos_data_fields(config_id)
        if not fields_list:
            fields_list = list(self._fields.keys())
        fields_list += [
            'is_lbp', 'amount_paid', 'paid_currency_id', 'exchange_rate',
            'paid_amount_base', 'paid_amount_counter',
            'change_base', 'change_counter', 'counter_currency_id'
        ]
        return fields_list

    @api.model_create_multi
    def create(self, vals_list):
        payments = super().create(vals_list)
        for payment in payments:
            if payment.pos_order_id and payment.pos_order_id.config_id:
                config = payment.pos_order_id.config_id
                if config.show_lbp_dual_currency:
                    counter_currency = config.counter_currency_id
                    rate = 1.0 / counter_currency.rate if counter_currency and counter_currency.rate else 1.0
                    if payment.is_lbp:
                        amount_main = payment.amount
                        amount_counter = payment.amount_paid
                    else:
                        amount_main = payment.amount
                        amount_counter = payment.amount / rate if rate else 0.0
                    self.env['pos.payment.currency.record'].create({
                        'order_line_id': payment.id,
                        'amount_main': amount_main,
                        'amount_counter': amount_counter,
                        'currency_rate': rate,
                    })
        return payments

class PosPaymentMethod(models.Model):
    _inherit = 'pos.payment.method'

    is_counter_currency = fields.Boolean(compute='_compute_is_counter_currency')

    def _compute_is_counter_currency(self):
        for pm in self:
            if pm.journal_id.currency_id and pm.journal_id.currency_id != pm.company_id.currency_id:
                pm.is_counter_currency = True
            else:
                pm.is_counter_currency = False

    @api.model
    def _load_pos_data_fields(self, config_id):
        fields_list = super()._load_pos_data_fields(config_id)
        fields_list.append('is_counter_currency')
        return fields_list


class PosPaymentCurrencyRecord(models.Model):
    _name = 'pos.payment.currency.record'
    _description = 'POS Payment Currency Record'

    order_line_id = fields.Many2one('pos.payment', string='Payment Line Reference', ondelete='cascade')
    amount_main = fields.Float(string='Amount in Main Currency')
    amount_counter = fields.Float(string='Amount in Counter Currency')
    currency_rate = fields.Float(string='Currency Rate')


