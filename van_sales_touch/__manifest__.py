# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
{
    "name": "Van Sales Touch",
    "version": "18.0.1.0.0",
    "category": "Sales",
    "summary": "Tablet-optimized interface for field sales.",
    "author": "Custom",
    "license": "LGPL-3",
    "depends": ["sale_management", "stock", "account"],
    "data": [
        "data/paperformat.xml",      
        "views/receipt_report.xml",
        "views/res_partner_views.xml",
        "views/menus.xml",
    ],
    "assets": {
        "web.assets_backend": [
            "van_sales_touch/static/src/**/*",
        ],
    },
    "installable": True,
    "application": True,
}
