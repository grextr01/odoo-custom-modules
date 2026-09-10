# -*- coding: utf-8 -*-
{
    'name': 'POS Custom Receipt Designer',
    'version': '1.0',
    'category': 'Sales/Point of Sale',
    'summary': 'Completely customize and style your POS receipts with elegant themes, custom logos, dynamic primary accent colors, and modular content toggles.',
    'description': """
This module allows complete customization of Odoo 18 OWL-based Point of Sale receipts.
* Select beautiful receipt layouts (Classic, Modern Premium, Elegant Boutique, Monospace Carbon).
* Set dynamic primary theme colors matching your branding.
* Upload a dedicated receipt logo separate from the company logo.
* Control the visibility of Cashier, Customer, Discount Breakdown, Tax details.
* Print standard reference barcodes dynamically at the bottom.
    """,
    'author': 'Antigravity',
    'depends': ['point_of_sale'],
    'data': [
        'security/ir.model.access.csv',
        'views/pos_config_views.xml',
        'views/res_config_settings_views.xml',
        'views/pos_payment_views.xml',
        'views/account_payment_register_views.xml',
        'views/pos_session_views.xml',
    ],
    'installable': True,
    'assets': {
        'point_of_sale._assets_pos': [
            'pos_custom_receipt/static/src/**/*',
        ],
    },
    'license': 'LGPL-3',
}
