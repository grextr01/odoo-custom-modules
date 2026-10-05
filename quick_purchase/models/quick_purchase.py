from odoo import models, fields, api, _
from odoo.exceptions import UserError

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
    journal_id = fields.Many2one(
        'account.journal', string='Payment Journal', required=False,
        domain="[('type', 'in', ('bank', 'cash')), ('company_id', '=', company_id)]"
    )
    payment_line_ids = fields.One2many(
        'quick.purchase.payment.line', 'purchase_id', string='Payment Allocations'
    )
    total_paid_converted = fields.Float(
        string='Total Allocated Payments',
        compute='_compute_payment_totals', store=True
    )
    amount_residual = fields.Float(
        string='Remaining Balance',
        compute='_compute_payment_totals', store=True
    )
    payment_tolerance = fields.Float(string='Payment Tolerance', default=500.0)
    is_paid = fields.Boolean(string='Fully Paid', compute='_compute_is_paid', store=True)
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

    @api.depends('amount_total', 'payment_line_ids.converted_amount')
    def _compute_payment_totals(self):
        for record in self:
            record.total_paid_converted = sum(line.converted_amount for line in record.payment_line_ids)
            record.amount_residual = max(0.0, record.amount_total - record.total_paid_converted)

    @api.depends('state', 'bill_id.payment_state', 'amount_residual', 'payment_tolerance', 'payment_line_ids')
    def _compute_is_paid(self):
        for record in self:
            is_bill_paid = bool(record.bill_id and record.bill_id.payment_state in ('paid', 'in_payment'))
            record.is_paid = (record.state == 'done') or is_bill_paid or (record.state == 'confirmed' and record.amount_residual <= record.payment_tolerance and bool(record.payment_line_ids))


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
        if not self.bill_id or self.bill_id.state != 'posted':
            raise UserError(_("The vendor bill must be confirmed and posted before registering payments."))

        # Fallback to single payment via journal_id if no payment lines exist
        if not self.payment_line_ids:
            if not self.journal_id:
                raise UserError(_("Please define payment allocation lines or select a payment journal."))
            self.env['quick.purchase.payment.line'].create({
                'purchase_id': self.id,
                'journal_id': self.journal_id.id,
                'amount': self.amount_total,
                'exchange_rate': 1.0,
                'converted_amount': self.amount_total,
            })

        # Validate tolerance
        if (self.total_paid_converted - self.amount_total) > self.payment_tolerance:
            raise UserError(_(
                "The total allocated payment (%s) exceeds the bill total (%s) by more than the allowed tolerance (%s).",
                self.total_paid_converted, self.amount_total, self.payment_tolerance
            ))

        for line in self.payment_line_ids:
            if line.payment_id and line.payment_id.state not in ('draft', 'canceled'):
                continue
            if line.amount <= 0:
                continue

            pay_curr = line.payment_currency_id or line.journal_id.currency_id or self.company_id.currency_id

            session = line.pos_session_id
            if not session and (getattr(line.journal_id, 'is_pos_till', False) or line.journal_id.type == 'cash'):
                open_sessions = self.env['pos.session'].search([
                    ('state', '=', 'opened'),
                    ('company_id', '=', self.company_id.id)
                ], order='id desc')
                user_session = open_sessions.filtered(lambda s: s.user_id == self.env.user)
                target_sessions = user_session or open_sessions
                for s in target_sessions:
                    if (line.journal_id == s.config_id.journal_id or
                        line.journal_id == s.cash_journal_id or
                        line.journal_id in s.payment_method_ids.journal_id or
                        getattr(line.journal_id, 'is_pos_till', False)):
                        session = s
                        line.pos_session_id = s.id
                        break

            pay_vals = {
                'partner_id': self.vendor_id.id,
                'amount': line.amount,
                'currency_id': pay_curr.id,
                'journal_id': line.journal_id.id,
                'payment_type': 'outbound',
                'partner_type': 'supplier',
                'memo': f"Quick Purchase: {self.name}",
                'date': self.date,
            }
            if line.pos_session_id:
                pay_vals['pos_session_id'] = line.pos_session_id.id

            payment = self.env['account.payment'].create(pay_vals)
            line.payment_id = payment.id

            if pay_curr != self.company_id.currency_id and line.converted_amount:
                liquidity_lines, counterpart_lines, writeoff_lines = payment._seek_for_lines()
                if counterpart_lines:
                    counterpart_lines.write({
                        'debit': line.converted_amount,
                        'credit': 0.0,
                        'balance': line.converted_amount,
                    })
                if liquidity_lines:
                    liquidity_lines.write({
                        'credit': line.converted_amount,
                        'debit': 0.0,
                        'balance': -line.converted_amount,
                    })

            payment.action_post()

            pay_payable = payment.move_id.line_ids.filtered(
                lambda l: l.account_id.account_type == 'liability_payable' and not l.reconciled
            )
            bill_payable = self.bill_id.line_ids.filtered(
                lambda l: l.account_id.account_type == 'liability_payable' and not l.reconciled
            )
            if pay_payable and bill_payable:
                (pay_payable + bill_payable).reconcile()

            if line.pos_session_id:
                line.pos_session_id._compute_expected_cash_split()

        if self.bill_id.payment_state in ('paid', 'in_payment') or self.amount_residual <= self.payment_tolerance:
            self.state = 'done'

    def action_cancel(self):
        self.ensure_one()
        if self.state == 'cancelled':
            return
        for line in self.payment_line_ids:
            if line.payment_id and line.payment_id.state not in ('draft', 'canceled'):
                line.payment_id.action_cancel()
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
                ('state', 'in', ('posted', 'paid')),
                ('currency_id', '=', session.company_id.currency_id.id)
            ])
            expense_lines = self.env['quick.expense.payment.line'].search([
                ('pos_session_id', '=', session.id),
                ('expense_id.state', '=', 'posted'),
                ('payment_currency_id', '=', session.company_id.currency_id.id)
            ])
            session.cash_register_balance_end -= (sum(payments.mapped('amount')) + sum(expense_lines.mapped('amount')))
            session.cash_register_difference = session.cash_register_balance_end_real - session.cash_register_balance_end

    def get_closing_control_data(self):
        res = super().get_closing_control_data()
        session = self
        counter_currency = session.config_id.counter_currency_id or session.company_id.counter_currency_id
        payments = self.env['account.payment'].search([
            ('pos_session_id', '=', session.id),
            ('payment_type', '=', 'outbound'),
            ('state', 'in', ('posted', 'paid'))
        ])
        expense_lines = self.env['quick.expense.payment.line'].search([
            ('pos_session_id', '=', session.id),
            ('expense_id.state', '=', 'posted')
        ])
        outbound_base = sum(payments.filtered(lambda p: p.currency_id == session.company_id.currency_id).mapped('amount')) + \
                        sum(expense_lines.filtered(lambda l: l.payment_currency_id == session.company_id.currency_id).mapped('amount'))
        outbound_counter = (sum(payments.filtered(lambda p: p.currency_id == counter_currency).mapped('amount')) + \
                           sum(expense_lines.filtered(lambda l: l.payment_currency_id == counter_currency).mapped('amount'))) if counter_currency else 0.0

        res['outbound_cash_base'] = outbound_base
        res['outbound_cash_counter'] = outbound_counter
        all_outbound = [{
            'id': f"pay_{p.id}",
            'name': p.memo or p.name or 'Vendor Payment',
            'amount': p.amount,
            'currency': p.currency_id.name,
            'currency_symbol': p.currency_id.symbol or p.currency_id.name,
            'is_counter': (p.currency_id == counter_currency),
        } for p in payments]
        for el in expense_lines:
            all_outbound.append({
                'id': f"exp_{el.id}",
                'name': f"Expense: {el.expense_id.description or el.expense_id.name}",
                'amount': el.amount,
                'currency': el.payment_currency_id.name,
                'currency_symbol': el.payment_currency_id.symbol or el.payment_currency_id.name,
                'is_counter': (el.payment_currency_id == counter_currency),
            })
        res['outbound_payments'] = all_outbound

        if 'default_cash_details' in res and res['default_cash_details']:
            res['default_cash_details']['amount'] -= outbound_base
            if 'moves' not in res['default_cash_details']:
                res['default_cash_details']['moves'] = []
            for p in payments.filtered(lambda p: p.currency_id == session.company_id.currency_id):
                res['default_cash_details']['moves'].append({
                    'name': p.memo or p.name or 'Vendor Bill Payment',
                    'amount': -p.amount
                })
            for el in expense_lines.filtered(lambda l: l.payment_currency_id == session.company_id.currency_id):
                res['default_cash_details']['moves'].append({
                    'name': f"Expense: {el.expense_id.description or el.expense_id.name}",
                    'amount': -el.amount
                })
        return res

