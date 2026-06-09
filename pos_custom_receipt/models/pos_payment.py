from odoo import models, fields, api

class PosPayment(models.Model):
    _inherit = 'pos.payment'

    is_lbp = fields.Boolean(string='Paid in Counter Currency')
    amount_paid = fields.Float(string='Amount Paid')
    paid_currency_id = fields.Many2one('res.currency', string='Paid Currency')
    exchange_rate = fields.Float(string='Payment Exchange Rate')

    @api.model
    def _load_pos_data_fields(self, config_id):
        fields = super()._load_pos_data_fields(config_id)
        if fields:
            fields += ['is_lbp', 'amount_paid', 'paid_currency_id', 'exchange_rate']
        return fields
