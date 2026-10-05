# -*- coding: utf-8 -*-
import hashlib
import hmac
import json
import logging
import os
import time

import odoo
import odoo.service.db
from odoo import http, fields, api, SUPERUSER_ID
from odoo.http import request

_logger = logging.getLogger(__name__)


class LebSouqSplitOrderRouter(http.Controller):

    def _resolve_env(self):
        """Ensure a working superuser environment regardless of routing context."""
        if getattr(request, 'env', None) is not None and getattr(request.env, 'cr', None) is not None:
            return request.env(user=SUPERUSER_ID)

        db_name = getattr(request.session, 'db', None) or getattr(request, 'db', None) or odoo.tools.config.get('db_name')
        if not db_name:
            dbs = odoo.service.db.list_dbs()
            if dbs:
                db_name = dbs[0]

        registry = odoo.registry(db_name)
        return api.Environment(registry.cursor(readonly=False), SUPERUSER_ID, {})

    @http.route(
        '/api/v1/odoo/orders/split',
        type='http',
        auth='none',
        methods=['POST'],
        csrf=False,
        readonly=False
    )
    def split_order_endpoint(self, **kwargs):
        """
        Inbound Split-on-Arrival REST API for LebSouq.com marketplace checkout.
        Splits a single customer checkout cart into isolated multi-company vendor orders
        plus an optional central delivery fee order under LebSouq SAL parent company.
        """
        raw_body = request.httprequest.get_data()
        signature_header = request.httprequest.headers.get('X-LebSouq-Signature', '').strip()
        timestamp_header = request.httprequest.headers.get('X-LebSouq-Timestamp', '').strip()

        env = self._resolve_env()

        # 1. Replay Protection: Check X-LebSouq-Timestamp
        if not timestamp_header:
            _logger.warning("Rejected split request: missing X-LebSouq-Timestamp header.")
            return request.make_json_response({
                "error": "Unauthorized",
                "message": "Missing X-LebSouq-Timestamp header."
            }, status=401)

        try:
            timestamp = int(timestamp_header)
        except (ValueError, TypeError):
            _logger.warning("Rejected split request: non-integer X-LebSouq-Timestamp header '%s'.", timestamp_header)
            return request.make_json_response({
                "error": "Unauthorized",
                "message": "Invalid X-LebSouq-Timestamp header format."
            }, status=401)

        current_time = time.time()
        if abs(current_time - timestamp) > 300:
            _logger.warning(
                "Rejected split request: timestamp drift > 300s (server_time=%d, req_time=%d, diff=%0.2fs).",
                int(current_time), timestamp, abs(current_time - timestamp)
            )
            return request.make_json_response({
                "error": "Unauthorized",
                "message": "Timestamp drift exceeds 300 seconds tolerance window."
            }, status=401)

        # 2. Secret Resolution & Signature Verification
        webhook_secret = (
            env['ir.config_parameter'].sudo().get_param('lebsouq.webhook_secret')
            or env['ir.config_parameter'].sudo().get_param('lebsouq.storefront_webhook_secret')
            or os.environ.get('LEBSOUQ_WEBHOOK_SECRET')
        )

        if not webhook_secret:
            _logger.error("LebSouq webhook secret is not configured on this server ('lebsouq.webhook_secret').")
            return request.make_json_response({
                "error": "Unauthorized",
                "message": "LebSouq webhook secret is not configured on server."
            }, status=401)

        if not signature_header:
            _logger.warning("Rejected split request: missing X-LebSouq-Signature header.")
            return request.make_json_response({
                "error": "Unauthorized",
                "message": "Missing X-LebSouq-Signature header."
            }, status=401)

        clean_sig = signature_header[7:].strip() if signature_header.startswith('sha256=') else signature_header
        expected_sig = hmac.new(
            webhook_secret.encode('utf-8'),
            raw_body,
            hashlib.sha256
        ).hexdigest()

        if not hmac.compare_digest(expected_sig.lower(), clean_sig.lower()):
            _logger.warning("Rejected split request: invalid HMAC signature.")
            return request.make_json_response({
                "error": "Unauthorized",
                "message": "Invalid HMAC signature."
            }, status=401)

        # 3. Payload Parsing
        try:
            payload = json.loads(raw_body.decode('utf-8'))
        except Exception as e:
            _logger.warning("Malformed JSON payload received: %s", str(e))
            return request.make_json_response({
                "error": "Bad Request",
                "message": f"Malformed JSON payload: {str(e)}"
            }, status=400)

        checkout_order_uuid = payload.get('checkout_order_uuid')
        if not checkout_order_uuid:
            return request.make_json_response({
                "error": "Bad Request",
                "message": "Missing required field 'checkout_order_uuid'."
            }, status=400)

        # 4. Idempotency Check: Return existing orders if already processed
        existing_orders = env['sale.order'].sudo().search([
            ('checkout_order_uuid', '=', checkout_order_uuid)
        ], order='id asc')

        if existing_orders:
            _logger.info("Idempotent replay detected for checkout_order_uuid: %s", checkout_order_uuid)
            vendor_orders_data = []
            central_delivery_dict = None
            total_amount = 0.0

            for order in existing_orders:
                if order.client_order_ref and order.client_order_ref.endswith('-DELIVERY'):
                    central_delivery_dict = {
                        "sale_order_id": order.id,
                        "sale_order_name": order.name,
                        "delivery_fee": float(order.amount_total),
                    }
                    total_amount += float(order.amount_total)
                elif order.is_lebsouq_order:
                    vendor_orders_data.append({
                        "odoo_company_id": order.company_id.id,
                        "company_name": order.company_id.name,
                        "sale_order_id": order.id,
                        "sale_order_name": order.name,
                        "subtotal": float(order.amount_total),
                        "prep_status": order.lebsouq_prep_status,
                    })
                    total_amount += float(order.amount_total)

            return request.make_json_response({
                "checkout_order_uuid": checkout_order_uuid,
                "processed_at": fields.Datetime.now().isoformat(),
                "vendor_orders": vendor_orders_data,
                "central_delivery_order": central_delivery_dict,
                "total_order_amount": round(total_amount, 2),
                "idempotent": True,
            }, status=200)

        # 5. Shared Master Customer Resolution
        partner_obj = env['res.partner'].sudo()
        customer = partner_obj.search([('ref', '=', 'LEBSOUQ_STOREFRONT_CUSTOMER')], limit=1)
        if not customer:
            customer = partner_obj.create({
                'name': 'LebSouq Public Storefront',
                'ref': 'LEBSOUQ_STOREFRONT_CUSTOMER',
                'customer_rank': 1,
                'company_id': False,
            })
            _logger.info("Created shared master storefront customer: ID %s", customer.id)

        # 6. Extract Delivery & Logistics Information
        cust_info = payload.get('customer') or {}
        recipient_name = (
            payload.get('delivery_recipient_name')
            or cust_info.get('name')
            or cust_info.get('recipient_name')
            or 'LebSouq Valued Customer'
        )
        recipient_phone = (
            payload.get('delivery_recipient_phone')
            or cust_info.get('phone')
            or cust_info.get('recipient_phone')
            or ''
        )
        governorate = (
            payload.get('delivery_governorate')
            or cust_info.get('governorate')
            or ''
        )
        district = (
            payload.get('delivery_district')
            or cust_info.get('district')
            or ''
        )
        city = (
            payload.get('delivery_city')
            or cust_info.get('city')
            or ''
        )
        street = (
            payload.get('delivery_street')
            or cust_info.get('street')
            or cust_info.get('address')
            or ''
        )
        building_details = (
            payload.get('delivery_building_details')
            or cust_info.get('building_details')
            or cust_info.get('building')
            or ''
        )
        landmarks = (
            payload.get('delivery_landmarks')
            or cust_info.get('landmarks')
            or cust_info.get('notes')
            or ''
        )
        delivery_notes = landmarks or f"Deliver to: {street}, {city} ({district}, {governorate})"

        splits = payload.get('splits') or []
        if not splits:
            return request.make_json_response({
                "error": "Bad Request",
                "message": "Payload must include at least one vendor split in 'splits'."
            }, status=400)

        # 7. Multi-Company Split Order Creation
        vendor_orders_data = []
        total_order_amount = 0.0

        try:
            for split in splits:
                company = None
                if split.get('odoo_company_id'):
                    company = env['res.company'].sudo().browse(int(split['odoo_company_id']))
                elif split.get('company_short_code'):
                    company = (
                        env['res.company'].sudo().search([('code', '=', split['company_short_code'])], limit=1)
                        or env['res.company'].sudo().search([('name', 'ilike', split['company_short_code'])], limit=1)
                    )

                if not company or not company.exists():
                    return request.make_json_response({
                        "error": "Bad Request",
                        "message": f"Target company could not be resolved for split: {split}"
                    }, status=400)

                warehouse = env['stock.warehouse'].sudo().search([('company_id', '=', company.id)], limit=1)

                order_lines = []
                for line in split.get('lines', []):
                    prod_id = line.get('odoo_product_id') or line.get('product_id')
                    sku = line.get('sku')
                    product = None

                    if prod_id:
                        product = env['product.product'].sudo().with_company(company).browse(int(prod_id))
                    if (not product or not product.exists()) and sku:
                        product = env['product.product'].sudo().with_company(company).search([('default_code', '=', sku)], limit=1)

                    if not product or not product.exists():
                        return request.make_json_response({
                            "error": "Bad Request",
                            "message": f"Product not found for line {line} in store '{company.name}'."
                        }, status=400)

                    quantity = float(line.get('quantity', 1.0))
                    unit_price = float(line.get('unit_price', product.list_price))

                    order_lines.append((0, 0, {
                        'product_id': product.id,
                        'product_uom_qty': quantity,
                        'price_unit': unit_price,
                        'name': product.display_name or product.name,
                    }))

                order_vals = {
                    'company_id': company.id,
                    'partner_id': customer.id,
                    'client_order_ref': checkout_order_uuid,
                    'checkout_order_uuid': checkout_order_uuid,
                    'is_lebsouq_order': True,
                    'lebsouq_prep_status': 'to_prepare',
                    'delivery_recipient_name': recipient_name,
                    'delivery_recipient_phone': recipient_phone,
                    'delivery_governorate': governorate,
                    'delivery_district': district,
                    'delivery_city': city,
                    'delivery_street': street,
                    'delivery_building_details': building_details,
                    'delivery_landmarks': landmarks,
                    'lebsouq_delivery_notes': delivery_notes,
                    'order_line': order_lines,
                }
                if warehouse:
                    order_vals['warehouse_id'] = warehouse.id

                vendor_order = env['sale.order'].sudo().with_company(company).create(order_vals)
                vendor_order.action_confirm()

                subtotal = float(vendor_order.amount_total)
                vendor_orders_data.append({
                    "odoo_company_id": company.id,
                    "company_name": company.name,
                    "sale_order_id": vendor_order.id,
                    "sale_order_name": vendor_order.name,
                    "subtotal": subtotal,
                    "prep_status": vendor_order.lebsouq_prep_status,
                })
                total_order_amount += subtotal

            # 8. Central Delivery Fee Order (LebSouq SAL parent company)
            delivery_fee = float(payload.get('delivery_fee', 0.0) or 0.0)
            central_delivery_dict = None

            if delivery_fee > 0:
                main_company = env.ref('base.main_company', raise_if_not_found=False)
                if not main_company or not main_company.exists():
                    main_company = env['res.company'].sudo().search([], order='id asc', limit=1)

                delivery_product = env['product.product'].sudo().with_company(main_company).search([
                    ('default_code', '=', 'LEBSOUQ_DELIVERY')
                ], limit=1)

                if not delivery_product:
                    delivery_product = env['product.product'].sudo().with_company(main_company).create({
                        'name': 'LebSouq Express Delivery Fee',
                        'default_code': 'LEBSOUQ_DELIVERY',
                        'type': 'service',
                        'list_price': delivery_fee,
                        'taxes_id': False,
                        'company_id': False,
                    })
                elif delivery_product.taxes_id:
                    delivery_product.sudo().write({'taxes_id': False})

                main_warehouse = env['stock.warehouse'].sudo().search([('company_id', '=', main_company.id)], limit=1)
                delivery_order_vals = {
                    'company_id': main_company.id,
                    'partner_id': customer.id,
                    'client_order_ref': f"{checkout_order_uuid}-DELIVERY",
                    'checkout_order_uuid': checkout_order_uuid,
                    'is_lebsouq_order': False,
                    'delivery_recipient_name': recipient_name,
                    'delivery_recipient_phone': recipient_phone,
                    'delivery_governorate': governorate,
                    'delivery_district': district,
                    'delivery_city': city,
                    'delivery_street': street,
                    'delivery_building_details': building_details,
                    'delivery_landmarks': landmarks,
                    'lebsouq_delivery_notes': delivery_notes,
                    'order_line': [(0, 0, {
                        'product_id': delivery_product.id,
                        'product_uom_qty': 1.0,
                        'price_unit': delivery_fee,
                        'tax_id': [(6, 0, [])],
                        'name': 'LebSouq Express Delivery Fee',
                    })],
                }
                if main_warehouse:
                    delivery_order_vals['warehouse_id'] = main_warehouse.id

                delivery_order = env['sale.order'].sudo().with_company(main_company).create(delivery_order_vals)
                delivery_order.action_confirm()

                central_delivery_dict = {
                    "sale_order_id": delivery_order.id,
                    "sale_order_name": delivery_order.name,
                    "delivery_fee": float(delivery_order.amount_total),
                }
                total_order_amount += float(delivery_order.amount_total)

            # 9. Return HTTP 201 Created Response
            return request.make_json_response({
                "checkout_order_uuid": checkout_order_uuid,
                "processed_at": fields.Datetime.now().isoformat(),
                "vendor_orders": vendor_orders_data,
                "central_delivery_order": central_delivery_dict,
                "total_order_amount": round(total_order_amount, 2),
            }, status=201)

        except Exception as e:
            _logger.exception("Unexpected error creating split orders for %s: %s", checkout_order_uuid, str(e))
            return request.make_json_response({
                "error": "Internal Server Error",
                "message": str(e),
            }, status=500)
