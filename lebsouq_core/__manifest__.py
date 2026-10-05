# -*- coding: utf-8 -*-
{
    'name': 'LebSouq Core - Multi-Store Platform',
    'version': '18.0.1.0.0',
    'category': 'LebSouq Multi-Store',
    'summary': 'Foundational multi-tenancy, merchant onboarding wizard, and Next.js storefront sync for LebSouq.com',
    'description': """
LebSouq Core Marketplace Platform
=================================
Foundational architecture for LebSouq.com marketplace:
* Multi-tenancy architecture with LebSouq SAL as the master parent company.
* Shared Chart of Accounts (COA) template applied across merchant companies.
* Strict merchant isolation via ir.rules on Products, Sales Orders, and Stock Pickings.
* Accounting security: merchant users are strictly prevented from creating, modifying, or deleting Chart of Accounts, taxes, or fiscal positions.
* Automated Merchant Onboarding Wizard (lebsouq.merchant.onboard.wizard):
    - Multi-company store creation (res.company).
    - Auto-applies master chart template via account.chart.template.
    - Provisions dedicated warehouse with short code.
    - Provisions dedicated store manager user with restricted merchant permissions.
    - Dispatches outbound webhook synchronization payload to Next.js storefront.
    """,
    'author': 'LebSouq Engineering',
    'website': 'https://lebsouq.com',
    'license': 'LGPL-3',
    'depends': [
        'base',
        'base_setup',
        'account',
        'sale_management',
        'stock',
    ],
    'data': [
        'security/security.xml',
        'security/ir.model.access.csv',
        'data/ir_config_parameter.xml',
        'data/ir_config_parameter_data.xml',
        'data/lebsouq_data.xml',
        'views/res_company_views.xml',
        'views/res_config_settings_views.xml',
        'views/res_users_views.xml',
        'wizard/product_reject_wizard_view.xml',
        'wizard/store_reject_wizard_view.xml',
        'views/product_category_views.xml',
        'views/product_template_views.xml',
        'views/merchant_order_views.xml',
        'views/merchant_onboard_wizard_views.xml',
        'views/store_product_views.xml',
        'views/lebsouq_menus.xml',
        'views/auth_templates.xml',
    ],
    'installable': True,
    'application': True,
}
