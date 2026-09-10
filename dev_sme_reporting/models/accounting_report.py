from odoo import api, fields, models, tools

class AccountingReport(models.Model):
    _name = "dev.sme.accounting.report"
    _description = "Daily Profit & Loss Report"
    _auto = False
    _table = "dev_sme_accounting_report"
    _rec_name = "name"
    _order = "date desc, id desc"

    id = fields.Id()
    date = fields.Date(string="Date", readonly=True)
    name = fields.Char(string="Reference", readonly=True)
    partner_id = fields.Many2one('res.partner', string="Partner / Beneficiary", readonly=True)
    journal_id = fields.Many2one('account.journal', string="Journal", readonly=True)
    account_id = fields.Many2one('account.account', string="Account", readonly=True)
    account_type = fields.Selection([
        ('income', 'Income'),
        ('income_other', 'Other Income'),
        ('expense', 'Expenses'),
        ('expense_depreciation', 'Depreciation'),
        ('expense_direct_cost', 'Cost of Revenue'),
    ], string="Account Type", readonly=True)
    transaction_type = fields.Selection([
        ('pos_sale', 'POS Order'),
        ('inv_sale', 'Customer Invoice'),
        ('vendor_bill', 'Vendor Purchase'),
        ('direct_expense', 'Operating Expense')
    ], string="Transaction Stream", readonly=True)

    # Base figures
    amount_base = fields.Float(string="Amount (Base)", readonly=True)
    historical_rate = fields.Float(string="Historical Rate", digits=(12, 6), readonly=True)
    income_base = fields.Float(string="Income (Base)", readonly=True)
    expense_base = fields.Float(string="Expenses (Base)", readonly=True)
    net_profit_base = fields.Float(string="Net Profit (Base)", readonly=True)

    # Counter figures (USD)
    amount_counter = fields.Float(string="Amount (USD)", readonly=True)
    income_counter = fields.Float(string="Income (USD)", readonly=True)
    expense_counter = fields.Float(string="Expenses (USD)", readonly=True)
    net_profit_counter = fields.Float(string="Net Profit (USD)", readonly=True)

    # Dynamic display figures (dependent on context reporting_currency)
    income_display = fields.Float(string="Income", compute="_compute_display_amounts", readonly=True)
    expense_display = fields.Float(string="Expenses", compute="_compute_display_amounts", readonly=True)
    net_profit_display = fields.Float(string="Net Profit", compute="_compute_display_amounts", readonly=True)

    # Backward compatibility aliases
    income = fields.Float(string="Income (Display)", compute="_compute_display_amounts", readonly=True)
    expense = fields.Float(string="Expenses (Display)", compute="_compute_display_amounts", readonly=True)
    net_profit = fields.Float(string="Net Profit (Display)", compute="_compute_display_amounts", readonly=True)
    type = fields.Char(string="Type", readonly=True)
    usd_rate = fields.Float(string="USD Rate", digits=(12, 6), readonly=True)

    @api.depends_context('reporting_currency')
    def _compute_display_amounts(self):
        is_usd = self.env.context.get('reporting_currency') == 'USD'
        for record in self:
            if is_usd:
                record.income_display = record.income_counter
                record.expense_display = record.expense_counter
                record.net_profit_display = record.net_profit_counter
                record.income = record.income_counter
                record.expense = record.expense_counter
                record.net_profit = record.net_profit_counter
            else:
                record.income_display = record.income_base
                record.expense_display = record.expense_base
                record.net_profit_display = record.net_profit_base
                record.income = record.income_base
                record.expense = record.expense_base
                record.net_profit = record.net_profit_base

    def init(self):
        tools.drop_view_if_exists(self.env.cr, self._table)
        self.env.cr.execute("""
            CREATE OR REPLACE VIEW %s AS (
                WITH daily_rates AS (
                    SELECT DISTINCT ON (r.currency_id, r.company_id, r.name::date)
                        r.currency_id,
                        r.company_id,
                        r.name::date AS rate_date,
                        r.rate
                    FROM res_currency_rate r
                    ORDER BY r.currency_id, r.company_id, r.name::date, r.id DESC
                )
                SELECT
                    aml.id AS id,
                    aml.date AS date,
                    am.name AS name,
                    aml.partner_id AS partner_id,
                    aml.journal_id AS journal_id,
                    aml.account_id AS account_id,
                    aa.account_type::text AS account_type,
                    CASE
                        WHEN EXISTS (SELECT 1 FROM pos_order po WHERE po.account_move = am.id)
                             OR EXISTS (SELECT 1 FROM pos_session ps WHERE ps.move_id = am.id)
                             OR am.reversed_pos_order_id IS NOT NULL THEN 'pos_sale'
                        WHEN am.move_type IN ('out_invoice', 'out_refund') THEN 'inv_sale'
                        WHEN am.move_type IN ('in_invoice', 'in_refund') THEN 'vendor_bill'
                        ELSE 'direct_expense'
                    END AS transaction_type,
                    CASE
                        WHEN EXISTS (SELECT 1 FROM pos_order po WHERE po.account_move = am.id)
                             OR EXISTS (SELECT 1 FROM pos_session ps WHERE ps.move_id = am.id)
                             OR am.reversed_pos_order_id IS NOT NULL THEN 'POS Order'
                        WHEN am.move_type IN ('out_invoice', 'out_refund') THEN 'Customer Invoice'
                        WHEN am.move_type IN ('in_invoice', 'in_refund') THEN 'Vendor Purchase'
                        ELSE 'Operating Expense'
                    END AS type,

                    -- Internal base balances
                    aml.balance AS amount_base,
                    COALESCE(
                        dr.rate,
                        (
                            SELECT r2.rate 
                            FROM res_currency_rate r2 
                            WHERE r2.currency_id = comp.counter_currency_id 
                              AND (r2.company_id = comp.id OR r2.company_id IS NULL)
                              AND r2.name::date <= aml.date 
                            ORDER BY r2.name DESC, r2.id DESC 
                            LIMIT 1
                        ),
                        CASE WHEN comp.counter_currency_rate > 1.0 THEN 1.0 / comp.counter_currency_rate ELSE comp.counter_currency_rate END,
                        1.0
                    ) AS historical_rate,
                    COALESCE(
                        dr.rate,
                        (
                            SELECT r2.rate 
                            FROM res_currency_rate r2 
                            WHERE r2.currency_id = comp.counter_currency_id 
                              AND (r2.company_id = comp.id OR r2.company_id IS NULL)
                              AND r2.name::date <= aml.date 
                            ORDER BY r2.name DESC, r2.id DESC 
                            LIMIT 1
                        ),
                        CASE WHEN comp.counter_currency_rate > 1.0 THEN 1.0 / comp.counter_currency_rate ELSE comp.counter_currency_rate END,
                        1.0
                    ) AS usd_rate,

                    ROUND(
                        (CASE 
                            WHEN COALESCE(
                                dr.rate,
                                (SELECT r2.rate FROM res_currency_rate r2 WHERE r2.currency_id = comp.counter_currency_id AND (r2.company_id = comp.id OR r2.company_id IS NULL) AND r2.name::date <= aml.date ORDER BY r2.name DESC, r2.id DESC LIMIT 1),
                                CASE WHEN comp.counter_currency_rate > 1.0 THEN 1.0 / comp.counter_currency_rate ELSE comp.counter_currency_rate END,
                                1.0
                            ) > 1.0 
                            THEN aml.balance / COALESCE(
                                dr.rate,
                                (SELECT r2.rate FROM res_currency_rate r2 WHERE r2.currency_id = comp.counter_currency_id AND (r2.company_id = comp.id OR r2.company_id IS NULL) AND r2.name::date <= aml.date ORDER BY r2.name DESC, r2.id DESC LIMIT 1),
                                CASE WHEN comp.counter_currency_rate > 1.0 THEN 1.0 / comp.counter_currency_rate ELSE comp.counter_currency_rate END,
                                1.0
                            )
                            ELSE aml.balance * COALESCE(
                                dr.rate,
                                (SELECT r2.rate FROM res_currency_rate r2 WHERE r2.currency_id = comp.counter_currency_id AND (r2.company_id = comp.id OR r2.company_id IS NULL) AND r2.name::date <= aml.date ORDER BY r2.name DESC, r2.id DESC LIMIT 1),
                                CASE WHEN comp.counter_currency_rate > 1.0 THEN 1.0 / comp.counter_currency_rate ELSE comp.counter_currency_rate END,
                                1.0
                            )
                        END)::numeric, 2
                    ) AS amount_counter,

                    -- Income vs Expense allocations in Base Currency
                    CASE 
                        WHEN aa.account_type IN ('income', 'income_other') THEN -aml.balance
                        ELSE 0.0 
                    END AS income_base,
                    
                    CASE 
                        WHEN aa.account_type IN ('expense', 'expense_depreciation', 'expense_direct_cost') THEN aml.balance
                        ELSE 0.0 
                    END AS expense_base,
                    
                    -- Net Profit in Base
                    (CASE WHEN aa.account_type IN ('income', 'income_other') THEN -aml.balance ELSE 0.0 END) -
                    (CASE WHEN aa.account_type IN ('expense', 'expense_depreciation', 'expense_direct_cost') THEN aml.balance ELSE 0.0 END) AS net_profit_base,

                    ROUND(
                        (CASE 
                            WHEN COALESCE(
                                dr.rate,
                                (SELECT r2.rate FROM res_currency_rate r2 WHERE r2.currency_id = comp.counter_currency_id AND (r2.company_id = comp.id OR r2.company_id IS NULL) AND r2.name::date <= aml.date ORDER BY r2.name DESC, r2.id DESC LIMIT 1),
                                CASE WHEN comp.counter_currency_rate > 1.0 THEN 1.0 / comp.counter_currency_rate ELSE comp.counter_currency_rate END,
                                1.0
                            ) > 1.0 
                            THEN (CASE WHEN aa.account_type IN ('income', 'income_other') THEN -aml.balance ELSE 0.0 END) / COALESCE(
                                dr.rate,
                                (SELECT r2.rate FROM res_currency_rate r2 WHERE r2.currency_id = comp.counter_currency_id AND (r2.company_id = comp.id OR r2.company_id IS NULL) AND r2.name::date <= aml.date ORDER BY r2.name DESC, r2.id DESC LIMIT 1),
                                CASE WHEN comp.counter_currency_rate > 1.0 THEN 1.0 / comp.counter_currency_rate ELSE comp.counter_currency_rate END,
                                1.0
                            )
                            ELSE (CASE WHEN aa.account_type IN ('income', 'income_other') THEN -aml.balance ELSE 0.0 END) * COALESCE(
                                dr.rate,
                                (SELECT r2.rate FROM res_currency_rate r2 WHERE r2.currency_id = comp.counter_currency_id AND (r2.company_id = comp.id OR r2.company_id IS NULL) AND r2.name::date <= aml.date ORDER BY r2.name DESC, r2.id DESC LIMIT 1),
                                CASE WHEN comp.counter_currency_rate > 1.0 THEN 1.0 / comp.counter_currency_rate ELSE comp.counter_currency_rate END,
                                1.0
                            )
                        END)::numeric, 2
                    ) AS income_counter,

                    ROUND(
                        (CASE 
                            WHEN COALESCE(
                                dr.rate,
                                (SELECT r2.rate FROM res_currency_rate r2 WHERE r2.currency_id = comp.counter_currency_id AND (r2.company_id = comp.id OR r2.company_id IS NULL) AND r2.name::date <= aml.date ORDER BY r2.name DESC, r2.id DESC LIMIT 1),
                                CASE WHEN comp.counter_currency_rate > 1.0 THEN 1.0 / comp.counter_currency_rate ELSE comp.counter_currency_rate END,
                                1.0
                            ) > 1.0 
                            THEN (CASE WHEN aa.account_type IN ('expense', 'expense_depreciation', 'expense_direct_cost') THEN aml.balance ELSE 0.0 END) / COALESCE(
                                dr.rate,
                                (SELECT r2.rate FROM res_currency_rate r2 WHERE r2.currency_id = comp.counter_currency_id AND (r2.company_id = comp.id OR r2.company_id IS NULL) AND r2.name::date <= aml.date ORDER BY r2.name DESC, r2.id DESC LIMIT 1),
                                CASE WHEN comp.counter_currency_rate > 1.0 THEN 1.0 / comp.counter_currency_rate ELSE comp.counter_currency_rate END,
                                1.0
                            )
                            ELSE (CASE WHEN aa.account_type IN ('expense', 'expense_depreciation', 'expense_direct_cost') THEN aml.balance ELSE 0.0 END) * COALESCE(
                                dr.rate,
                                (SELECT r2.rate FROM res_currency_rate r2 WHERE r2.currency_id = comp.counter_currency_id AND (r2.company_id = comp.id OR r2.company_id IS NULL) AND r2.name::date <= aml.date ORDER BY r2.name DESC, r2.id DESC LIMIT 1),
                                CASE WHEN comp.counter_currency_rate > 1.0 THEN 1.0 / comp.counter_currency_rate ELSE comp.counter_currency_rate END,
                                1.0
                            )
                        END)::numeric, 2
                    ) AS expense_counter,

                    ROUND(
                        (CASE 
                            WHEN COALESCE(
                                dr.rate,
                                (SELECT r2.rate FROM res_currency_rate r2 WHERE r2.currency_id = comp.counter_currency_id AND (r2.company_id = comp.id OR r2.company_id IS NULL) AND r2.name::date <= aml.date ORDER BY r2.name DESC, r2.id DESC LIMIT 1),
                                CASE WHEN comp.counter_currency_rate > 1.0 THEN 1.0 / comp.counter_currency_rate ELSE comp.counter_currency_rate END,
                                1.0
                            ) > 1.0 
                            THEN ((CASE WHEN aa.account_type IN ('income', 'income_other') THEN -aml.balance ELSE 0.0 END) -
                                  (CASE WHEN aa.account_type IN ('expense', 'expense_depreciation', 'expense_direct_cost') THEN aml.balance ELSE 0.0 END)) / COALESCE(
                                dr.rate,
                                (SELECT r2.rate FROM res_currency_rate r2 WHERE r2.currency_id = comp.counter_currency_id AND (r2.company_id = comp.id OR r2.company_id IS NULL) AND r2.name::date <= aml.date ORDER BY r2.name DESC, r2.id DESC LIMIT 1),
                                CASE WHEN comp.counter_currency_rate > 1.0 THEN 1.0 / comp.counter_currency_rate ELSE comp.counter_currency_rate END,
                                1.0
                            )
                            ELSE ((CASE WHEN aa.account_type IN ('income', 'income_other') THEN -aml.balance ELSE 0.0 END) -
                                  (CASE WHEN aa.account_type IN ('expense', 'expense_depreciation', 'expense_direct_cost') THEN aml.balance ELSE 0.0 END)) * COALESCE(
                                dr.rate,
                                (SELECT r2.rate FROM res_currency_rate r2 WHERE r2.currency_id = comp.counter_currency_id AND (r2.company_id = comp.id OR r2.company_id IS NULL) AND r2.name::date <= aml.date ORDER BY r2.name DESC, r2.id DESC LIMIT 1),
                                CASE WHEN comp.counter_currency_rate > 1.0 THEN 1.0 / comp.counter_currency_rate ELSE comp.counter_currency_rate END,
                                1.0
                            )
                        END)::numeric, 2
                    ) AS net_profit_counter,

                    -- Default display columns in SQL view
                    CASE 
                        WHEN aa.account_type IN ('income', 'income_other') THEN -aml.balance
                        ELSE 0.0 
                    END AS income_display,

                    CASE 
                        WHEN aa.account_type IN ('expense', 'expense_depreciation', 'expense_direct_cost') THEN aml.balance
                        ELSE 0.0 
                    END AS expense_display,

                    (CASE WHEN aa.account_type IN ('income', 'income_other') THEN -aml.balance ELSE 0.0 END) -
                    (CASE WHEN aa.account_type IN ('expense', 'expense_depreciation', 'expense_direct_cost') THEN aml.balance ELSE 0.0 END) AS net_profit_display,

                    CASE 
                        WHEN aa.account_type IN ('income', 'income_other') THEN -aml.balance
                        ELSE 0.0 
                    END AS income,

                    CASE 
                        WHEN aa.account_type IN ('expense', 'expense_depreciation', 'expense_direct_cost') THEN aml.balance
                        ELSE 0.0 
                    END AS expense,

                    (CASE WHEN aa.account_type IN ('income', 'income_other') THEN -aml.balance ELSE 0.0 END) -
                    (CASE WHEN aa.account_type IN ('expense', 'expense_depreciation', 'expense_direct_cost') THEN aml.balance ELSE 0.0 END) AS net_profit

                FROM account_move_line aml
                JOIN account_move am ON aml.move_id = am.id
                JOIN account_account aa ON aml.account_id = aa.id
                JOIN res_company comp ON aml.company_id = comp.id
                LEFT JOIN daily_rates dr ON (
                    dr.currency_id = comp.counter_currency_id 
                    AND dr.company_id = comp.id 
                    AND dr.rate_date = aml.date
                )
                WHERE am.state = 'posted'
                  -- STRICT ISOLATION OF TRANSFERS & LIQUIDITY:
                  -- Only include true revenue and expense accounts; exclude asset, liability, and suspense accounts (like 101402)
                  AND aa.account_type IN ('income', 'income_other', 'expense', 'expense_depreciation', 'expense_direct_cost')
            )
        """ % (self._table, ))

    @api.model
    def read_group(self, domain, fields, groupby, offset=0, limit=None, orderby=False, lazy=True):
        is_usd = self.env.context.get('reporting_currency') == 'USD'
        display_map = {
            'income': 'income_counter' if is_usd else 'income_base',
            'expense': 'expense_counter' if is_usd else 'expense_base',
            'net_profit': 'net_profit_counter' if is_usd else 'net_profit_base',
            'income_display': 'income_counter' if is_usd else 'income_base',
            'expense_display': 'expense_counter' if is_usd else 'expense_base',
            'net_profit_display': 'net_profit_counter' if is_usd else 'net_profit_base',
        }
        needed_fields = list(fields)
        reverse_map = {}
        mapped_fields = []
        for f in needed_fields:
            if f in display_map:
                mapped_f = display_map[f]
                mapped_fields.append(mapped_f)
                reverse_map[mapped_f] = f
            else:
                mapped_fields.append(f)

        res = super(AccountingReport, self).read_group(domain, mapped_fields, groupby, offset=offset, limit=limit, orderby=orderby, lazy=lazy)

        for group in res:
            for mapped_f, orig_f in reverse_map.items():
                if mapped_f in group:
                    group[orig_f] = group[mapped_f]

        return res

    @api.model
    def search_read(self, domain=None, fields=None, offset=0, limit=None, order=None):
        needed_fields = list(fields) if fields else list(self._fields.keys())
        is_usd = self.env.context.get('reporting_currency') == 'USD'
        if is_usd:
            for f in ('income_counter', 'expense_counter', 'net_profit_counter'):
                if f not in needed_fields:
                    needed_fields.append(f)
        res = super(AccountingReport, self).search_read(domain=domain, fields=needed_fields, offset=offset, limit=limit, order=order)
        if is_usd:
            for record in res:
                for src_f, dst_f in [
                    ('income_counter', 'income_display'),
                    ('expense_counter', 'expense_display'),
                    ('net_profit_counter', 'net_profit_display'),
                    ('income_counter', 'income'),
                    ('expense_counter', 'expense'),
                    ('net_profit_counter', 'net_profit'),
                ]:
                    if dst_f in record:
                        record[dst_f] = record.get(src_f, 0.0)
        return res

    def read(self, fields=None, load='_classic_read'):
        needed_fields = list(fields) if fields else list(self._fields.keys())
        is_usd = self.env.context.get('reporting_currency') == 'USD'
        if is_usd:
            for f in ('income_counter', 'expense_counter', 'net_profit_counter'):
                if f not in needed_fields:
                    needed_fields.append(f)
        res = super(AccountingReport, self).read(fields=needed_fields, load=load)
        if is_usd:
            for record in res:
                for src_f, dst_f in [
                    ('income_counter', 'income_display'),
                    ('expense_counter', 'expense_display'),
                    ('net_profit_counter', 'net_profit_display'),
                    ('income_counter', 'income'),
                    ('expense_counter', 'expense'),
                    ('net_profit_counter', 'net_profit'),
                ]:
                    if dst_f in record:
                        record[dst_f] = record.get(src_f, 0.0)
        return res
