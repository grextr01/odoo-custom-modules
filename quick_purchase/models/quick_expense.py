from odoo import api, fields, models, _
from odoo.exceptions import UserError

class QuickExpense(models.Model):
    _name = 'quick.expense'
    _description = 'Quick Operating Expense'
    _order = 'date desc, id desc'

    name = fields.Char(string='Reference', required=True, readonly=True, copy=False, default='New')
    date = fields.Date(string='Date', required=True, default=fields.Date.context_today)
    company_id = fields.Many2one('res.company', string='Company', required=True, default=lambda self: self.env.company)
    expense_currency_id = fields.Many2one('res.currency', string='Expense Currency', required=True, default=lambda self: self.env.company.currency_id)
    currency_id = fields.Many2one('res.currency', related='company_id.currency_id', string='Company Currency', readonly=True)
    counter_currency_id = fields.Many2one(related='company_id.counter_currency_id', readonly=True)
    counter_currency_rate = fields.Float(related='company_id.counter_currency_rate', readonly=True)
    exchange_rate = fields.Float(string='Exchange Rate', digits=(12, 6), compute='_compute_exchange_rate', store=True, readonly=False)
    beneficiary_partner_id = fields.Many2one('res.partner', string='Beneficiary / Payee', help="Optional supplier, landlord, utility provider, or employee")
    expense_account_id = fields.Many2one(
        'account.account', string='Expense Account', required=True, check_company=True,
        domain="[('account_type', 'in', ('expense', 'expense_depreciation', 'expense_direct_cost'))]"
    )
    description = fields.Char(string='Expense Memo / Reason', required=True)
    total_amount = fields.Float(string='Total Expense Amount', digits='Payment Amount', required=True, default=0.0)
    total_amount_counter = fields.Float(string='Total (USD)', compute='_compute_total_amount_counter', store=True)
    payment_line_ids = fields.One2many('quick.expense.payment.line', 'expense_id', string='Payment Allocations')
    total_paid_converted = fields.Float(string='Total Allocated Payments', compute='_compute_payment_totals', store=True)
    amount_residual = fields.Float(string='Remaining Balance', compute='_compute_payment_totals', store=True)
    payment_tolerance = fields.Float(string='Payment Tolerance', default=500.0)
    journal_id = fields.Many2one(
        'account.journal',
        string='Expense Journal',
        domain="[('type', '=', 'general'), ('company_id', '=', company_id)]",
        default=lambda self: self._default_journal_id(),
        required=True,
    )
    move_id = fields.Many2one('account.move', string='Accounting Entry', readonly=True, copy=False)
    state = fields.Selection([
        ('draft', 'Draft'),
        ('posted', 'Posted'),
        ('cancelled', 'Cancelled')
    ], string='Status', default='draft', readonly=True)

    @api.model
    def _default_journal_id(self):
        company = self.env.company
        journal = self.env['account.journal'].search([
            ('code', '=', 'EXP'),
            ('company_id', '=', company.id),
        ], limit=1)
        if not journal:
            journal = self.env['account.journal'].search([
                ('type', '=', 'general'),
                ('company_id', '=', company.id),
                ('account_control_ids', '=', False),
            ], limit=1)
        if not journal:
            journal = self.env['account.journal'].sudo().create({
                'name': 'Operating Expenses',
                'code': 'EXP',
                'type': 'general',
                'company_id': company.id,
            })
        return journal

    @api.depends('total_amount', 'expense_currency_id', 'company_id.counter_currency_rate', 'date')
    def _compute_total_amount_counter(self):
        for record in self:
            counter = record.company_id.counter_currency_id
            if counter and record.company_id.currency_id:
                rate = self.env['res.currency']._get_conversion_rate(
                    from_currency=counter,
                    to_currency=record.company_id.currency_id,
                    company=record.company_id,
                    date=record.date or fields.Date.context_today(record)
                ) or 89500.0
            else:
                rate = record.company_id.counter_currency_rate or 89500.0
            if record.expense_currency_id == record.company_id.counter_currency_id:
                record.total_amount_counter = record.total_amount
            else:
                record.total_amount_counter = round(record.total_amount / rate, 2) if rate else 0.0

    @api.depends('expense_currency_id', 'company_id.currency_id', 'company_id.counter_currency_rate', 'date')
    def _compute_exchange_rate(self):
        for record in self:
            if not record.expense_currency_id or record.expense_currency_id == record.company_id.currency_id:
                record.exchange_rate = 1.0
            else:
                record.exchange_rate = self.env['res.currency']._get_conversion_rate(
                    from_currency=record.expense_currency_id,
                    to_currency=record.company_id.currency_id,
                    company=record.company_id,
                    date=record.date or fields.Date.context_today(record)
                ) or 1.0

    @api.depends('total_amount', 'payment_line_ids.converted_amount')
    def _compute_payment_totals(self):
        for record in self:
            record.total_paid_converted = sum(line.converted_amount for line in record.payment_line_ids)
            record.amount_residual = max(0.0, record.total_amount - record.total_paid_converted)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', 'New') == 'New':
                vals['name'] = self.env['ir.sequence'].next_by_code('quick.expense') or 'New'
        return super().create(vals_list)

    def action_post_expense(self):
        self.ensure_one()
        if self.state != 'draft':
            raise UserError(_("Only draft expenses can be confirmed and posted."))
        if self.total_amount <= 0:
            raise UserError(_("Expense total amount must be greater than zero."))
        if not self.payment_line_ids:
            raise UserError(_("Please define at least one payment allocation line."))
        if abs(self.amount_residual) > self.payment_tolerance:
            raise UserError(_(
                "The total allocated payment (%s) does not match the expense amount (%s) within allowed tolerance (%s).",
                self.total_paid_converted, self.total_amount, self.payment_tolerance
            ))

        journal = self.journal_id or self._default_journal_id()
        if journal.account_control_ids:
            exp_acc_allowed = self.expense_account_id in journal.account_control_ids
            credit_accs_allowed = all(
                line.journal_id.default_account_id in journal.account_control_ids
                for line in self.payment_line_ids if line.amount > 0 and line.journal_id.default_account_id
            )
            if not (exp_acc_allowed and credit_accs_allowed):
                unrestricted = self.env['account.journal'].search([
                    ('company_id', '=', self.company_id.id),
                    ('code', '=', 'EXP'),
                    ('account_control_ids', '=', False),
                ], limit=1)
                if not unrestricted:
                    unrestricted = self.env['account.journal'].search([
                        ('type', '=', 'general'),
                        ('company_id', '=', self.company_id.id),
                        ('account_control_ids', '=', False),
                    ], limit=1)
                if not unrestricted:
                    unrestricted = self.env['account.journal'].sudo().create({
                        'name': 'Operating Expenses',
                        'code': 'EXP',
                        'type': 'general',
                        'company_id': self.company_id.id,
                    })
                journal = unrestricted
                self.journal_id = journal

        base_curr = self.company_id.currency_id
        counter_curr = self.company_id.counter_currency_id
        if counter_curr and base_curr:
            company_rate = self.env['res.currency']._get_conversion_rate(
                from_currency=counter_curr,
                to_currency=base_curr,
                company=self.company_id,
                date=self.date or fields.Date.context_today(self)
            ) or 89500.0
        else:
            company_rate = self.company_id.counter_currency_rate or 89500.0

        credit_move_lines = []
        for line in self.payment_line_ids:
            if line.amount <= 0:
                continue
            pay_curr = line.payment_currency_id or line.journal_id.currency_id or base_curr
            acc = line.journal_id.default_account_id
            if not acc:
                raise UserError(_("Payment journal '%s' has no default account configured.", line.journal_id.name))

            if pay_curr == base_curr:
                credit_val = line.amount
                amt_curr = -line.amount
                curr_id = base_curr.id
            elif pay_curr == counter_curr:
                credit_val = round(line.amount * company_rate, 2)
                amt_curr = -line.amount
                curr_id = counter_curr.id
            else:
                credit_val = pay_curr._convert(line.amount, base_curr, self.company_id, self.date)
                amt_curr = -line.amount
                curr_id = pay_curr.id

            credit_move_lines.append({
                'name': f"Expense Payment: {self.description}",
                'account_id': acc.id,
                'partner_id': self.beneficiary_partner_id.id if self.beneficiary_partner_id else False,
                'debit': 0.0,
                'credit': credit_val,
                'amount_currency': amt_curr,
                'currency_id': curr_id,
            })

        total_base_credit = sum(c['credit'] for c in credit_move_lines)
        if total_base_credit <= 0:
            raise UserError(_("Total credit calculated for expense is zero."))

        if self.expense_currency_id == base_curr:
            debit_amt_curr = total_base_credit
            debit_curr_id = base_curr.id
        else:
            debit_amt_curr = self.total_amount
            debit_curr_id = self.expense_currency_id.id

        debit_move_line = {
            'name': f"Expense: {self.description}",
            'account_id': self.expense_account_id.id,
            'partner_id': self.beneficiary_partner_id.id if self.beneficiary_partner_id else False,
            'debit': total_base_credit,
            'credit': 0.0,
            'amount_currency': debit_amt_curr,
            'currency_id': debit_curr_id,
        }

        move_vals = {
            'date': self.date,
            'company_id': self.company_id.id,
            'journal_id': journal.id,
            'ref': f"{self.name}: {self.description}",
            'move_type': 'entry',
            'line_ids': [(0, 0, debit_move_line)] + [(0, 0, c) for c in credit_move_lines],
        }

        move = self.env['account.move'].with_company(self.company_id).create(move_vals)
        move.action_post()
        self.move_id = move.id

        for line in self.payment_line_ids:
            if line.pos_session_id:
                line.pos_session_id._compute_expected_cash_split()

        self.state = 'posted'

    def action_cancel(self):
        self.ensure_one()
        if self.state == 'cancelled':
            return
        for line in self.payment_line_ids:
            if line.pos_session_id and line.pos_session_id.state == 'closed':
                raise UserError(_(
                    "Cannot cancel this expense because POS session '%s' is already closed.",
                    line.pos_session_id.name
                ))

        if self.move_id:
            if self.move_id.state == 'posted':
                self.move_id.button_draft()
            self.move_id.button_cancel()

        self.state = 'cancelled'

        for line in self.payment_line_ids:
            if line.pos_session_id and line.pos_session_id.state != 'closed':
                line.pos_session_id._compute_expected_cash_split()

    def action_draft(self):
        self.ensure_one()
        if self.state != 'cancelled':
            raise UserError(_("Only cancelled expenses can be reset to draft."))
        self.state = 'draft'


class QuickExpensePaymentLine(models.Model):
    _name = 'quick.expense.payment.line'
    _description = 'Quick Expense Payment Allocation Line'
    _order = 'id asc'

    expense_id = fields.Many2one(
        'quick.expense',
        string='Expense',
        required=True,
        ondelete='cascade'
    )
    company_id = fields.Many2one(
        'res.company',
        string='Company',
        related='expense_id.company_id',
        store=True,
        readonly=True
    )
    journal_id = fields.Many2one(
        'account.journal',
        string='Payment Journal',
        required=True,
        domain="[('type', 'in', ('cash', 'bank')), ('company_id', '=', company_id)]"
    )
    payment_currency_id = fields.Many2one(
        'res.currency',
        string='Currency',
        compute='_compute_payment_currency_id',
        store=True,
        readonly=True
    )
    currency_id = fields.Many2one(
        'res.currency',
        related='expense_id.expense_currency_id',
        string='Expense Currency',
        readonly=True
    )
    amount = fields.Float(
        string='Amount Paid',
        digits='Payment Amount',
        required=True,
        default=0.0
    )
    exchange_rate = fields.Float(
        string='Exchange Rate',
        digits=(12, 6),
        default=1.0
    )
    converted_amount = fields.Float(
        string='Converted Amount',
        digits='Payment Amount',
        compute='_compute_converted_amount',
        store=True,
        readonly=False
    )
    pos_session_id = fields.Many2one(
        'pos.session',
        string='POS Session',
        compute='_compute_pos_session',
        store=True,
        readonly=False
    )

    @api.depends('journal_id', 'journal_id.currency_id', 'company_id.currency_id')
    def _compute_payment_currency_id(self):
        for line in self:
            line.payment_currency_id = line.journal_id.currency_id or line.company_id.currency_id

    @api.depends('amount', 'exchange_rate')
    def _compute_converted_amount(self):
        for line in self:
            rate = line.exchange_rate or 1.0
            line.converted_amount = round(line.amount * rate, 2)

    @api.onchange('journal_id')
    def _onchange_journal_id(self):
        if not self.journal_id:
            return
        pay_curr = self.journal_id.currency_id or self.company_id.currency_id
        exp_curr = self.expense_id.expense_currency_id or self.company_id.currency_id
        date = self.expense_id.date or fields.Date.context_today(self)
        if pay_curr == exp_curr:
            rate = 1.0
        else:
            rate = self.env['res.currency']._get_conversion_rate(pay_curr, exp_curr, self.company_id, date)
        self.exchange_rate = rate
        if not self.amount and self.expense_id.amount_residual > 0:
            self.amount = round(self.expense_id.amount_residual / rate, 2) if rate else self.expense_id.amount_residual
        self._compute_converted_amount()

    @api.depends('journal_id', 'company_id')
    def _compute_pos_session(self):
        for line in self:
            session = False
            if line.journal_id:
                sessions = self.env['pos.session'].search([
                    ('state', '=', 'opened'),
                    ('company_id', '=', line.company_id.id)
                ], order='id desc')
                user_session = sessions.filtered(lambda s: s.user_id == self.env.user)
                candidates = user_session or sessions
                for s in candidates:
                    if (line.journal_id == s.config_id.journal_id or
                        line.journal_id == s.cash_journal_id or
                        line.journal_id in s.payment_method_ids.journal_id or
                        (getattr(line.journal_id, 'is_pos_till', False) and s.config_id.cash_control)):
                        session = s
                        break
            line.pos_session_id = session
