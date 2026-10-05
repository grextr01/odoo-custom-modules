# -*- coding: utf-8 -*-
import hashlib
import hmac
import json
import time

from odoo import fields
from odoo.tests.common import HttpCase, tagged


@tagged('post_install', '-at_install', 'lebsouq_integration')
class TestSplitRouter(HttpCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # 1. Configure LebSouq webhook secret parameter
        cls.secret = "lebsouq_test_secret_for_regression_2026"
        cls.env['ir.config_parameter'].sudo().set_param('lebsouq.webhook_secret', cls.secret)
        cls.env['ir.config_parameter'].sudo().set_param('lebsouq.inventory_webhook_url', False)

        # 2. Setup Multi-Company environment
        cls.main_company = cls.env.ref('base.main_company')
        existing_merchants = cls.env['res.company'].search([('id', '!=', cls.main_company.id)])

        if existing_merchants:
            cls.merchant_a = existing_merchants[0]
        else:
            cls.merchant_a = cls.env['res.company'].create({
                'name': 'LebSouq Merchant A',
                'currency_id': cls.main_company.currency_id.id,
            })

        if len(existing_merchants) > 1:
            cls.merchant_b = existing_merchants[1]
        else:
            cls.merchant_b = cls.env['res.company'].create({
                'name': 'LebSouq Merchant B',
                'currency_id': cls.main_company.currency_id.id,
            })

        # Ensure warehouses exist for both companies
        for comp, code, name in [(cls.merchant_a, 'WHA', 'Merchant A WH'), (cls.merchant_b, 'WHB', 'Merchant B WH')]:
            wh = cls.env['stock.warehouse'].search([('company_id', '=', comp.id)], limit=1)
            if not wh:
                cls.env['stock.warehouse'].create({
                    'name': name,
                    'code': code,
                    'company_id': comp.id,
                })

        # 3. Create storable products for testing order splits
        cls.product_a = cls.env['product.product'].with_company(cls.merchant_a).create({
            'name': 'LebSouq Regression Olive Oil',
            'default_code': 'LSQ-TEST-OLIVE',
            'type': 'consu',
            'is_storable': True,
            'list_price': 25.0,
            'company_id': False,
        })
        cls.product_a.product_tmpl_id.write({'taxes_id': [(5, 0, 0)]})
        cls.product_a.write({'taxes_id': [(5, 0, 0)]})

        cls.product_b = cls.env['product.product'].with_company(cls.merchant_b).create({
            'name': 'LebSouq Regression Cedar Honey',
            'default_code': 'LSQ-TEST-HONEY',
            'type': 'consu',
            'is_storable': True,
            'list_price': 40.0,
            'company_id': False,
        })
        cls.product_b.product_tmpl_id.write({'taxes_id': [(5, 0, 0)]})
        cls.product_b.write({'taxes_id': [(5, 0, 0)]})

        # Flush setup changes to DB
        cls.env.flush_all()

    def _sign_and_post(self, payload_dict, timestamp=None, secret=None, skip_sig=False, custom_headers=None):
        """Helper to serialize payload, sign HMAC-SHA256, and send HTTP POST."""
        raw_body = json.dumps(payload_dict).encode('utf-8')
        ts = str(int(timestamp if timestamp is not None else time.time()))
        sec = secret or self.secret

        headers = {
            'Content-Type': 'application/json',
            'X-LebSouq-Timestamp': ts,
        }
        if not skip_sig:
            sig = hmac.new(sec.encode('utf-8'), raw_body, hashlib.sha256).hexdigest()
            headers['X-LebSouq-Signature'] = sig

        if custom_headers:
            headers.update(custom_headers)

        return self.url_open('/api/v1/odoo/orders/split', data=raw_body, headers=headers)

    def test_01_missing_signature_returns_401(self):
        """Verifies that unauthorized requests without HMAC signature or with invalid signature return HTTP 401."""
        sample_payload = {
            "checkout_order_uuid": f"chk_test_unauth_{int(time.time())}",
            "splits": []
        }

        # 1. Missing signature header
        res_missing = self._sign_and_post(sample_payload, skip_sig=True)
        self.assertEqual(res_missing.status_code, 401, "Requests missing X-LebSouq-Signature header must return 401")
        data_missing = res_missing.json()
        self.assertEqual(data_missing.get('error'), 'Unauthorized')

        # 2. Tampered / invalid signature header
        res_invalid = self._sign_and_post(
            sample_payload,
            custom_headers={'X-LebSouq-Signature': '0000000000000000000000000000000000000000000000000000000000000000'}
        )
        self.assertEqual(res_invalid.status_code, 401, "Requests with invalid HMAC signature must return 401")
        data_invalid = res_invalid.json()
        self.assertEqual(data_invalid.get('error'), 'Unauthorized')

    def test_02_timestamp_drift_rejection(self):
        """Verifies that requests with timestamp drift > 300 seconds return HTTP 401."""
        sample_payload = {
            "checkout_order_uuid": f"chk_test_drift_{int(time.time())}",
            "splits": []
        }

        # 1. Past drift > 300 seconds (360 seconds ago)
        drifted_past = time.time() - 360
        res_past = self._sign_and_post(sample_payload, timestamp=drifted_past)
        self.assertEqual(res_past.status_code, 401, "Requests with timestamp drift > 300s in past must return 401")
        data_past = res_past.json()
        self.assertEqual(data_past.get('error'), 'Unauthorized')

        # 2. Future drift > 300 seconds (360 seconds ahead)
        drifted_future = time.time() + 360
        res_future = self._sign_and_post(sample_payload, timestamp=drifted_future)
        self.assertEqual(res_future.status_code, 401, "Requests with timestamp drift > 300s in future must return 401")
        data_future = res_future.json()
        self.assertEqual(data_future.get('error'), 'Unauthorized')

    def test_03_valid_order_creation_and_idempotency(self):
        """
        Comprehensive test:
        1. Sends valid signed multi-vendor split payload.
        2. Confirms HTTP 201 response.
        3. Verifies vendor orders with is_lebsouq_order=True and lebsouq_prep_status='to_prepare'.
        4. Verifies central delivery fee order under base.main_company.
        5. Replays same payload and confirms HTTP 200 idempotent response without duplicates.
        """
        checkout_uuid = f"chk_integration_{int(time.time())}"
        payload = {
            "checkout_order_uuid": checkout_uuid,
            "customer": {
                "name": "Nour Gemayel",
                "phone": "+96171987654",
                "governorate": "Beirut",
                "district": "Achrafieh",
                "city": "Beirut",
                "address": "Sursock St, Bldg 15",
                "building_details": "Floor 3, Apt 12",
                "notes": "Ring bell 12, gate code: 1234",
            },
            "splits": [
                {
                    "odoo_company_id": self.merchant_a.id,
                    "lines": [
                        {
                            "odoo_product_id": self.product_a.id,
                            "quantity": 2,
                            "unit_price": 25.0,
                        }
                    ]
                },
                {
                    "odoo_company_id": self.merchant_b.id,
                    "lines": [
                        {
                            "odoo_product_id": self.product_b.id,
                            "quantity": 1,
                            "unit_price": 40.0,
                        }
                    ]
                }
            ],
            "delivery_fee": 6.5,
        }

        # Step 1: Initial Split Order POST
        res_initial = self._sign_and_post(payload)
        self.assertEqual(res_initial.status_code, 201, f"Expected 201 Created but got {res_initial.status_code}: {res_initial.text}")
        data_initial = res_initial.json()

        self.assertEqual(data_initial.get('checkout_order_uuid'), checkout_uuid)
        vendor_orders_resp = data_initial.get('vendor_orders', [])
        self.assertEqual(len(vendor_orders_resp), 2, "Response should detail exactly 2 vendor orders")
        self.assertIsNotNone(data_initial.get('central_delivery_order'), "Response should detail central delivery order")
        self.assertEqual(data_initial['central_delivery_order'].get('delivery_fee'), 6.5)

        # Expected total: (2 * 25.0) + (1 * 40.0) + 6.5 = 50 + 40 + 6.5 = 96.5
        self.assertAlmostEqual(data_initial.get('total_order_amount'), 96.5, places=2)

        # Step 2: Verify Database Records
        self.env.invalidate_all()

        # Check vendor orders
        vendor_orders = self.env['sale.order'].search([
            ('checkout_order_uuid', '=', checkout_uuid),
            ('is_lebsouq_order', '=', True)
        ], order='id asc')
        self.assertEqual(len(vendor_orders), 2, "There must be 2 vendor orders created in DB")

        for order in vendor_orders:
            self.assertEqual(order.lebsouq_prep_status, 'to_prepare')
            self.assertEqual(order.state, 'sale', "Orders must be confirmed immediately to reserve stock")
            self.assertEqual(order.delivery_recipient_name, "Nour Gemayel")
            self.assertEqual(order.delivery_governorate, "Beirut")
            self.assertEqual(order.delivery_city, "Beirut")
            self.assertEqual(order.delivery_street, "Sursock St, Bldg 15")
            self.assertEqual(order.delivery_building_details, "Floor 3, Apt 12")
            self.assertEqual(order.delivery_landmarks, "Ring bell 12, gate code: 1234")

        # Check central delivery fee order
        delivery_orders = self.env['sale.order'].search([
            ('client_order_ref', '=', f"{checkout_uuid}-DELIVERY")
        ])
        self.assertEqual(len(delivery_orders), 1, "There must be exactly 1 delivery order in DB")
        deliv_order = delivery_orders[0]
        self.assertEqual(deliv_order.company_id, self.main_company, "Delivery order must belong to parent company LebSouq SAL")
        self.assertFalse(deliv_order.is_lebsouq_order, "Delivery order is_lebsouq_order must be False")
        self.assertEqual(deliv_order.state, 'sale')
        self.assertAlmostEqual(deliv_order.amount_total, 6.5, places=2)

        # Step 3: Replay Idempotency Check
        res_replay = self._sign_and_post(payload)
        self.assertEqual(res_replay.status_code, 200, "Replaying same checkout_order_uuid must return HTTP 200")
        data_replay = res_replay.json()
        self.assertTrue(data_replay.get('idempotent'), "Idempotent flag must be set to True")
        self.assertEqual(data_replay.get('checkout_order_uuid'), checkout_uuid)
        self.assertEqual(len(data_replay.get('vendor_orders', [])), 2)
        self.assertAlmostEqual(data_replay.get('total_order_amount'), 96.5, places=2)

        # Verify no duplicate orders were created
        all_related_orders = self.env['sale.order'].search([
            ('checkout_order_uuid', '=', checkout_uuid)
        ])
        self.assertEqual(len(all_related_orders), 3, "No duplicate sale.order records should be created on replay")

    def test_04_outbound_inventory_reservation_webhook(self):
        """Verifies that sale order confirmation triggers outbound inventory.reserved webhook with correct payload & headers."""
        from unittest.mock import patch

        webhook_url = "https://storefront.lebsouq.com/api/webhooks/inventory"
        self.env['ir.config_parameter'].sudo().set_param('lebsouq.inventory_webhook_url', webhook_url)
        self.env['ir.config_parameter'].sudo().set_param('lebsouq.webhook_secret', self.secret)

        customer = self.env['res.partner'].search([('ref', '=', 'LEBSOUQ_STOREFRONT_CUSTOMER')], limit=1)
        if not customer:
            customer = self.env['res.partner'].create({
                'name': 'LebSouq Public Storefront',
                'ref': 'LEBSOUQ_STOREFRONT_CUSTOMER',
            })

        order = self.env['sale.order'].with_company(self.merchant_a).create({
            'company_id': self.merchant_a.id,
            'partner_id': customer.id,
            'order_line': [(0, 0, {
                'product_id': self.product_a.id,
                'product_uom_qty': 3.0,
                'price_unit': 25.0,
            })],
        })

        with patch('requests.post') as mock_post:
            mock_post.return_value.status_code = 200
            order.action_confirm()

            self.assertTrue(mock_post.called, "requests.post should be called on order confirmation")
            calls = [c for c in mock_post.call_args_list if c.kwargs.get('json', {}).get('odoo_product_id') == self.product_a.id]
            self.assertTrue(calls, "An inventory.reserved webhook must be sent for product_a")

            call_kwargs = calls[0].kwargs
            self.assertEqual(calls[0].args[0], webhook_url)

            headers = call_kwargs.get('headers', {})
            self.assertEqual(headers.get('Content-Type'), 'application/json')
            self.assertEqual(headers.get('X-LebSouq-Secret'), self.secret)

            payload = call_kwargs.get('json', {})
            self.assertEqual(payload.get('event'), 'inventory.reserved')
            self.assertEqual(payload.get('sku'), self.product_a.default_code)
            self.assertEqual(payload.get('odoo_company_id'), self.merchant_a.id)
            self.assertIn('stock_qty', payload)
            self.assertIn('timestamp', payload)
