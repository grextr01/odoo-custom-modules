{
    'name': 'Quick Purchase for Small Business',
    'version': '1.0',
    'category': 'Purchase',
    'summary': 'Single-click Purchase, Receipt, Billing, and Payment automation',
    'depends': ['purchase', 'account', 'stock', 'barcodes', 'point_of_sale'],
    'data': [
        'security/ir.model.access.csv',
        'views/quick_purchase_views.xml',
    ],
    'installable': True,
    'application': True,
}
