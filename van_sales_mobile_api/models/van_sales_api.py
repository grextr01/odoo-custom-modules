from odoo import models, api, fields, _
import logging

_logger = logging.getLogger(__name__)

class VanSalesApi(models.AbstractModel):
    _name = 'van.sales.api'
    _description = 'Van Sales Internal API Logic'

    @api.model
    def checkout_cart(self, partner_id, lines, pay_now):
        """
        Creates a Sale Order and processes delivery based on available stock.
        Items not in stock are moved to a Backorder automatically.
        """
        try:
            # 1. Create the Sale Order
            sale_order = self.env['sale.order'].create({
                'partner_id': partner_id,
                'order_line': [(0, 0, {
                    'product_id': line['product_id'],
                    'product_uom_qty': line['qty'],
                    'price_unit': line['price'],
                }) for line in lines],
            })
            sale_order.action_confirm()

            # 2. Process Pickings (Deliveries)
            for picking in sale_order.picking_ids.filtered(lambda x: x.state not in ('done', 'cancel')):
                # Check what is actually available in the van location
                picking.action_assign()
                
                # Immediate Transfer logic: set quantities to what Odoo found available
                for move in picking.move_ids:
                    move.quantity = move.quantity # Odoo sets this to available qty after action_assign
                
                # 3. Validate the picking
                # If availability is less than demand, Odoo will trigger backorder logic
                res = picking.button_validate()
                
                # Handle the Backorder Wizard if it pops up
                if isinstance(res, dict) and res.get('res_model') == 'stock.backorder.confirmation':
                    wizard = self.env['stock.backorder.confirmation'].with_context(res['context']).create({})
                    # 'process' creates the backorder for the remaining items
                    wizard.process()

            # 4. Invoicing Logic
            invoice_id = False
            if pay_now:
                # Odoo will only invoice the 'Delivered' quantities by default
                invoice = sale_order._create_invoices()
                invoice.action_post()
                invoice_id = invoice.id

                # Register cash payment
                cash_journal = self.env['account.journal'].search([
                    ('type', '=', 'cash'),
                    ('company_id', '=', self.env.company.id)
                ], limit=1)
                if cash_journal:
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
                'invoice_id': invoice_id
            }

        except Exception as e:
            _logger.error(f"Checkout Cart Error: {str(e)}")
            return {'success': False, 'error': str(e)}