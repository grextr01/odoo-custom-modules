from odoo import models, fields, api

class AccountPaymentRegister(models.TransientModel):
    _inherit = 'account.payment.register'

    pay_amount_base = fields.Float(string='Payment Amount (Base)')
    pay_amount_counter = fields.Float(string='Payment Amount (Counter)')
    counter_currency_id = fields.Many2one('res.currency', string='Counter Currency', compute='_compute_counter_currency_id')

    @api.depends('journal_id')
    def _compute_counter_currency_id(self):
        for wizard in self:
            active_session = self.env['pos.session'].search([
                ('state', '=', 'opened'),
                ('user_id', '=', self.env.user.id)
            ], limit=1)
            if not active_session:
                active_session = self.env['pos.session'].search([('state', '=', 'opened')], limit=1)
            wizard.counter_currency_id = active_session.config_id.counter_currency_id if active_session else False

    def _create_payments(self):
        if self.pay_amount_base and self.pay_amount_counter:
            active_session = self.env['pos.session'].search([
                ('state', '=', 'opened'),
                ('user_id', '=', self.env.user.id)
            ], limit=1)
            if not active_session:
                active_session = self.env['pos.session'].search([('state', '=', 'opened')], limit=1)
            
            counter_currency = active_session.config_id.counter_currency_id if active_session else False
            if counter_currency:
                self.payment_difference_handling = 'open'
                
                self.amount = self.pay_amount_counter
                self.currency_id = counter_currency.id
                payment_counter = super()._create_payments()
                
                self.amount = self.pay_amount_base
                self.currency_id = self.company_id.currency_id.id
                payment_base = super()._create_payments()
                
                return payment_counter + payment_base

        return super()._create_payments()
