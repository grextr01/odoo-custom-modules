# -*- coding: utf-8 -*-
{
    'name': 'LebSouq Integration',
    'version': '18.0.1.0.0',
    'category': 'Sales/Marketplace',
    'summary': 'Phase 2 Split Router & Outbound Inventory Reservation Webhook Sync for LebSouq Marketplace',
    'description': """
LebSouq Integration (Headless Multi-Tenant Bridge)
=================================================
This module serves as the transactional bridge between the Next.js Order & Cart Service
and the multi-tenant Odoo 18 backend:
* Split-on-Arrival Inbound REST API (/api/v1/odoo/orders/split) with HMAC-SHA256 & replay protection.
* Master Shared Customer Resolution & Multi-Company Order Splitting with native stock reservations.
* Central Delivery Fee Order routed to parent company.
* Outbound Inventory Reservation Webhook Engine on sale order confirmation.
* Extended sale order delivery and logistics views.
    """,
    'author': 'LebSouq.com',
    'website': 'https://lebsouq.com',
    'license': 'LGPL-3',
    'depends': [
        'base',
        'sale_management',
        'stock',
        'lebsouq_core',
    ],
    'data': [
        'views/sale_order_views.xml',
    ],
    'application': False,
    'installable': True,
    'auto_install': False,
}
