from odoo import api, fields, models, tools

class DailySalesReport(models.Model):
    _name = "dev.sme.daily.sales.report"
    _description = "Daily Sales Performance Report"
    _auto = False
    _rec_name = "date"
    _order = "date desc"

    id = fields.Id()
    date = fields.Date(string="Date", readonly=True)
    config_id = fields.Many2one("pos.config", string="Point of Sale", readonly=True)
    product_id = fields.Many2one("product.product", string="Product", readonly=True)
    categ_id = fields.Many2one("product.category", string="Category", readonly=True)
    quantity = fields.Float(string="Quantity Sold", readonly=True)
    price_total = fields.Float(string="Total Sales Amount Untaxed", readonly=True)
    total_cost = fields.Float(string="Total Cost", readonly=True)
    net_profit = fields.Float(string="Net Profit", readonly=True)
    usd_rate = fields.Float(string="USD Rate", readonly=True)

    def init(self):
        tools.drop_view_if_exists(self.env.cr, self._table)
        self.env.cr.execute("""
            CREATE OR REPLACE VIEW %s AS (
                SELECT
                    pol.id AS id,
                    po.date_order::date AS date,
                    po.config_id AS config_id,
                    pol.product_id AS product_id,
                    pt.categ_id AS categ_id,
                    pol.qty AS quantity,
                    pol.price_subtotal AS price_total,
                    (pol.qty * COALESCE((pp.standard_price->>po.company_id::text)::float, 0.0)) AS total_cost,
                    (pol.price_subtotal - (pol.qty * COALESCE((pp.standard_price->>po.company_id::text)::float, 0.0))) AS net_profit,
                    COALESCE((
                        SELECT rate 
                        FROM res_currency_rate 
                        WHERE currency_id = (SELECT id FROM res_currency WHERE name = 'USD' LIMIT 1)
                          AND name <= po.date_order::date
                        ORDER BY name DESC 
                        LIMIT 1
                    ), 0.00001111) AS usd_rate
                FROM pos_order_line pol
                JOIN pos_order po ON pol.order_id = po.id
                JOIN pos_session ps ON po.session_id = ps.id
                JOIN pos_config pc ON po.config_id = pc.id
                JOIN product_product pp ON pol.product_id = pp.id
                JOIN product_template pt ON pp.product_tmpl_id = pt.id
                WHERE po.state IN ('paid', 'done', 'invoiced')
            )
        """ % (self._table, ))

    @api.model
    def read_group(self, domain, fields, groupby, offset=0, limit=None, orderby=False, lazy=True):
        res = super(DailySalesReport, self).read_group(domain, fields, groupby, offset=offset, limit=limit, orderby=orderby, lazy=lazy)
        if self.env.context.get('reporting_currency') == 'USD':
            monetary_fields = {'price_total', 'total_cost', 'net_profit'}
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
        res = super(DailySalesReport, self).search_read(domain=domain, fields=fields, offset=offset, limit=limit, order=order)
        if self.env.context.get('reporting_currency') == 'USD':
            monetary_fields = {'price_total', 'total_cost', 'net_profit'}
            fields_to_convert = [f for f in fields if f in monetary_fields] if fields else list(monetary_fields)
            for record in res:
                rate = record.get('usd_rate') or 0.00001111
                for f in fields_to_convert:
                    if f in record and record[f]:
                        record[f] = record[f] * rate
        return res

    def read(self, fields=None, load='_classic_read'):
        res = super(DailySalesReport, self).read(fields=fields, load=load)
        if self.env.context.get('reporting_currency') == 'USD':
            monetary_fields = {'price_total', 'total_cost', 'net_profit'}
            fields_to_convert = [f for f in fields if f in monetary_fields] if fields else list(monetary_fields)
            for record in res:
                rate = record.get('usd_rate') or 0.00001111
                for f in fields_to_convert:
                    if f in record and record[f]:
                        record[f] = record[f] * rate
        return res
