# -*- coding: utf-8 -*-

from odoo import models, fields, api, _
from odoo.exceptions import ValidationError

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
    counter_currency_rate = fields.Float(
        string='Counter Currency Rate',
        compute='_compute_counter_currency_rate',
        readonly=True
    )

    def _compute_counter_currency_rate(self):
        for config in self:
            company = config.company_id
            counter = config.counter_currency_id or company.counter_currency_id
            if counter and company:
                rate = self.env['res.currency']._get_conversion_rate(
                    from_currency=counter,
                    to_currency=company.currency_id,
                    company=company,
                    date=fields.Date.context_today(config)
                )
                config.counter_currency_rate = rate or 89500.0
            else:
                config.counter_currency_rate = getattr(company, 'counter_currency_rate', 89500.0) or 89500.0

    payment_tolerance = fields.Float(string='Payment Tolerance', default=0.0, help='Maximum allowed unpaid difference to validate the payment.')

    @api.constrains('payment_method_ids', 'counter_currency_id')
    def _check_currencies(self):
        for config in self:
            if config.use_pricelist and config.pricelist_id and config.pricelist_id not in config.available_pricelist_ids:
                raise ValidationError(_("The default pricelist must be included in the available pricelists."))

            counter_curr = config.counter_currency_id or config.company_id.counter_currency_id
            allowed_currencies = config.currency_id | (counter_curr or self.env['res.currency'])

            for pm in config.payment_method_ids:
                if pm.journal_id and pm.journal_id.currency_id and pm.journal_id.currency_id not in allowed_currencies:
                    raise ValidationError(_(
                        "Payment method %s has currency %s, which is neither the base currency (%s) nor the counter currency (%s).",
                        pm.name, pm.journal_id.currency_id.name, config.currency_id.name, counter_curr.name if counter_curr else "None"
                    ))

            if config.use_pricelist and any(config.available_pricelist_ids.mapped(lambda pricelist: pricelist.currency_id not in allowed_currencies)):
                raise ValidationError(_("All available pricelists must be in the same currency as the company or the counter currency."))
            if config.invoice_journal_id.currency_id and config.invoice_journal_id.currency_id not in allowed_currencies:
                raise ValidationError(_("The invoice journal must be in the same currency as the Sales Journal or the company currency if that is not set."))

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
            'counter_currency_rate',
            'payment_tolerance',
        ]
        return list(set(fields))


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
