# -*- coding: utf-8 -*-
import logging
import requests
from odoo import models, fields, api

_logger = logging.getLogger(__name__)


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    checkout_order_uuid = fields.Char(
        string='Checkout Order UUID',
        index=True,
        copy=False,
        help="Unique identifier from LebSouq storefront checkout."
    )
    delivery_recipient_name = fields.Char(
        string='Delivery Recipient Name',
        copy=False,
        help="Full name of delivery recipient."
    )
    delivery_recipient_phone = fields.Char(
        string='Delivery Recipient Phone',
        copy=False,
        help="Contact phone number of delivery recipient."
    )
    delivery_governorate = fields.Char(
        string='Delivery Governorate',
        copy=False,
        help="Governorate/Province for delivery."
    )
    delivery_district = fields.Char(
        string='Delivery District',
        copy=False,
        help="District/Caza for delivery."
    )
    delivery_city = fields.Char(
        string='Delivery City',
        copy=False,
        help="City/Town for delivery."
    )
    delivery_street = fields.Char(
        string='Delivery Street / Address',
        copy=False,
        help="Street name and street address line."
    )
    delivery_building_details = fields.Char(
        string='Delivery Building Details',
        copy=False,
        help="Building name, floor, and apartment information."
    )
    delivery_landmarks = fields.Text(
        string='Delivery Landmarks',
        copy=False,
        help="Nearby landmarks and special delivery instructions."
    )

    def action_confirm(self):
        """Override action_confirm to emit inventory reservation webhooks for storable products."""
        res = super().action_confirm()
        for order in self:
            order._dispatch_lebsouq_inventory_webhooks()
        return res

    def _dispatch_lebsouq_inventory_webhooks(self):
        """Send outbound inventory.reserved webhooks to LebSouq storefront."""
        self.ensure_one()
        param_obj = self.env['ir.config_parameter'].sudo()
        webhook_url = param_obj.get_param('lebsouq.inventory_webhook_url')
        if not webhook_url:
            _logger.debug("No 'lebsouq.inventory_webhook_url' parameter configured; skipping reservation webhook.")
            return

        webhook_secret = (
            param_obj.get_param('lebsouq.webhook_secret')
            or param_obj.get_param('lebsouq.storefront_webhook_secret')
            or ''
        )

        headers = {
            'Content-Type': 'application/json',
            'X-LebSouq-Secret': webhook_secret,
        }

        # Track already notified products in this order to avoid duplicate calls
        notified_products = set()

        for line in self.order_line:
            product = line.product_id
            if not product or product.id in notified_products:
                continue

            # In Odoo 18, check if product tracks inventory
            is_storable = getattr(product, 'is_storable', False) or (
                getattr(product, 'type', '') != 'service'
                and getattr(product, 'detailed_type', '') == 'product'
            )
            if not is_storable:
                continue

            notified_products.add(product.id)

            # Evaluate available stock in the company context
            prod_in_company = product.with_company(self.company_id)
            stock_qty = max(0, int(prod_in_company.qty_available - prod_in_company.outgoing_qty))

            payload = {
                'event': 'inventory.reserved',
                'odoo_product_id': product.id,
                'sku': product.default_code or '',
                'odoo_company_id': self.company_id.id,
                'stock_qty': stock_qty,
                'timestamp': fields.Datetime.now().isoformat(),
            }

            try:
                response = requests.post(
                    webhook_url,
                    json=payload,
                    headers=headers,
                    timeout=5
                )
                _logger.info(
                    "LebSouq inventory reservation webhook sent for product %s (qty=%s, company=%s, status=%s)",
                    product.id, stock_qty, self.company_id.id, response.status_code
                )
            except Exception as exc:
                # Non-blocking error logging ensures standard order confirmation never crashes
                _logger.warning(
                    "Non-blocking error dispatching LebSouq inventory webhook for product %s to %s: %s",
                    product.id, webhook_url, exc
                )
