from odoo import api, fields, models, _
from odoo.exceptions import UserError

class QuickPurchasePaymentLine(models.Model):
    _name = 'quick.purchase.payment.line'
    _description = 'Quick Purchase Payment Allocation Line'
    _order = 'id asc'

    purchase_id = fields.Many2one(
        'quick.purchase',
        string='Quick Purchase',
        required=True,
        ondelete='cascade'
    )
    company_id = fields.Many2one(
        'res.company',
        string='Company',
        related='purchase_id.company_id',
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
        string='Payment Currency',
        compute='_compute_payment_currency_id',
        store=True,
        readonly=True
    )
    currency_id = fields.Many2one(
        'res.currency',
        related='purchase_id.currency_id',
        string='Bill Currency',
        readonly=True
    )
    amount = fields.Float(
        string='Paid Amount',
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
    payment_id = fields.Many2one(
        'account.payment',
        string='Payment Record',
        readonly=True,
        copy=False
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
        bill_curr = self.purchase_id.currency_id or self.company_id.currency_id
        rate = 1.0
        if pay_curr == bill_curr:
            rate = 1.0
        elif pay_curr == self.company_id.counter_currency_id and bill_curr == self.company_id.currency_id:
            rate = self.company_id.counter_currency_rate or 89500.0
        elif pay_curr == self.company_id.currency_id and bill_curr == self.company_id.counter_currency_id:
            counter_rate = self.company_id.counter_currency_rate or 89500.0
            rate = 1.0 / counter_rate if counter_rate else 1.0
        else:
            rate = pay_curr._get_conversion_rate(pay_curr, bill_curr, self.company_id, self.purchase_id.date or fields.Date.today())
        self.exchange_rate = rate
        if not self.amount and self.purchase_id.amount_residual > 0:
            self.amount = round(self.purchase_id.amount_residual / rate, 2) if rate else self.purchase_id.amount_residual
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
