from odoo import models, fields, api

class AccountPayment(models.Model):
    _inherit = 'account.payment'

    @api.depends('payment_method_line_id', 'currency_id')
    def _compute_outstanding_account_id(self):
        super()._compute_outstanding_account_id()
        for pay in self:
            if pay.journal_id.type == 'cash':
                active_session = pay.pos_session_id
                if not active_session:
                    active_session = self.env['pos.session'].search([
                        ('state', '=', 'opened'),
                        ('user_id', '=', self.env.user.id)
                    ], limit=1)
                
                counter_currency = False
                if active_session:
                    counter_currency = active_session.config_id.counter_currency_id
                else:
                    config = self.env['pos.config'].search([('counter_currency_id', '!=', False)], limit=1)
                    counter_currency = config.counter_currency_id if config else False

                if counter_currency and pay.currency_id == counter_currency:
                    mode = 'pos' if active_session else 'main'
                    pay.outstanding_account_id = pay.env['pos.session']._get_counter_cash_account(counter_currency, mode=mode)

class AccountBankStatementLine(models.Model):
    _inherit = 'account.bank.statement.line'

    def _prepare_move_line_default_vals(self, counterpart_account_id=None):
        vals_list = super()._prepare_move_line_default_vals(counterpart_account_id=counterpart_account_id)
        if self.pos_session_id and self.foreign_currency_id:
            counter_cash_account = self.pos_session_id._get_counter_cash_account(self.foreign_currency_id, mode='pos')
            if counter_cash_account:
                for vals in vals_list:
                    if vals.get('account_id') == self.journal_id.default_account_id.id:
                        vals.update({
                            'account_id': counter_cash_account.id,
                            'currency_id': self.foreign_currency_id.id,
                            'amount_currency': self.amount_currency,
                        })
        return vals_list
