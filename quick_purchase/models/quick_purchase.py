from odoo import models, fields, api

class QuickPurchase(models.Model):
    _name = 'quick.purchase'
    _inherit = ['barcodes.barcode_events_mixin']
    _description = 'Quick Purchase'

    def on_barcode_scanned(self, barcode):
        product = self.env['product.product'].search([('barcode', '=', barcode)], limit=1)
        if not product:
            return {'warning': {
                'title': 'Product Not Found',
                'message': f'No product found with barcode "{barcode}"'
            }}
        existing_line = self.line_ids.filtered(lambda l: l.product_id == product)
        if existing_line:
            existing_line[0].qty += 1.0
        else:
            uom = product.uom_po_id or product.uom_id
            new_line_vals = {
                'quick_purchase_id': self.id,
                'product_id': product.id,
                'qty': 1.0,
                'product_uom_id': uom.id,
                'price_unit': product.standard_price,
            }
            new_line = self.env['quick.purchase.line'].new(new_line_vals)
            new_line._compute_taxes_id()
            self.line_ids |= new_line

    name = fields.Char(string='Reference', required=True, readonly=True, copy=False, default='New')
    vendor_id = fields.Many2one('res.partner', string='Vendor', required=True, domain="['|', ('supplier_rank', '>', 0), ('is_company', '=', True)]")
    date = fields.Date(string='Date', required=True, default=fields.Date.context_today)
    company_id = fields.Many2one('res.company', string='Company', required=True, default=lambda self: self.env.company)
    currency_id = fields.Many2one('res.currency', related='company_id.currency_id', string='Currency', readonly=True)
    fiscal_position_id = fields.Many2one(
        'account.fiscal.position', string='Fiscal Position',
        compute='_compute_fiscal_position_id', store=True, readonly=False, precompute=True,
        domain="['|', ('company_id', '=', False), ('company_id', '=', company_id)]"
    )
    is_untaxed = fields.Boolean(string='Untaxed', default=False, help="If checked, taxes will be removed even if applicable.")
    journal_id = fields.Many2one('account.journal', string='Payment Journal', required=True, domain="[('type', 'in', ('bank', 'cash'))]")
    line_ids = fields.One2many('quick.purchase.line', 'quick_purchase_id', string='Lines')
    state = fields.Selection([
        ('draft', 'Draft'),
        ('confirmed', 'Confirmed'),
        ('done', 'Done'),
        ('cancelled', 'Cancelled')
    ], string='State', default='draft', required=True, readonly=True)
    purchase_id = fields.Many2one('purchase.order', string='Purchase Order', readonly=True)
    bill_id = fields.Many2one('account.move', string='Vendor Bill', readonly=True)
    counter_currency_id = fields.Many2one(related='company_id.counter_currency_id', readonly=True)
    counter_currency_rate = fields.Float(related='company_id.counter_currency_rate', readonly=True)
    amount_untaxed = fields.Float(string='Untaxed Amount', compute='_compute_amount_total', store=True)
    amount_tax = fields.Float(string='Taxes', compute='_compute_amount_total', store=True)
    amount_total = fields.Float(string='Total', compute='_compute_amount_total', store=True)
    amount_total_counter = fields.Float(string='Total (USD)', compute='_compute_amount_total_counter', store=True)

    @api.depends('vendor_id', 'company_id')
    def _compute_fiscal_position_id(self):
        for record in self:
            if record.vendor_id:
                record.fiscal_position_id = self.env['account.fiscal.position'].with_company(record.company_id)._get_fiscal_position(record.vendor_id)
            else:
                record.fiscal_position_id = False

    @api.depends('line_ids.price_subtotal', 'line_ids.price_tax', 'line_ids.price_total', 'company_id.counter_currency_rate')
    def _compute_amount_total(self):
        for record in self:
            record.amount_untaxed = sum(line.price_subtotal for line in record.line_ids)
            record.amount_tax = sum(line.price_tax for line in record.line_ids)
            record.amount_total = sum(line.price_total for line in record.line_ids)

    @api.depends('amount_total', 'company_id.counter_currency_rate')
    def _compute_amount_total_counter(self):
        for record in self:
            rate = record.company_id.counter_currency_rate or 89500.0
            record.amount_total_counter = round(record.amount_total / rate, 2) if rate > 0 else 0.0


    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', 'New') == 'New':
                vals['name'] = self.env['ir.sequence'].next_by_code('quick.purchase') or 'New'
        return super().create(vals_list)

    def action_confirm_purchase(self):
        self.ensure_one()
        po_vals = {
            'partner_id': self.vendor_id.id,
            'date_order': self.date,
            'fiscal_position_id': self.fiscal_position_id.id if self.fiscal_position_id else False,
            'order_line': [
                (0, 0, {
                    'product_id': line.product_id.id,
                    'product_qty': line.qty,
                    'price_unit': line.product_id.uom_id._compute_price(line.price_unit, line.product_uom_id),
                    'product_uom': line.product_uom_id.id,
                    'taxes_id': [(6, 0, line.taxes_id.ids)],
                }) for line in self.line_ids
            ]
        }
        purchase_order = self.env['purchase.order'].create(po_vals)
        self.purchase_id = purchase_order
        purchase_order.button_confirm()

        for picking in purchase_order.picking_ids.filtered(lambda p: p.state not in ('done', 'cancel')):
            for move in picking.move_ids:
                move.quantity = move.product_uom_qty
                move.picked = True
            picking.button_validate()

        purchase_order.action_create_invoice()
        bill = purchase_order.invoice_ids.filtered(lambda m: m.state == 'draft')
        if bill:
            bill.invoice_date = self.date
            bill.action_post()
            self.bill_id = bill[0]

        self.state = 'confirmed'

    def action_pay_bill(self):
        self.ensure_one()
        if self.bill_id:
            payment_register = self.env['account.payment.register'].with_context(
                active_model='account.move',
                active_ids=self.bill_id.ids
            ).create({
                'journal_id': self.journal_id.id,
            })
            payment_register.action_create_payments()
        self.state = 'done'

    def action_cancel(self):
        self.ensure_one()
        if self.state == 'cancelled':
            return
        if self.purchase_id:
            for picking in self.purchase_id.picking_ids:
                if picking.state == 'done':
                    return_wizard = self.env['stock.return.picking'].with_context(
                        active_id=picking.id,
                        active_model='stock.picking'
                    ).create({
                        'picking_id': picking.id,
                    })
                    return_wizard._compute_moves_locations()
                    res = return_wizard.action_create_returns_all()
                    return_picking = self.env['stock.picking'].browse(res['res_id'])
                    for move in return_picking.move_ids:
                        move.quantity = move.product_uom_qty
                        move.picked = True
                    return_picking.button_validate()
                elif picking.state != 'cancel':
                    picking.action_cancel()
        if self.bill_id:
            payments = self.bill_id.reconciled_payment_ids.filtered(lambda p: p.state != 'canceled')
            if payments:
                payments.action_cancel()
            if self.bill_id.state == 'posted':
                self.bill_id.button_draft()
            if self.bill_id.state == 'draft':
                self.bill_id.button_cancel()
        if self.purchase_id and self.purchase_id.state != 'cancel':
            pickings = self.purchase_id.picking_ids.filtered(lambda p: p.state not in ('done', 'cancel'))
            if pickings:
                pickings.action_cancel()
            moves = self.purchase_id.order_line.move_ids.filtered(lambda m: m.state not in ('done', 'cancel'))
            if moves:
                moves._action_cancel()
            self.purchase_id.write({'state': 'cancel', 'mail_reminder_confirmed': False})
        self.state = 'cancelled'

class QuickPurchaseLine(models.Model):
    _name = 'quick.purchase.line'
    _description = 'Quick Purchase Line'

    quick_purchase_id = fields.Many2one('quick.purchase', string='Quick Purchase', ondelete='cascade')
    company_id = fields.Many2one(related='quick_purchase_id.company_id', store=True, readonly=True)
    product_id = fields.Many2one('product.product', string='Product', required=True)
    qty = fields.Float(string='Quantity', default=1.0, required=True)
    price_unit = fields.Float(string='Unit Price', required=True)
    product_uom_id = fields.Many2one('uom.uom', string='Unit of Measure', required=True)
    taxes_id = fields.Many2many(
        'account.tax', string='Taxes',
        compute='_compute_taxes_id', store=True, readonly=False, precompute=True,
        domain="[('type_tax_use', '=', 'purchase'), '|', ('company_id', '=', False), ('company_id', '=', company_id)]"
    )
    price_subtotal = fields.Float(string='Subtotal', compute='_compute_price_subtotal', store=True)
    price_tax = fields.Float(string='Tax Amount', compute='_compute_price_subtotal', store=True)
    price_total = fields.Float(string='Total', compute='_compute_price_subtotal', store=True)
    product_list_price = fields.Float(related='product_id.list_price', string='Sales Price', readonly=True)
    product_counter_price = fields.Float(related='product_id.counter_price', string='Sales Price (USD)', readonly=True)
    counter_currency_id = fields.Many2one(related='product_id.counter_currency_id', readonly=True)
    should_update_cost = fields.Boolean(string='Update Cost', default=False)

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        for record in records:
            if record.should_update_cost and record.product_id:
                record.product_id.standard_price = record.price_unit
                record.write({'should_update_cost': False})
        return records

    def write(self, vals):
        res = super().write(vals)
        if vals.get('should_update_cost') is not False:
            for record in self:
                if record.should_update_cost and record.product_id:
                    record.product_id.standard_price = record.price_unit
                    record.write({'should_update_cost': False})
        return res

    @api.depends('product_id', 'quick_purchase_id.is_untaxed', 'quick_purchase_id.vendor_id', 'quick_purchase_id.fiscal_position_id')
    def _compute_taxes_id(self):
        for line in self:
            if not line.product_id or (line.quick_purchase_id and line.quick_purchase_id.is_untaxed):
                line.taxes_id = [(5, 0, 0)]
                continue

            company = line.company_id or (line.quick_purchase_id and line.quick_purchase_id.company_id) or self.env.company
            supplier_taxes = line.product_id.supplier_taxes_id._filter_taxes_by_company(company)
            fpos = line.quick_purchase_id.fiscal_position_id if line.quick_purchase_id else False
            if not fpos and line.quick_purchase_id and line.quick_purchase_id.vendor_id:
                fpos = self.env['account.fiscal.position'].with_company(company)._get_fiscal_position(line.quick_purchase_id.vendor_id)

            if fpos:
                line.taxes_id = fpos.map_tax(supplier_taxes)
            else:
                line.taxes_id = supplier_taxes

    @api.depends('qty', 'price_unit', 'product_uom_id', 'product_id.uom_id', 'taxes_id')
    def _compute_price_subtotal(self):
        for line in self:
            if line.product_id and line.product_uom_id:
                ref_qty = line.product_uom_id._compute_quantity(line.qty, line.product_id.uom_id)
            else:
                ref_qty = line.qty

            if line.taxes_id:
                currency = (line.quick_purchase_id and line.quick_purchase_id.currency_id) or line.env.company.currency_id
                partner = line.quick_purchase_id.vendor_id if line.quick_purchase_id else False
                taxes_res = line.taxes_id.compute_all(
                    line.price_unit,
                    currency=currency,
                    quantity=ref_qty,
                    product=line.product_id,
                    partner=partner
                )
                line.price_subtotal = taxes_res['total_excluded']
                line.price_tax = taxes_res['total_included'] - taxes_res['total_excluded']
                line.price_total = taxes_res['total_included']
            else:
                subtotal = ref_qty * line.price_unit
                line.price_subtotal = subtotal
                line.price_tax = 0.0
                line.price_total = subtotal

    @api.onchange('product_id')
    def _onchange_product_id(self):
        if self.product_id:
            self.price_unit = self.product_id.standard_price
            self.product_uom_id = self.product_id.uom_po_id or self.product_id.uom_id
            self._compute_taxes_id()

class ProductTemplate(models.Model):
    _inherit = 'product.template'

    quick_qty = fields.Float(string='New Quantity to Set', compute='_compute_quick_qty', inverse='_inverse_quick_qty')

    @api.depends('qty_available')
    def _compute_quick_qty(self):
        for record in self:
            record.quick_qty = record.qty_available

    def _inverse_quick_qty(self):
        for record in self:
            if not record.id or not record.is_storable:
                continue
            warehouse = self.env['stock.warehouse'].search([('company_id', '=', self.env.company.id)], limit=1)
            location = warehouse.lot_stock_id
            if location:
                variant = record.product_variant_id or record.product_variant_ids[:1]
                if not variant:
                    continue
                current_qty = record.qty_available
                diff = record.quick_qty - current_qty
                if diff:
                    self.env['stock.quant']._update_available_quantity(variant, location, diff)

class AccountPaymentRegister(models.TransientModel):
    _inherit = 'account.payment.register'

    def _create_payments(self):
        payments = super()._create_payments()
        active_session = self.env['pos.session'].search([
            ('state', '=', 'opened'),
            ('user_id', '=', self.env.user.id)
        ], limit=1)
        if active_session:
            if not (self.journal_id == active_session.config_id.journal_id or self.journal_id == active_session.cash_journal_id or self.journal_id in active_session.payment_method_ids.journal_id):
                active_session = False
        if not active_session:
            open_sessions = self.env['pos.session'].search([('state', '=', 'opened')])
            for session in open_sessions:
                if self.journal_id == session.config_id.journal_id or self.journal_id == session.cash_journal_id or self.journal_id in session.payment_method_ids.journal_id:
                    active_session = session
                    break
        if active_session:
            for payment in payments:
                if payment.payment_type == 'outbound':
                    payment.write({'pos_session_id': active_session.id})
        return payments

class PosSession(models.Model):
    _inherit = 'pos.session'

    @api.depends('payment_method_ids', 'order_ids', 'cash_register_balance_start')
    def _compute_cash_balance(self):
        super()._compute_cash_balance()
        for session in self:
            payments = self.env['account.payment'].search([
                ('pos_session_id', '=', session.id),
                ('payment_type', '=', 'outbound'),
                ('state', 'in', ('posted', 'paid'))
            ])
            session.cash_register_balance_end -= sum(payments.mapped('amount'))
            session.cash_register_difference = session.cash_register_balance_end_real - session.cash_register_balance_end

    def get_closing_control_data(self):
        res = super().get_closing_control_data()
        payments = self.env['account.payment'].search([
            ('pos_session_id', '=', self.id),
            ('payment_type', '=', 'outbound'),
            ('state', 'in', ('posted', 'paid'))
        ])
        if payments and 'default_cash_details' in res and res['default_cash_details']:
            total_pay = sum(payments.mapped('amount'))
            res['default_cash_details']['amount'] -= total_pay
            if 'moves' not in res['default_cash_details']:
                res['default_cash_details']['moves'] = []
            for p in payments:
                res['default_cash_details']['moves'].append({
                    'name': p.memo or p.name or 'Vendor Bill Payment',
                    'amount': -p.amount
                })
        return res

