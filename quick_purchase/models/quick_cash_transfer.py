from odoo import api, fields, models, _
from odoo.exceptions import UserError

class QuickCashTransfer(models.Model):
    _name = 'quick.cash.transfer'
    _description = 'Quick Cash Transfer'
    _order = 'date desc, id desc'

    name = fields.Char(string='Reference', required=True, readonly=True, copy=False, default='New')
    date = fields.Date(string='Date', required=True, default=fields.Date.context_today)
    src_account_id = fields.Many2one(
        'account.account',
        string='Source Account',
        required=True,
        domain="[('deprecated', '=', False)]"
    )
    dest_account_id = fields.Many2one(
        'account.account',
        string='Destination Account',
        required=True,
        domain="[('deprecated', '=', False)]"
    )
    amount = fields.Float(string='Amount', required=True)
    journal_id = fields.Many2one(
        'account.journal',
        string='Journal',
        required=True,
        domain="[('type', 'in', ('cash', 'bank', 'general'))]",
        default=lambda self: self.env['account.journal'].search([('type', 'in', ('cash', 'bank'))], limit=1)
    )
    memo = fields.Char(string='Memo / Reason')
    move_id = fields.Many2one('account.move', string='Journal Entry', readonly=True)
    statement_line_id = fields.Many2one('account.bank.statement.line', string='POS Cash Register Line', readonly=True)
    state = fields.Selection([
        ('draft', 'Draft'),
        ('done', 'Transferred'),
        ('cancelled', 'Cancelled')
    ], string='Status', default='draft', readonly=True)

    def action_transfer_cash(self):
        for rec in self:
            if rec.amount <= 0:
                raise UserError(_("Transfer amount must be greater than zero."))
            if rec.src_account_id == rec.dest_account_id:
                raise UserError(_("Source and Destination accounts must be different."))

            if rec.name == 'New':
                rec.name = self.env['ir.sequence'].next_by_code('quick.cash.transfer') or f"CT/{rec.date.strftime('%Y%m')}/{rec.id}"

            move_vals = {
                'date': rec.date,
                'journal_id': rec.journal_id.id,
                'ref': rec.memo or f"Cash Transfer: {rec.name}",
                'move_type': 'entry',
                'line_ids': [
                    (0, 0, {
                        'name': rec.memo or f"Cash Transfer to {rec.dest_account_id.display_name}",
                        'account_id': rec.dest_account_id.id,
                        'debit': rec.amount,
                        'credit': 0.0,
                    }),
                    (0, 0, {
                        'name': rec.memo or f"Cash Transfer from {rec.src_account_id.display_name}",
                        'account_id': rec.src_account_id.id,
                        'debit': 0.0,
                        'credit': rec.amount,
                    }),
                ]
            }
            move = self.env['account.move'].create(move_vals)
            move.action_post()
            rec.move_id = move.id

            open_sessions = self.env['pos.session'].search([
                ('state', '=', 'opened'),
                ('|'),
                ('cash_journal_id.default_account_id', '=', rec.src_account_id.id),
                ('config_id.payment_method_ids.journal_id.default_account_id', '=', rec.src_account_id.id)
            ])
            if open_sessions:
                open_session = open_sessions[0]
                st_line_vals = {
                    'pos_session_id': open_session.id,
                    'journal_id': open_session.cash_journal_id.id or rec.journal_id.id,
                    'amount': -rec.amount,
                    'date': rec.date,
                    'payment_ref': rec.memo or f"Cash Transfer Out ({rec.name}): To {rec.dest_account_id.name}",
                }
                st_line = self.env['account.bank.statement.line'].create(st_line_vals)
                rec.statement_line_id = st_line.id

            rec.state = 'done'
        return True

    def action_cancel(self):
        for rec in self:
            if rec.move_id:
                if rec.move_id.state == 'posted':
                    rec.move_id.button_draft()
                    rec.move_id.button_cancel()
            if rec.statement_line_id:
                rec.statement_line_id.unlink()
            rec.state = 'cancelled'
        return True
