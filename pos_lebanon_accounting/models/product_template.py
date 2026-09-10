# -*- coding: utf-8 -*-

from odoo import api, fields, models

class ProductTemplate(models.Model):
    _inherit = 'product.template'

    counter_currency_id = fields.Many2one(
        'res.currency',
        related='company_id.counter_currency_id',
        string='Counter Currency',
        readonly=True,
        help='Company counter currency (e.g., USD if base is LBP or LBP if base is USD).'
    )
    pricing_currency_id = fields.Many2one(
        'res.currency',
        string='Pricing Currency',
        default=lambda self: self.env.company.currency_id,
        help='Choose whether the product was priced by the merchant in Base Currency or Counter Currency.'
    )
    input_price = fields.Float(
        string='Input Price',
        digits='Product Price',
        default=0.0,
        help='Raw price entered by the user in the selected Pricing Currency.'
    )
    counter_price = fields.Float(
        string='Counter Price',
        digits='Product Price',
        compute='_compute_dual_prices',
        inverse='_inverse_counter_price',
        store=True,
        help='Calculated price in the counter currency based on the exchange rate.'
    )
    currency_rate_applied = fields.Float(
        string='Rate Applied',
        digits=(12, 6),
        compute='_compute_dual_prices',
        store=True,
        help='Exchange rate applied at the time of conversion.'
    )

    @api.depends('list_price', 'company_id.counter_currency_rate', 'company_id.counter_currency_id', 'pricing_currency_id', 'input_price')
    def _compute_dual_prices(self):
        if self.env.context.get('skip_dual_price_compute'):
            return
        for product in self.with_context(skip_inverse_counter_price=True):
            company = product.company_id or self.env.company
            rate = company.counter_currency_rate or 89500.0
            counter_curr = company.counter_currency_id
            base_curr = company.currency_id
            product.currency_rate_applied = rate

            if not product.pricing_currency_id:
                product.pricing_currency_id = base_curr

            # Initialize input_price if not set but list_price exists
            if not product.input_price and product.list_price:
                product.input_price = product.list_price

            # Case A: Base is LBP and Counter is USD (Standard Lebanon POS Setup)
            if base_curr.name == 'LBP' and counter_curr and counter_curr.name == 'USD':
                if product.pricing_currency_id == counter_curr:
                    # User prices in USD (e.g. $1.50)
                    product.counter_price = product.input_price
                    expected_list = product.input_price * rate
                    if abs(product.list_price - expected_list) > 0.001:
                        product.list_price = expected_list
                else:
                    # User prices in LBP (e.g. 100,000 LBP)
                    if abs(product.list_price - product.input_price) > 0.001:
                        product.list_price = product.input_price
                    product.counter_price = product.input_price / rate if rate > 0 else 0.0

            # Case B: Base is USD and Counter is LBP
            elif base_curr.name == 'USD' and counter_curr and counter_curr.name == 'LBP':
                if product.pricing_currency_id == counter_curr:
                    # User prices in LBP (e.g. 89,500 LBP)
                    product.counter_price = product.input_price
                    expected_list = product.input_price / rate if rate > 0 else 0.0
                    if abs(product.list_price - expected_list) > 0.001:
                        product.list_price = expected_list
                else:
                    # User prices in USD (e.g. $2.00)
                    if abs(product.list_price - product.input_price) > 0.001:
                        product.list_price = product.input_price
                    product.counter_price = product.input_price * rate

            # Case C: General Fallback
            else:
                if counter_curr and product.pricing_currency_id == counter_curr:
                    product.counter_price = product.input_price
                    expected_list = product.input_price * rate
                    if abs(product.list_price - expected_list) > 0.001:
                        product.list_price = expected_list
                else:
                    if abs(product.list_price - product.input_price) > 0.001:
                        product.list_price = product.input_price
                    product.counter_price = product.input_price / rate if rate > 0 else 0.0

    def _inverse_counter_price(self):
        if self.env.context.get('skip_inverse_counter_price'):
            return
        for product in self.with_context(skip_dual_price_compute=True):
            company = product.company_id or self.env.company
            rate = company.counter_currency_rate or 89500.0
            counter_curr = company.counter_currency_id
            base_curr = company.currency_id

            product.pricing_currency_id = counter_curr
            product.input_price = product.counter_price

            if base_curr.name == 'LBP' and counter_curr and counter_curr.name == 'USD':
                product.list_price = product.counter_price * rate
            elif base_curr.name == 'USD' and counter_curr and counter_curr.name == 'LBP':
                product.list_price = product.counter_price / rate if rate > 0 else 0.0
            else:
                product.list_price = product.counter_price * rate

    @api.onchange('input_price', 'pricing_currency_id')
    def _onchange_input_price(self):
        for product in self:
            company = product.company_id or self.env.company
            rate = company.counter_currency_rate or 89500.0
            counter_curr = company.counter_currency_id
            base_curr = company.currency_id
            product.currency_rate_applied = rate

            if base_curr.name == 'LBP' and counter_curr and counter_curr.name == 'USD':
                if product.pricing_currency_id == counter_curr:
                    product.counter_price = product.input_price
                    product.list_price = product.input_price * rate
                else:
                    product.list_price = product.input_price
                    product.counter_price = product.input_price / rate if rate > 0 else 0.0
            elif base_curr.name == 'USD' and counter_curr and counter_curr.name == 'LBP':
                if product.pricing_currency_id == counter_curr:
                    product.counter_price = product.input_price
                    product.list_price = product.input_price / rate if rate > 0 else 0.0
                else:
                    product.list_price = product.input_price
                    product.counter_price = product.input_price * rate
            else:
                if counter_curr and product.pricing_currency_id == counter_curr:
                    product.counter_price = product.input_price
                    product.list_price = product.input_price * rate
                else:
                    product.list_price = product.input_price
                    product.counter_price = product.input_price / rate if rate > 0 else 0.0

    @api.onchange('list_price')
    def _onchange_list_price(self):
        for product in self:
            company = product.company_id or self.env.company
            rate = company.counter_currency_rate or 89500.0
            counter_curr = company.counter_currency_id
            base_curr = company.currency_id

            if product.pricing_currency_id == base_curr or not product.pricing_currency_id:
                product.input_price = product.list_price
                if base_curr.name == 'LBP' and counter_curr and counter_curr.name == 'USD':
                    product.counter_price = product.list_price / rate if rate > 0 else 0.0
                elif base_curr.name == 'USD' and counter_curr and counter_curr.name == 'LBP':
                    product.counter_price = product.list_price * rate
                else:
                    product.counter_price = product.list_price / rate if rate > 0 else 0.0


class ProductProduct(models.Model):
    _inherit = 'product.product'

    @api.model
    def _load_pos_data_fields(self, config_id):
        fields_list = super()._load_pos_data_fields(config_id)
        if fields_list is not None:
            for fname in ['counter_price', 'pricing_currency_id', 'input_price', 'currency_rate_applied']:
                if fname not in fields_list:
                    fields_list.append(fname)
        return fields_list


class PosSession(models.Model):
    _inherit = 'pos.session'

    def _loader_params_product_product(self):
        params = super()._loader_params_product_product() if hasattr(super(), '_loader_params_product_product') else {'search_params': {'fields': []}}
        if 'search_params' in params and 'fields' in params['search_params']:
            for fname in ['counter_price', 'pricing_currency_id', 'list_price']:
                if fname not in params['search_params']['fields']:
                    params['search_params']['fields'].append(fname)
        return params
