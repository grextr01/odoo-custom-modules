{
    'name': 'Temp Fix Account Unlocker',
    'version': '18.0.1.0.0',
    'category': 'Accounting/Technical',
    'summary': 'Unlock account_id editing on posted journal items and provide force account update wizard',
    'depends': ['account', 'point_of_sale'],
    'data': [
        'security/ir.model.access.csv',
        'wizard/account_reclassify_wizard_views.xml',
        'views/account_move_line_views.xml',
    ],
    'installable': True,
    'auto_install': False,
    'license': 'LGPL-3',
}
