from odoo import api, fields, models, tools

class AccountingReport(models.Model):
    _name = "dev.sme.accounting.report"
    _description = "Daily Profit & Loss Report"
    _auto = False
    _rec_name = "date"
    _order = "date desc"

    id = fields.Id()
    date = fields.Date(string="Date", readonly=True)
    name = fields.Char(string="Reference", readonly=True)
    type = fields.Char(string="Type", readonly=True)
    income = fields.Float(string="Income", readonly=True)
    expense = fields.Float(string="Expenses", readonly=True)
    net_profit = fields.Float(string="Net Profit", readonly=True)
    usd_rate = fields.Float(string="USD Rate", readonly=True)

    def init(self):
        tools.drop_view_if_exists(self.env.cr, self._table)
        self.env.cr.execute("""
            CREATE OR REPLACE VIEW %s AS (
                SELECT
                    row_number() OVER () AS id,
                    date,
                    name,
                    type,
                    income,
                    expense,
                    (income - expense) AS net_profit,
                    COALESCE((
                        SELECT rate 
                        FROM res_currency_rate 
                        WHERE currency_id = (SELECT id FROM res_currency WHERE name = 'USD' LIMIT 1)
                          AND name <= date
                        ORDER BY name DESC 
                        LIMIT 1
                    ), 0.00001111) AS usd_rate
                FROM (
                    -- 1. POS Orders (Income)
                    SELECT
                        po.date_order::date AS date,
                        po.name AS name,
                        'POS Order' AS type,
                        po.amount_total AS income,
                        0.0 AS expense
                    FROM pos_order po
                    WHERE po.state IN ('paid', 'done', 'invoiced')

                    UNION ALL

                    -- 2. Customer Invoices (Income)
                    SELECT
                        COALESCE(am.invoice_date, am.date) AS date,
                        am.name AS name,
                        'Customer Invoice' AS type,
                        am.amount_total AS income,
                        0.0 AS expense
                    FROM account_move am
                    WHERE am.state = 'posted'
                      AND am.move_type = 'out_invoice'

                    UNION ALL

                    -- 3. Vendor Bills (Expense)
                    SELECT
                        COALESCE(am.invoice_date, am.date) AS date,
                        am.name AS name,
                        'Vendor Bill' AS type,
                        0.0 AS income,
                        am.amount_total AS expense
                    FROM account_move am
                    WHERE am.state = 'posted'
                      AND am.move_type = 'in_invoice'
                      AND am.payment_state = 'paid'

                    UNION ALL

                    -- 4. Statement Lines Cash In (positive amount)
                    SELECT
                        am.date AS date,
                        COALESCE(absl.payment_ref, am.name, 'Cash In') AS name,
                        'Cash In' AS type,
                        absl.amount AS income,
                        0.0 AS expense
                    FROM account_bank_statement_line absl
                    JOIN account_move am ON absl.move_id = am.id
                    LEFT JOIN pos_session ps ON absl.pos_session_id = ps.id
                    WHERE absl.amount > 0
                      AND am.state = 'posted'
                      AND (
                          absl.pos_session_id IS NULL
                          OR
                          (absl.payment_ref != ps.name AND absl.payment_ref != (ps.name || ' (USD)'))
                      )

                    UNION ALL

                    -- 5. Statement Lines Cash Out (negative amount)
                    SELECT
                        am.date AS date,
                        COALESCE(absl.payment_ref, am.name, 'Cash Out') AS name,
                        'Cash Out' AS type,
                        0.0 AS income,
                        -absl.amount AS expense
                    FROM account_bank_statement_line absl
                    JOIN account_move am ON absl.move_id = am.id
                    LEFT JOIN pos_session ps ON absl.pos_session_id = ps.id
                    WHERE absl.amount < 0
                      AND am.state = 'posted'
                      AND (
                          absl.pos_session_id IS NULL
                          OR
                          (absl.payment_ref != ps.name AND absl.payment_ref != (ps.name || ' (USD)'))
                      )

                    UNION ALL

                    -- 6. Transfers / Cash In into 530002 Petty Cash (from 530001 or transfers)
                    SELECT
                        am.date AS date,
                        COALESCE(am.ref, am.name, 'Petty Cash Transfer In') AS name,
                        'Cash In' AS type,
                        aml.debit AS income,
                        0.0 AS expense
                    FROM account_move am
                    JOIN account_move_line aml ON aml.move_id = am.id
                    JOIN account_account aa ON aml.account_id = aa.id
                    WHERE am.state = 'posted'
                      AND am.move_type = 'entry'
                      AND (aa.code_store::text LIKE '%%530002%%' OR aa.name::text ILIKE '%%Petty Cash%%')
                      AND aml.debit > 0
                      AND am.statement_line_id IS NULL
                      AND am.id NOT IN (SELECT DISTINCT move_id FROM account_bank_statement_line WHERE move_id IS NOT NULL)
                      AND am.name NOT LIKE 'POSS/%%'
                ) AS raw_data
            )
        """ % (self._table, ))

    @api.model
    def read_group(self, domain, fields, groupby, offset=0, limit=None, orderby=False, lazy=True):
        res = super(AccountingReport, self).read_group(domain, fields, groupby, offset=offset, limit=limit, orderby=orderby, lazy=lazy)
        if self.env.context.get('reporting_currency') == 'USD':
            monetary_fields = {'income', 'expense', 'net_profit'}
            fields_to_convert = [f for f in fields if f in monetary_fields]
            if fields_to_convert:
                from odoo.tools.sql import SQL
                import re
                for group in res:
                    group_domain = group.get('__domain')
                    if not group_domain:
                        group_domain = list(domain)
                        for gb in groupby:
                            field = gb.split(':')[0]
                            if gb in group and group[gb] is not False:
                                val = group[gb]
                                if field == 'date':
                                    if isinstance(val, str) and re.match(r'^\d{4}-\d{2}-\d{2}$', val):
                                        group_domain.append((field, '=', val))
                                elif isinstance(val, tuple):
                                    group_domain.append((field, '=', val[0]))
                                else:
                                    group_domain.append((field, '=', val))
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
        res = super(AccountingReport, self).search_read(domain=domain, fields=fields, offset=offset, limit=limit, order=order)
        if self.env.context.get('reporting_currency') == 'USD':
            monetary_fields = {'income', 'expense', 'net_profit'}
            fields_to_convert = [f for f in fields if f in monetary_fields] if fields else list(monetary_fields)
            for record in res:
                rate = record.get('usd_rate') or 0.00001111
                for f in fields_to_convert:
                    if f in record and record[f]:
                        record[f] = record[f] * rate
        return res

    def read(self, fields=None, load='_classic_read'):
        res = super(AccountingReport, self).read(fields=fields, load=load)
        if self.env.context.get('reporting_currency') == 'USD':
            monetary_fields = {'income', 'expense', 'net_profit'}
            fields_to_convert = [f for f in fields if f in monetary_fields] if fields else list(monetary_fields)
            for record in res:
                rate = record.get('usd_rate') or 0.00001111
                for f in fields_to_convert:
                    if f in record and record[f]:
                        record[f] = record[f] * rate
        return res
