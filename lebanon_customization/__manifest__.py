# -*- coding: utf-8 -*-
{
    'name': 'Lebanon POS Customization',
    'version': '1.0',
    'category': 'Sales/Point of Sale',
    'summary': 'Tailor your POS for Lebanon: Dynamic USD/LBP exchange rate, secondary LBP total on-screen & receipts, automated barcode scanner selection, custom styling, and branding controls.',
    'description': """
This module provides localized Lebanon POS customization for Odoo 18:
* Display LBP dynamic dual totals on-screen inside the POS cart summary.
* Select beautiful receipt layouts (Classic, Modern Premium, Elegant Boutique, Monospace Carbon).
* Set dynamic primary theme colors matching your branding.
* Upload a dedicated receipt logo separate from the company logo.
* Control the visibility of Cashier, Customer, Discount Breakdown, Tax details.
* Print standard reference barcodes dynamically at the bottom of the printed ticket.
* Fully automated barcode scanner search auto-selection and cart insertion.
    """,
    'author': 'Antigravity',
    'depends': ['point_of_sale'],
    'data': [
        'views/pos_config_views.xml',
        'views/res_config_settings_views.xml',
    ],
    'installable': False,
    'assets': {
        'point_of_sale._assets_pos': [
            'lebanon_customization/static/src/**/*',
        ],
    },
    'license': 'LGPL-3',
}
