from odoo import api, fields, models, _
from odoo.exceptions import UserError

class QuickCashTransfer(models.Model):
    _name = 'quick.cash.transfer'
    _description = 'Quick Cash Transfer'
    _order = 'date desc, id desc'

    name = fields.Char(string='Reference', required=True, readonly=True, copy=False, default='New')
    date = fields.Date(string='Date', required=True, default=fields.Date.context_today)
    company_id = fields.Many2one('res.company', string='Company', required=True, default=lambda self: self.env.company)
    src_account_id = fields.Many2one(
        'account.account',
        string='Source Account',
        required=True,
        check_company=True,
        domain="[('deprecated', '=', False), ('company_ids', 'in', company_id)]"
    )
    dest_account_id = fields.Many2one(
        'account.account',
        string='Destination Account',
        required=True,
        check_company=True,
        domain="[('deprecated', '=', False), ('company_ids', 'in', company_id)]"
    )
    amount = fields.Float(string='Amount', required=True)
    journal_id = fields.Many2one(
        'account.journal',
        string='Journal',
        required=True,
        check_company=True,
        domain="[('type', 'in', ('cash', 'bank', 'general')), ('company_id', '=', company_id)]",
        default=lambda self: self._default_journal_id()
    )
    memo = fields.Char(string='Memo / Reason')
    move_id = fields.Many2one('account.move', string='Journal Entry', readonly=True, copy=False)
    statement_line_id = fields.Many2one('account.bank.statement.line', string='POS Cash Register Line', readonly=True, copy=False)
    state = fields.Selection([
        ('draft', 'Draft'),
        ('done', 'Transferred'),
        ('cancelled', 'Cancelled')
    ], string='Status', default='draft', readonly=True)

    @api.model
    def _default_journal_id(self):
        company = self.env.company
        return self.env['account.journal'].search([
            ('type', 'in', ('cash', 'bank')),
            ('company_id', '=', company.id),
        ], limit=1)

    def action_transfer_cash(self):
        for rec in self:
            if rec.amount <= 0:
                raise UserError(_("Transfer amount must be greater than zero."))
            if rec.src_account_id == rec.dest_account_id:
                raise UserError(_("Source and Destination accounts must be different."))

            if rec.name == 'New':
                rec.name = self.env['ir.sequence'].with_company(rec.company_id).next_by_code('quick.cash.transfer') or f"CT/{rec.date.strftime('%Y%m')}/{rec.id}"

            move_vals = {
                'date': rec.date,
                'company_id': rec.company_id.id,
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
            move = self.env['account.move'].with_company(rec.company_id).create(move_vals)
            move.action_post()
            rec.move_id = move.id

            open_sessions = self.env['pos.session'].search([
                ('state', '=', 'opened'),
                ('company_id', '=', rec.company_id.id),
                ('|'),
                ('cash_journal_id.default_account_id', '=', rec.src_account_id.id),
                ('config_id.payment_method_ids.journal_id.default_account_id', '=', rec.src_account_id.id)
            ])
            if open_sessions:
                open_session = open_sessions[0]
                st_line_vals = {
                    'pos_session_id': open_session.id,
                    'journal_id': open_session.cash_journal_id.id or rec.journal_id.id,
                    'company_id': rec.company_id.id,
                    'amount': -rec.amount,
                    'date': rec.date,
                    'payment_ref': rec.memo or f"Cash Transfer Out ({rec.name}): To {rec.dest_account_id.name}",
                }
                st_line = self.env['account.bank.statement.line'].with_company(rec.company_id).create(st_line_vals)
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

