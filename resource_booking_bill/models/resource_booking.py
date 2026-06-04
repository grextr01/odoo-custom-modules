# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import models
from odoo.exceptions import UserError


class ResourceBooking(models.Model):
    _inherit = "resource.booking"

    def action_bill_customer(self):
        """
        Create a Sale Order for this booking's customer and open it.

        Logic:
        1. Validate that a partner (customer) is set on the booking.
        2. Find the Product linked to this booking's Type via
           product.template.resource_booking_type_id.
        3. Create a sale.order for that partner with that product.
        4. Link sale_order_line_id on the booking back to the new SO line
           (field provided by sale_resource_booking).
        5. Return an action that opens the new Sale Order form.
        """
        self.ensure_one()

        # 1. Validate partner
        if not self.partner_id:
            raise UserError(
                "Cannot create a bill: this booking has no customer.\n"
                "Please add an Attendee to the booking first."
            )

        # 2. Find a product linked to this booking type
        #    sale_resource_booking adds resource_booking_type_id on product.template
        product_tmpl = self.env["product.template"].search(
            [("resource_booking_type_id", "=", self.type_id.id)],
            limit=1,
        )
        if not product_tmpl:
            raise UserError(
                f"No product is linked to booking type '{self.type_id.name}'.\n\n"
                "Go to Sales → Products, open a service product and in the "
                "Sales tab set its 'Booking type' field to this type."
            )
        # Use the first product variant (simplest common case)
        product = product_tmpl.product_variant_id

        # 3. Create the Sale Order
        sale_order = self.env["sale.order"].create(
            {
                "partner_id": self.partner_id.id,
                "order_line": [
                    (
                        0,
                        0,
                        {
                            "product_id": product.id,
                            "product_uom_qty": 1,
                            "price_unit": product.lst_price,
                            "name": (
                                product_tmpl.description_sale
                                or product_tmpl.name
                            ),
                        },
                    )
                ],
            }
        )

        # 4. Link this booking to the new sale order line
        #    (sale_order_line_id is added by sale_resource_booking)
        if sale_order.order_line:
            self.sale_order_line_id = sale_order.order_line[0]

        # 5. Open the newly created Sale Order
        return {
            "type": "ir.actions.act_window",
            "name": "Sale Order",
            "res_model": "sale.order",
            "res_id": sale_order.id,
            "view_mode": "form",
            "target": "current",
        }
