# -*- coding: utf-8 -*-
import logging
from odoo import models, fields, api, _
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    is_lebsouq_order = fields.Boolean(
        string='LebSouq Web Order',
        default=False,
        index=True,
        help="Flag set to True when this order arrives via LebSouq storefront split API (/api/v1/odoo/orders/split)."
    )

    lebsouq_prep_status = fields.Selection([
        ('to_prepare', 'To Prepare'),
        ('ready_for_pickup', 'Ready for Driver'),
        ('picked_up', 'Picked Up by Driver'),
        ('cancelled', 'Cancelled'),
    ], string='Preparation Status', default='to_prepare', tracking=True, index=True,
       help="Simplified preparation state machine for store clerks to fulfill marketplace orders.")

    lebsouq_delivery_notes = fields.Text(
        string='Delivery Notes / Landmarks',
        help="Customer special delivery instructions, apartment details, or landmarks."
    )

    order_lines_summary = fields.Text(
        string='Items to Pack',
        compute='_compute_order_lines_summary',
        help="Formatted summary of products and quantities to pack for quick retail clerk inspection."
    )

    @api.depends('order_line.product_id', 'order_line.product_uom_qty', 'order_line.name')
    def _compute_order_lines_summary(self):
        for order in self:
            items = []
            for line in order.order_line:
                if line.display_type:
                    continue
                qty = int(line.product_uom_qty) if line.product_uom_qty.is_integer() else line.product_uom_qty
                prod_name = line.product_id.display_name or line.name or _("Item")
                items.append(f"{qty}x {prod_name}")
            order.order_lines_summary = "\n".join(items) if items else _("No items to pack")

    def write(self, vals):
        """Enforce order line immutability once order is ready for pickup or picked up."""
        if 'order_line' in vals:
            for order in self:
                if order.is_lebsouq_order and order.lebsouq_prep_status in ('ready_for_pickup', 'picked_up'):
                    raise UserError(
                        _("Cannot modify order lines on LebSouq order '%s' because its preparation status is already '%s'.") % (
                            order.name, order.lebsouq_prep_status
                        )
                    )
        return super().write(vals)

    def action_mark_ready_for_pickup(self):
        """Transition order preparation status to ready_for_pickup for driver dispatch."""
        for order in self:
            if order.lebsouq_prep_status != 'to_prepare':
                raise UserError(_("Order '%s' is not in 'To Prepare' status.") % order.name)
            if order.state != 'sale':
                raise UserError(_("Order '%s' must be confirmed (in 'sale' state) before marking ready for driver pickup.") % order.name)
            valid_lines = order.order_line.filtered(lambda l: not l.display_type)
            if not valid_lines:
                raise UserError(_("Order '%s' contains no order lines to prepare.") % order.name)
            order.write({'lebsouq_prep_status': 'ready_for_pickup'})
            _logger.info("LebSouq Order %s marked ready for driver pickup.", order.name)
        return True

    def action_mark_picked_up(self):
        """Transition order preparation status to picked_up when courier collects packages."""
        for order in self:
            if order.lebsouq_prep_status != 'ready_for_pickup':
                raise UserError(_("Order '%s' is not marked 'Ready for Driver'.") % order.name)
            order.write({'lebsouq_prep_status': 'picked_up'})
            _logger.info("LebSouq Order %s marked as picked up by driver.", order.name)
        return True


class SaleOrderLine(models.Model):
    _inherit = 'sale.order.line'

    def write(self, vals):
        """Enforce immutability of products, quantities, prices on locked fulfillment statuses."""
        locked_fields = {'product_id', 'product_uom_qty', 'product_uom', 'price_unit', 'discount'}
        if locked_fields.intersection(vals):
            for line in self:
                if line.order_id.is_lebsouq_order and line.order_id.lebsouq_prep_status in ('ready_for_pickup', 'picked_up'):
                    raise UserError(
                        _("Cannot modify product or quantity for line '%s' on LebSouq order '%s' because preparation status is '%s'.") % (
                            line.name, line.order_id.name, line.order_id.lebsouq_prep_status
                        )
                    )
        return super().write(vals)

    def unlink(self):
        """Prevent deletion of lines on locked fulfillment statuses."""
        for line in self:
            if line.order_id.is_lebsouq_order and line.order_id.lebsouq_prep_status in ('ready_for_pickup', 'picked_up'):
                raise UserError(
                    _("Cannot delete line '%s' from LebSouq order '%s' because preparation status is '%s'.") % (
                        line.name, line.order_id.name, line.order_id.lebsouq_prep_status
                    )
                )
        return super().unlink()
