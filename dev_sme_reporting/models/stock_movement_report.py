from odoo import api, fields, models, tools

class StockMovementReport(models.Model):
    _name = "dev.sme.stock.movement.report"
    _description = "Stock Movement Report"
    _auto = False
    _rec_name = "product_id"
    _order = "date desc, product_id asc"

    id = fields.Id()
    product_id = fields.Many2one("product.product", string="Product", readonly=True)
    date = fields.Date(string="Date", readonly=True)
    qty_in = fields.Float(string="In", readonly=True)
    qty_out = fields.Float(string="Out", readonly=True)
    qty_current = fields.Float(string="Current", readonly=True)
    total_cost = fields.Float(string="Total Cost", readonly=True)
    total_selling = fields.Float(string="Total Selling Price", readonly=True)
    usd_rate = fields.Float(string="USD Rate", readonly=True)

    def init(self):
        tools.drop_view_if_exists(self.env.cr, self._table)
        self.env.cr.execute("""
            CREATE OR REPLACE VIEW %s AS (
                WITH daily_moves AS (
                    SELECT
                        sm.product_id,
                        sm.date::date AS date,
                        (CASE WHEN dest.usage = 'internal' AND src.usage != 'internal' THEN sm.quantity ELSE 0.0 END) AS qty_in,
                        (CASE WHEN src.usage = 'internal' AND dest.usage != 'internal' THEN sm.quantity ELSE 0.0 END) AS qty_out,
                        sm.id AS move_id
                    FROM stock_move sm
                    JOIN stock_location src ON sm.location_id = src.id
                    JOIN stock_location dest ON sm.location_dest_id = dest.id
                    WHERE sm.state = 'done'
                      AND (
                          (dest.usage = 'internal' AND src.usage != 'internal')
                          OR
                          (src.usage = 'internal' AND dest.usage != 'internal')
                      )
                ),
                total_moves_per_product AS (
                    SELECT 
                        product_id,
                        SUM(qty_in - qty_out) AS total_move_qty
                    FROM daily_moves
                    GROUP BY product_id
                ),
                product_current_stock AS (
                    SELECT 
                        pp.id AS product_id,
                        COALESCE((
                            SELECT SUM(sq.quantity)
                            FROM stock_quant sq
                            JOIN stock_location loc ON sq.location_id = loc.id
                            WHERE sq.product_id = pp.id
                              AND loc.usage = 'internal'
                        ), 0.0) AS current_stock
                    FROM product_product pp
                ),
                product_starting_stock AS (
                    SELECT 
                        pcs.product_id,
                        (pcs.current_stock - COALESCE(tmp.total_move_qty, 0.0)) AS starting_stock
                    FROM product_current_stock pcs
                    LEFT JOIN total_moves_per_product tmp ON pcs.product_id = tmp.product_id
                ),
                running_balances AS (
                    SELECT
                        dm.move_id,
                        dm.product_id,
                        dm.date,
                        dm.qty_in,
                        dm.qty_out,
                        SUM(dm.qty_in - dm.qty_out) OVER (
                            PARTITION BY dm.product_id 
                            ORDER BY dm.date ASC, dm.move_id ASC
                        ) AS running_qty
                    FROM daily_moves dm
                ),
                latest_daily_moves AS (
                    SELECT DISTINCT ON (product_id, date)
                        product_id,
                        date,
                        running_qty,
                        move_id
                    FROM running_balances
                    ORDER BY product_id, date DESC, move_id DESC
                ),
                aggregated_daily AS (
                    SELECT
                        product_id,
                        date,
                        SUM(qty_in) AS qty_in,
                        SUM(qty_out) AS qty_out
                    FROM daily_moves
                    GROUP BY product_id, date
                )
                SELECT
                    row_number() OVER () AS id,
                    ad.product_id,
                    ad.date,
                    ad.qty_in,
                    ad.qty_out,
                    (pss.starting_stock + ldm.running_qty) AS qty_current,
                    (pss.starting_stock + ldm.running_qty) * COALESCE((pp.standard_price->>(SELECT id::text FROM res_company LIMIT 1))::float, 0.0) AS total_cost,
                    (pss.starting_stock + ldm.running_qty) * COALESCE(pt.list_price, 0.0) AS total_selling,
                    COALESCE((
                        SELECT rate 
                        FROM res_currency_rate 
                        WHERE currency_id = (SELECT id FROM res_currency WHERE name = 'USD' LIMIT 1)
                          AND name <= ad.date
                        ORDER BY name DESC 
                        LIMIT 1
                    ), 0.00001111) AS usd_rate
                FROM aggregated_daily ad
                JOIN latest_daily_moves ldm ON ad.product_id = ldm.product_id AND ad.date = ldm.date
                JOIN product_starting_stock pss ON ad.product_id = pss.product_id
                JOIN product_product pp ON ad.product_id = pp.id
                JOIN product_template pt ON pp.product_tmpl_id = pt.id
            )
        """ % (self._table, ))

    @api.model
    def read_group(self, domain, fields, groupby, offset=0, limit=None, orderby=False, lazy=True):
        res = super(StockMovementReport, self).read_group(domain, fields, groupby, offset=offset, limit=limit, orderby=orderby, lazy=lazy)
        is_date_group = any('date' in g for g in groupby)
        is_usd = self.env.context.get('reporting_currency') == 'USD'
        if not is_date_group:
            self.env.cr.execute("""
                SELECT DISTINCT ON (product_id) product_id, qty_current, total_cost, total_selling, usd_rate
                FROM dev_sme_stock_movement_report
                ORDER BY product_id, date DESC, id DESC
            """)
            product_latest = {}
            for r in self.env.cr.fetchall():
                qty = r[1]
                cost = r[2]
                selling = r[3]
                rate = r[4]
                if is_usd:
                    cost = cost * rate
                    selling = selling * rate
                product_latest[r[0]] = (qty, cost, selling)
            domain_product_ids = []
            for term in domain:
                if isinstance(term, (list, tuple)) and len(term) == 3 and term[0] == 'product_id':
                    if term[1] in ('=', 'in'):
                        val = term[2]
                        if isinstance(val, (list, tuple)):
                            domain_product_ids.extend(val)
                        else:
                            domain_product_ids.append(val)
            for group in res:
                product_val = group.get('product_id')
                if product_val:
                    p_ids = [product_val[0] if isinstance(product_val, tuple) else product_val]
                elif domain_product_ids:
                    p_ids = domain_product_ids
                else:
                    p_ids = list(product_latest.keys())
                if 'qty_current' in group:
                    group['qty_current'] = sum(product_latest[pid][0] for pid in p_ids if pid in product_latest)
                if 'total_cost' in group:
                    group['total_cost'] = sum(product_latest[pid][1] for pid in p_ids if pid in product_latest)
                if 'total_selling' in group:
                    group['total_selling'] = sum(product_latest[pid][2] for pid in p_ids if pid in product_latest)
        else:
            if is_usd:
                monetary_fields = {'total_cost', 'total_selling'}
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
                        query = self._where_calc(group_domain)
                        select_items = [SQL(f"SUM({f} * usd_rate)") for f in fields_to_convert]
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
        return res

    @api.model
    def search_read(self, domain=None, fields=None, offset=0, limit=None, order=None):
        res = super(StockMovementReport, self).search_read(domain=domain, fields=fields, offset=offset, limit=limit, order=order)
        if self.env.context.get('reporting_currency') == 'USD':
            monetary_fields = {'total_cost', 'total_selling'}
            fields_to_convert = [f for f in fields if f in monetary_fields] if fields else list(monetary_fields)
            for record in res:
                rate = record.get('usd_rate') or 0.00001111
                for f in fields_to_convert:
                    if f in record and record[f]:
                        record[f] = record[f] * rate
        return res

    def read(self, fields=None, load='_classic_read'):
        res = super(StockMovementReport, self).read(fields=fields, load=load)
        if self.env.context.get('reporting_currency') == 'USD':
            monetary_fields = {'total_cost', 'total_selling'}
            fields_to_convert = [f for f in fields if f in monetary_fields] if fields else list(monetary_fields)
            for record in res:
                rate = record.get('usd_rate') or 0.00001111
                for f in fields_to_convert:
                    if f in record and record[f]:
                        record[f] = record[f] * rate
        return res
