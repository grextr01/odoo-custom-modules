from odoo import models, fields, api

class PosPayment(models.Model):
    _inherit = 'pos.payment'

    is_lbp = fields.Boolean(string='Paid in Counter Currency')
    amount_paid = fields.Float(string='Amount Paid')
    amount_paid_native = fields.Float(string='Amount Paid (Native)', digits='Product Price')
    amount_converted_base = fields.Float(string='Amount Converted (Base)', digits='Product Price')
    paid_currency_id = fields.Many2one('res.currency', string='Paid Currency')
    exchange_rate = fields.Float(string='Payment Exchange Rate', digits=(12, 6))

    paid_amount_base = fields.Float(string='Amount Paid (Base)', digits='Product Price')
    paid_amount_counter = fields.Float(string='Amount Paid (Counter)', digits='Product Price')
    change_base = fields.Float(string='Change Returned (Base)', digits='Product Price')
    change_counter = fields.Float(string='Change Returned (Counter)', digits='Product Price')
    counter_currency_id = fields.Many2one('res.currency', string='Counter Currency')

    @api.model
    def _load_pos_data_fields(self, config_id):
        fields_list = super()._load_pos_data_fields(config_id)
        if not fields_list:
            fields_list = list(self._fields.keys())
        fields_list += [
            'is_lbp', 'amount_paid', 'amount_paid_native', 'amount_converted_base',
            'paid_currency_id', 'exchange_rate',
            'paid_amount_base', 'paid_amount_counter',
            'change_base', 'change_counter', 'counter_currency_id'
        ]
        return list(set(fields_list))

    def _export_for_ui(self, payment):
        res = super()._export_for_ui(payment) if hasattr(super(), '_export_for_ui') else {}
        res.update({
            'paid_currency_id': payment.paid_currency_id.id if payment.paid_currency_id else False,
            'amount_paid_native': payment.amount_paid_native or payment.amount_paid or payment.amount,
            'amount_converted_base': payment.amount_converted_base or payment.amount,
            'exchange_rate': payment.exchange_rate or 1.0,
            'paid_amount_base': payment.paid_amount_base,
            'paid_amount_counter': payment.paid_amount_counter,
            'change_base': payment.change_base,
            'change_counter': payment.change_counter,
            'is_lbp': payment.is_lbp,
        })
        return res

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            pm = self.env['pos.payment.method'].browse(vals.get('payment_method_id')) if vals.get('payment_method_id') else None
            company = (pm.company_id if pm else False) or self.env.company
            rate = company.counter_currency_rate or 89500.0
            is_counter = vals.get('is_lbp') or (pm and (getattr(pm, 'is_counter_currency', False) or (pm.journal_id.currency_id and pm.journal_id.currency_id != company.currency_id)))

            if is_counter:
                vals['is_lbp'] = True
                if not vals.get('paid_currency_id'):
                    vals['paid_currency_id'] = pm.journal_id.currency_id.id if (pm and pm.journal_id.currency_id) else (company.counter_currency_id.id if company.counter_currency_id else False)
                if not vals.get('exchange_rate'):
                    vals['exchange_rate'] = rate

                if vals.get('amount_paid_native') and not vals.get('amount_converted_base'):
                    vals['amount_converted_base'] = vals['amount_paid_native'] * rate if company.currency_id.name == 'LBP' else vals['amount_paid_native'] / rate
                elif vals.get('amount') and not vals.get('amount_paid_native'):
                    vals['amount_paid_native'] = vals['amount'] / rate if company.currency_id.name == 'LBP' else vals['amount'] * rate
                    vals['amount_converted_base'] = vals['amount']

                if not vals.get('paid_amount_counter'):
                    vals['paid_amount_counter'] = vals.get('amount_paid_native', 0.0)
                if 'paid_amount_base' not in vals:
                    vals['paid_amount_base'] = 0.0
            else:
                vals['is_lbp'] = False
                if not vals.get('paid_currency_id'):
                    vals['paid_currency_id'] = company.currency_id.id
                if not vals.get('exchange_rate'):
                    vals['exchange_rate'] = 1.0
                if not vals.get('amount_paid_native'):
                    vals['amount_paid_native'] = vals.get('amount', 0.0)
                if not vals.get('amount_converted_base'):
                    vals['amount_converted_base'] = vals.get('amount', 0.0)
                if not vals.get('paid_amount_base'):
                    vals['paid_amount_base'] = vals.get('amount_paid_native', 0.0)
                if 'paid_amount_counter' not in vals:
                    vals['paid_amount_counter'] = 0.0

        payments = super().create(vals_list)
        for payment in payments:
            if payment.pos_order_id:
                company = payment.company_id or payment.pos_order_id.company_id
                rate = payment.exchange_rate or company.counter_currency_rate or 89500.0
                amount_main = payment.amount_converted_base or payment.amount
                amount_counter = payment.amount_paid_native if payment.is_lbp else (
                    amount_main / rate if company.currency_id.name == 'LBP' else amount_main * rate
                )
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
    currency_id = fields.Many2one('res.currency', compute='_compute_currency_id')

    def _compute_is_counter_currency(self):
        for pm in self:
            counter_curr = pm.company_id.counter_currency_id
            if pm.journal_id and pm.journal_id.currency_id and pm.journal_id.currency_id != pm.company_id.currency_id:
                pm.is_counter_currency = True
            elif counter_curr and (pm.journal_id.currency_id == counter_curr or 'USD' in (pm.name or '')):
                pm.is_counter_currency = True
            else:
                pm.is_counter_currency = False

    def _compute_currency_id(self):
        for pm in self:
            pm.currency_id = pm.journal_id.currency_id or pm.company_id.currency_id

    @api.model
    def _load_pos_data_fields(self, config_id):
        fields_list = super()._load_pos_data_fields(config_id)
        fields_list.extend(['is_counter_currency', 'currency_id'])
        return list(set(fields_list))


class PosPaymentCurrencyRecord(models.Model):
    _name = 'pos.payment.currency.record'
    _description = 'POS Payment Currency Record'

    order_line_id = fields.Many2one('pos.payment', string='Payment Line Reference', ondelete='cascade')
    amount_main = fields.Float(string='Amount in Main Currency')
    amount_counter = fields.Float(string='Amount in Counter Currency')
    currency_rate = fields.Float(string='Currency Rate')


