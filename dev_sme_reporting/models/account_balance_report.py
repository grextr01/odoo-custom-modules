from odoo import api, fields, models, tools

class AccountBalanceReport(models.Model):
    _name = "dev.sme.account.balance.report"
    _description = "Account Balances Report"
    _auto = False
    _rec_name = "account_id"
    _order = "code asc"

    id = fields.Id()
    account_id = fields.Many2one("account.account", string="Account", readonly=True)
    code = fields.Char(string="Account Code", readonly=True)
    account_type = fields.Selection([
        ('asset_receivable', 'Receivable'),
        ('asset_cash', 'Bank and Cash'),
        ('asset_current', 'Current Assets'),
        ('asset_non_current', 'Non-current Assets'),
        ('asset_prepayments', 'Prepayments'),
        ('asset_fixed', 'Fixed Assets'),
        ('liability_payable', 'Payable'),
        ('liability_credit_card', 'Credit Card'),
        ('liability_current', 'Current Liabilities'),
        ('liability_non_current', 'Non-current Liabilities'),
        ('equity', 'Equity'),
        ('equity_unaffected', 'Current Year Earnings'),
        ('income', 'Income'),
        ('income_other', 'Other Income'),
        ('expense', 'Expenses'),
        ('expense_depreciation', 'Depreciation'),
        ('expense_direct_cost', 'Cost of Revenue'),
        ('off_balance', 'Off-Balance Sheet'),
    ], string="Account Type", readonly=True)
    company_id = fields.Many2one("res.company", string="Company", readonly=True)
    debit = fields.Float(string="Total Debit", readonly=True)
    credit = fields.Float(string="Total Credit", readonly=True)
    balance = fields.Float(string="Balance", readonly=True)
    usd_rate = fields.Float(string="USD Rate", readonly=True)

    def action_view_journal_items(self):
        self.ensure_one()
        return {
            'name': f'Journal Items: {self.account_id.display_name or self.code}',
            'type': 'ir.actions.act_window',
            'res_model': 'account.move.line',
            'view_mode': 'list,form',
            'domain': [('account_id', '=', self.account_id.id), ('parent_state', '=', 'posted')],
            'context': {'search_default_posted': 1},
        }

    def init(self):
        tools.drop_view_if_exists(self.env.cr, self._table)
        self.env.cr.execute("""
            CREATE OR REPLACE VIEW %s AS (
                SELECT
                    aa.id AS id,
                    aa.id AS account_id,
                    COALESCE(aa.code_store->>'1', aa.code_store::text) AS code,
                    aa.account_type AS account_type,
                    aml.company_id AS company_id,
                    COALESCE(SUM(aml.debit), 0.0) AS debit,
                    COALESCE(SUM(aml.credit), 0.0) AS credit,
                    COALESCE(SUM(aml.balance), 0.0) AS balance,
                    COALESCE((
                        SELECT rate 
                        FROM res_currency_rate 
                        WHERE currency_id = (SELECT id FROM res_currency WHERE name = 'USD' LIMIT 1)
                          AND name <= CURRENT_DATE
                        ORDER BY name DESC 
                        LIMIT 1
                    ), 0.00001111) AS usd_rate
                FROM account_account aa
                JOIN account_move_line aml ON aml.account_id = aa.id
                JOIN account_move am ON aml.move_id = am.id AND am.state = 'posted'
                GROUP BY aa.id, aa.code_store, aa.account_type, aml.company_id
                HAVING (COALESCE(SUM(aml.debit), 0.0) != 0 OR COALESCE(SUM(aml.credit), 0.0) != 0 OR COALESCE(SUM(aml.balance), 0.0) != 0)
            )
        """ % (self._table, ))

    @api.model
    def read_group(self, domain, fields, groupby, offset=0, limit=None, orderby=False, lazy=True):
        res = super(AccountBalanceReport, self).read_group(domain, fields, groupby, offset=offset, limit=limit, orderby=orderby, lazy=lazy)
        if self.env.context.get('reporting_currency') == 'USD':
            monetary_fields = {'debit', 'credit', 'balance'}
            fields_to_convert = [f for f in fields if f in monetary_fields]
            if fields_to_convert:
                from odoo.tools.sql import SQL
                for group in res:
                    group_domain = group.get('__domain') or domain
                    try:
                        query = self._where_calc(group_domain)
                        select_items = [SQL(f"SUM({f} * COALESCE(usd_rate, 0.00001111))") for f in fields_to_convert]
                        sql = SQL(
                            "SELECT %s FROM %s WHERE %s",
                            SQL(", ").join(select_items),
                            query.from_clause,
                            query.where_clause
                        )
                        self.env.cr.execute(sql)
                        row = self.env.cr.fetchone()
                        if row:
                            for idx, f in enumerate(fields_to_convert):
                                group[f] = row[idx] or 0.0
                    except Exception:
                        self.env.cr.rollback()
        return res

    @api.model
    def search_read(self, domain=None, fields=None, offset=0, limit=None, order=None):
        res = super(AccountBalanceReport, self).search_read(domain=domain, fields=fields, offset=offset, limit=limit, order=order)
        if self.env.context.get('reporting_currency') == 'USD':
            monetary_fields = {'debit', 'credit', 'balance'}
            fields_to_convert = [f for f in fields if f in monetary_fields] if fields else list(monetary_fields)
            for record in res:
                rate = record.get('usd_rate') or 0.00001111
                for f in fields_to_convert:
                    if f in record and record[f]:
                        record[f] = record[f] * rate
        return res

    def read(self, fields=None, load='_classic_read'):
        res = super(AccountBalanceReport, self).read(fields=fields, load=load)
        if self.env.context.get('reporting_currency') == 'USD':
            monetary_fields = {'debit', 'credit', 'balance'}
            fields_to_convert = [f for f in fields if f in monetary_fields] if fields else list(monetary_fields)
            for record in res:
                rate = record.get('usd_rate') or 0.00001111
                for f in fields_to_convert:
                    if f in record and record[f]:
                        record[f] = record[f] * rate
        return res
