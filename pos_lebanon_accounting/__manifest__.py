# -*- coding: utf-8 -*-
{
    'name': 'POS Lebanon Multi-Currency Accounting',
    'version': '18.0.1.0.0',
    'category': 'Point of Sale/Accounting',
    'summary': 'Multi-currency POS journals, dual-pricing and liquidity accounts auto-provisioning for Lebanon (USD/LBP)',
    'description': """
Automatic and manual provisioning for Lebanese dual-currency accounting (USD/LBP) for Point of Sale terminals:
* Configures Base and Counter currency (LBP/USD) on Company and Settings.
* Dual-currency product pricing: price in USD or LBP, with live conversion to list_price and counter_price.
* POS field synchronization: pushes counter_price and pricing_currency_id to POS cart and product screen.
* Auto-provisions dedicated POS Cash (LBP/USD), Whish Money (LBP/USD), and Petty Cash Safe (USD/LBP) journals.
* Automatically creates and binds 5300xx liquidity accounts.
* Registers corresponding POS payment methods linked to the provisioned journals.
* Classifies journals with POS Till and Petty Cash flags.
    """,
    'author': 'Antigravity',
    'depends': [
        'point_of_sale',
        'account',
        'pos_custom_receipt',
    ],
    'data': [
        'views/res_config_settings_views.xml',
        'views/account_journal_views.xml',
        'views/pos_payment_method_views.xml',
        'views/product_template_views.xml',
    ],
    'post_init_hook': 'post_init_hook',
    'installable': True,
    'application': False,
    'license': 'LGPL-3',
}
