from odoo import api, fields, models, _
from odoo.exceptions import UserError
import logging

_logger = logging.getLogger(__name__)

class VanSalesAPI(models.AbstractModel):
    _name = 'van.sales.api'
    _description = 'Van Sales Backend Logic'

    @api.model
    def checkout_cart(self, partner_id, cart_items, pay_now=False):
        """
        Receives cart items from the OWL Client Action and processes the sale.
        cart_items format: [{'product_id': int, 'qty': float, 'price': float}, ...]
        """
        if not partner_id:
            raise UserError(_("Partner ID is missing."))
        if not cart_items:
            raise UserError(_("The cart is empty."))

        partner = self.env['res.partner'].browse(partner_id)
        if not partner.exists():
            raise UserError(_("Customer not found."))

        order_lines = []
        for item in cart_items:
            product = self.env['product.product'].browse(item['product_id'])
            if not product.exists():
                raise UserError(_(f"Product ID {item['product_id']} not found."))
            
            order_lines.append((0, 0, {
                'product_id': product.id,
                'product_uom_qty': item.get('qty', 1.0),
                'price_unit': item.get('price', product.lst_price),
            }))

        # 1. Create Sale Order
        sale_order = self.env['sale.order'].create({
            'partner_id': partner.id,
            'order_line': order_lines,
        })

        # 2. Confirm Sale Order
        sale_order.action_confirm()

        # 3. Force Delivery and Validate Quantities
        # Part A: Handle Storable Products (Force the Warehouse Picking)
        for picking in sale_order.picking_ids.filtered(lambda p: p.state not in ['done', 'cancel']):
            picking.action_assign() # Try to reserve stock
            for move in picking.move_ids.filtered(lambda m: m.state not in ['done', 'cancel']):
                move.quantity = move.product_uom_qty
                # Odoo 18 requires the 'picked' flag to bypass the barcode scanner app
                if hasattr(move, 'picked'):
                    move.picked = True
            
            # Validate while bypassing any "No Stock" or "Backorder" popups
            picking.with_context(skip_backorder=True, skip_immediate=True).button_validate()

        # Part B: Handle Consumables/Services (No Warehouse Picking)
        for line in sale_order.order_line:
            if line.product_id.type in ['consu', 'service'] and line.qty_delivered < line.product_uom_qty:
                line.qty_delivered = line.product_uom_qty

        # 4. Create and Post Invoice
        invoice_vals = sale_order._create_invoices()
        if not invoice_vals:
            raise UserError(_("Could not create invoice for this order."))
        
        # Resolve invoice record
        if isinstance(invoice_vals, dict) and invoice_vals.get('res_id'):
            invoice = self.env['account.move'].browse(invoice_vals['res_id'])
        elif isinstance(invoice_vals, dict) and invoice_vals.get('domain'):
            domain = invoice_vals.get('domain')
            invoice_ids = domain[0][2] if domain else []
            invoice = self.env['account.move'].browse(invoice_ids)
        else:
            invoice = invoice_vals

        if invoice.state == 'draft':
            invoice.action_post()

        # 5. Register Payment if Pay Now
        if pay_now:
            cash_journal = self.env['account.journal'].search([
                ('type', '=', 'cash'), 
                ('company_id', '=', self.env.company.id)
            ], limit=1)
            
            if not cash_journal:
                raise UserError(_("No Cash journal found to register the payment."))

            payment_register_wizard = self.env['account.payment.register'].with_context(
                active_model='account.move',
                active_ids=invoice.ids,
            ).create({
                'journal_id': cash_journal.id,
                'amount': invoice.amount_residual,
                'payment_date': fields.Date.context_today(self),
            })
            payment_register_wizard._create_payments()

        return {
            'success': True,
            'sale_order_id': sale_order.id,
            'sale_order_name': sale_order.name,
            'invoice_id': invoice.id,
            'invoice_name': invoice.name,
        }

    @api.model
    def get_customer_catalog(self, partner_id):
        """
        Fetches products and calculates their exact price based on the 
        customer's assigned pricelist.
        """
        partner = self.env['res.partner'].browse(partner_id)
        if not partner.exists():
            return []

        # Get the specific pricelist assigned to this customer
        pricelist = partner.property_product_pricelist

        # Fetch sellable products (limit 100 for tablet performance)
        products = self.env['product.product'].search([('sale_ok', '=', True)], limit=100)
        
        catalog = []
        for product in products:
            # If the customer has a pricelist, ask Odoo's engine to calculate the exact price
            if pricelist:
                # Calculate price for 1 unit
                final_price = pricelist._get_product_price(product, 1.0, partner=partner)
            else:
                # Fallback to standard price if no pricelist exists
                final_price = product.lst_price

            catalog.append({
                'id': product.id,
                'name': product.name,
                'lst_price': final_price, # Sending the calculated price instead of base price!
            })
            
        return catalog