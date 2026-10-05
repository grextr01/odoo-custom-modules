{
    'name': 'Quick Purchase for Small Business',
    'version': '1.0',
    'category': 'Purchase',
    'summary': 'Single-click Purchase, Receipt, Billing, Payment automation, and Cash Transfers',
    'depends': ['purchase', 'account', 'stock', 'barcodes', 'point_of_sale', 'pos_custom_receipt', 'pos_lebanon_accounting'],
    'data': [
        'security/ir.model.access.csv',
        'views/quick_purchase_views.xml',
        'views/quick_cash_transfer_views.xml',
        'views/quick_expense_views.xml',
        'views/currency_rate_views.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'quick_purchase/static/src/js/quick_purchase_fields.js',
        ],
    },
    'installable': True,
    'application': True,
    'license': 'LGPL-3',
}
