{
    "name": "sme Reporting",
    "version": "1.0",
    "category": "Reporting",
    "summary": "Generic unified reporting framework for SMEs",
    "depends": [
        "base",
        "account",
        "sale_management",
        "point_of_sale",
        "stock"
    ],
    "data": [
        "security/ir.model.access.csv",
        "views/reporting_views.xml"
    ],
    "installable": True,
    "application": True,
    "license": "LGPL-3"
}
