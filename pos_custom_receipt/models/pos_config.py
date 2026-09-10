# -*- coding: utf-8 -*-

from odoo import models, fields, api

class PosConfig(models.Model):
    _inherit = 'pos.config'

    receipt_theme = fields.Selection([
        ('classic', 'Classic default'),
        ('modern', 'Modern Premium'),
        ('elegant', 'Elegant Boutique'),
        ('carbon', 'Monospace Carbon'),
    ], string='Receipt Style Theme', default='classic', help='Choose the visual theme style for your printed tickets.')

    receipt_primary_color = fields.Char(string='Receipt Accent Color', default='#10b981', help='Accent color for receipts (hex code e.g. #10b981 or name).')
    
    custom_receipt_logo = fields.Binary(string='Custom Receipt Logo', help='Dedicated ticket logo (highly recommended to upload a square styled grayscale or dark logo).')

    show_cashier_name = fields.Boolean(string='Show Cashier Name', default=True, help='Print cashier/responsible name on the receipt.')
    show_customer_name = fields.Boolean(string='Show Customer Name', default=True, help='Print customer name on the receipt if a customer is selected.')
    show_discount_details = fields.Boolean(string='Show Discount Details', default=True, help='Print discount calculations explicitly below items.')
    show_barcode = fields.Boolean(string='Show Receipt Reference Barcode', default=False, help='Print a standard reference barcode of the order at the bottom.')
    show_tax_details = fields.Boolean(string='Show Tax Breakdown', default=True, help='Print breakdown of tax groups before payment lines.')
    show_lbp_dual_currency = fields.Boolean(string='Show Counter Currency Value', default=True, help='Display totals converted to the counter currency along with the rate.')

    counter_currency_id = fields.Many2one('res.currency', string='Counter Currency', help='Select a secondary currency to display dual pricing and enable dual-currency checkout.')

    payment_tolerance = fields.Float(string='Payment Tolerance', default=0.0, help='Maximum allowed unpaid difference to validate the payment.')

    @api.model
    def _load_pos_data_fields(self, config_id):
        fields = super()._load_pos_data_fields(config_id)
        if not fields:
            fields = list(self._fields.keys())
        fields += [
            'receipt_theme',
            'receipt_primary_color',
            'custom_receipt_logo',
            'show_cashier_name',
            'show_customer_name',
            'show_discount_details',
            'show_barcode',
            'show_tax_details',
            'show_lbp_dual_currency',
            'counter_currency_id',
            'payment_tolerance',
        ]
        return fields


class ResCurrency(models.Model):
    _inherit = 'res.currency'

    @api.model
    def _load_pos_data_domain(self, data):
        domain = super()._load_pos_data_domain(data)
        # Find all counter currencies used in POS configs and ensure they are loaded into the POS frontend
        configs = self.env['pos.config'].search([])
        counter_currency_ids = configs.mapped('counter_currency_id').ids
        if counter_currency_ids:
            if len(domain) == 1 and domain[0][0] == 'id':
                op = domain[0][1]
                val = domain[0][2]
                if op == 'in':
                    new_val = list(val)
                    for cid in counter_currency_ids:
                        if cid not in new_val:
                            new_val.append(cid)
                    return [('id', 'in', new_val)]
                elif op == '=':
                    new_val = [val]
                    for cid in counter_currency_ids:
                        if cid not in new_val:
                            new_val.append(cid)
                    return [('id', 'in', new_val)]
        return domain
