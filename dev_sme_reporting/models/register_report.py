from odoo import api, fields, models, tools

class RegisterReport(models.Model):
    _name = "dev.sme.register.report"
    _description = "Register Session Report"
    _auto = False
    _rec_name = "date"
    _order = "date desc"

    id = fields.Id()
    date = fields.Date(string="Date", readonly=True)
    session_id = fields.Many2one("pos.session", string="Session", readonly=True)
    cashier_id = fields.Many2one("res.users", string="Cashier", readonly=True)
    starting_balance = fields.Float(string="Starting Balance", readonly=True, aggregator="avg")
    theoretical_balance = fields.Float(string="Theoretical Closing Balance", readonly=True, aggregator="avg")
    ending_balance = fields.Float(string="Ending Balance", readonly=True, aggregator="avg")
    total_sales = fields.Float(string="Total Sales", readonly=True)
    order_id = fields.Many2one("pos.order", string="Order", readonly=True)
    usd_rate = fields.Float(string="USD Rate", readonly=True)

    def init(self):
        tools.drop_view_if_exists(self.env.cr, self._table)
        self.env.cr.execute("""
            CREATE OR REPLACE VIEW %s AS (
                SELECT
                    po.id AS id,
                    ps.start_at::date AS date,
                    ps.id AS session_id,
                    po.user_id AS cashier_id,
                    ps.cash_register_balance_start AS starting_balance,
                    (ps.cash_register_balance_start + COALESCE(
                        (SELECT SUM(amount) FROM pos_payment pp JOIN pos_payment_method ppm ON pp.payment_method_id = ppm.id WHERE pp.session_id = ps.id AND ppm.is_cash_count = TRUE), 0.0
                    ) + COALESCE(
                        (SELECT SUM(amount) FROM account_bank_statement_line WHERE pos_session_id = ps.id), 0.0
                    )) AS theoretical_balance,
                    ps.cash_register_balance_end_real AS ending_balance,
                    po.amount_total AS total_sales,
                    po.id AS order_id,
                    COALESCE((
                        SELECT rate 
                        FROM res_currency_rate 
                        WHERE currency_id = (SELECT id FROM res_currency WHERE name = 'USD' LIMIT 1)
                          AND name <= ps.start_at::date
                        ORDER BY name DESC 
                        LIMIT 1
                    ), 0.00001111) AS usd_rate
                FROM pos_order po
                JOIN pos_session ps ON po.session_id = ps.id
            )
        """ % (self._table, ))

    @api.model
    def read_group(self, domain, fields, groupby, offset=0, limit=None, orderby=False, lazy=True):
        res = super(RegisterReport, self).read_group(domain, fields, groupby, offset=offset, limit=limit, orderby=orderby, lazy=lazy)
        if self.env.context.get('reporting_currency') == 'USD':
            monetary_fields = {'starting_balance', 'theoretical_balance', 'ending_balance', 'total_sales'}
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
                        select_items = []
                        for f in fields_to_convert:
                            agg = 'max' if f in ('starting_balance', 'theoretical_balance', 'ending_balance') else 'sum'
                            select_items.append(SQL(f"{agg.upper()}({f} * COALESCE(usd_rate, 0.00001111))"))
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
        res = super(RegisterReport, self).search_read(domain=domain, fields=fields, offset=offset, limit=limit, order=order)
        if self.env.context.get('reporting_currency') == 'USD':
            monetary_fields = {'starting_balance', 'theoretical_balance', 'ending_balance', 'total_sales'}
            fields_to_convert = [f for f in fields if f in monetary_fields] if fields else list(monetary_fields)
            for record in res:
                rate = record.get('usd_rate') or 0.00001111
                for f in fields_to_convert:
                    if f in record and record[f]:
                        record[f] = record[f] * rate
        return res

    def read(self, fields=None, load='_classic_read'):
        res = super(RegisterReport, self).read(fields=fields, load=load)
        if self.env.context.get('reporting_currency') == 'USD':
            monetary_fields = {'starting_balance', 'theoretical_balance', 'ending_balance', 'total_sales'}
            fields_to_convert = [f for f in fields if f in monetary_fields] if fields else list(monetary_fields)
            for record in res:
                rate = record.get('usd_rate') or 0.00001111
                for f in fields_to_convert:
                    if f in record and record[f]:
                        record[f] = record[f] * rate
        return res
