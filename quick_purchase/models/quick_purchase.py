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
                'product_id': product.id,
                'qty': 1.0,
                'product_uom_id': uom.id,
                'price_unit': product.standard_price,
            }
            new_line = self.env['quick.purchase.line'].new(new_line_vals)
            self.line_ids |= new_line

    name = fields.Char(string='Reference', required=True, readonly=True, copy=False, default='New')
    vendor_id = fields.Many2one('res.partner', string='Vendor', required=True, domain="['|', ('supplier_rank', '>', 0), ('is_company', '=', True)]")
    date = fields.Date(string='Date', required=True, default=fields.Date.context_today)
    journal_id = fields.Many2one('account.journal', string='Payment Journal', required=True, domain="[('type', 'in', ('bank', 'cash'))]")
    line_ids = fields.One2many('quick.purchase.line', 'quick_purchase_id', string='Lines')
    state = fields.Selection([
        ('draft', 'Draft'),
        ('confirmed', 'Confirmed'),
        ('done', 'Done')
    ], string='State', default='draft', required=True, readonly=True)
    purchase_id = fields.Many2one('purchase.order', string='Purchase Order', readonly=True)
    bill_id = fields.Many2one('account.move', string='Vendor Bill', readonly=True)
    amount_total = fields.Float(string='Total', compute='_compute_amount_total', store=True)

    @api.depends('line_ids.price_subtotal')
    def _compute_amount_total(self):
        for record in self:
            record.amount_total = sum(line.price_subtotal for line in record.line_ids)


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
            'order_line': [
                (0, 0, {
                    'product_id': line.product_id.id,
                    'product_qty': line.qty,
                    'price_unit': line.product_id.uom_id._compute_price(line.price_unit, line.product_uom_id),
                    'product_uom': line.product_uom_id.id,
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

class QuickPurchaseLine(models.Model):
    _name = 'quick.purchase.line'
    _description = 'Quick Purchase Line'

    quick_purchase_id = fields.Many2one('quick.purchase', string='Quick Purchase', ondelete='cascade')
    product_id = fields.Many2one('product.product', string='Product', required=True)
    qty = fields.Float(string='Quantity', default=1.0, required=True)
    price_unit = fields.Float(string='Unit Price', required=True)
    product_uom_id = fields.Many2one('uom.uom', string='Unit of Measure', required=True)
    price_subtotal = fields.Float(string='Subtotal', compute='_compute_price_subtotal', store=True)

    @api.depends('qty', 'price_unit', 'product_uom_id', 'product_id.uom_id')
    def _compute_price_subtotal(self):
        for line in self:
            if line.product_id and line.product_uom_id:
                ref_qty = line.product_uom_id._compute_quantity(line.qty, line.product_id.uom_id)
                line.price_subtotal = ref_qty * line.price_unit
            else:
                line.price_subtotal = line.qty * line.price_unit

    @api.onchange('product_id')
    def _onchange_product_id(self):
        if self.product_id:
            self.price_unit = self.product_id.standard_price
            self.product_uom_id = self.product_id.uom_po_id or self.product_id.uom_id

class ProductTemplate(models.Model):
    _inherit = 'product.template'

    quick_qty = fields.Float(string='New Quantity')

    def action_update_quantity(self):
        self.ensure_one()
        if not self.is_storable:
            return
        warehouse = self.env['stock.warehouse'].search([('company_id', '=', self.env.company.id)], limit=1)
        location = warehouse.lot_stock_id
        if location:
            variant = self.product_variant_id or self.product_variant_ids[:1]
            if not variant:
                return
            current_qty = self.qty_available
            diff = self.quick_qty - current_qty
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

