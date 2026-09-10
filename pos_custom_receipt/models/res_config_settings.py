# -*- coding: utf-8 -*-

from odoo import models, fields

class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    pos_receipt_theme = fields.Selection(
        related='pos_config_id.receipt_theme',
        readonly=False,
        string='POS Receipt Theme'
    )
    pos_receipt_primary_color = fields.Char(
        related='pos_config_id.receipt_primary_color',
        readonly=False,
        string='POS Receipt Accent Color'
    )
    pos_custom_receipt_logo = fields.Binary(
        related='pos_config_id.custom_receipt_logo',
        readonly=False,
        string='POS Custom Receipt Logo'
    )
    pos_show_cashier_name = fields.Boolean(
        related='pos_config_id.show_cashier_name',
        readonly=False,
        string='POS Show Cashier Name'
    )
    pos_show_customer_name = fields.Boolean(
        related='pos_config_id.show_customer_name',
        readonly=False,
        string='POS Show Customer Name'
    )
    pos_show_discount_details = fields.Boolean(
        related='pos_config_id.show_discount_details',
        readonly=False,
        string='POS Show Discount Details'
    )
    pos_show_barcode = fields.Boolean(
        related='pos_config_id.show_barcode',
        readonly=False,
        string='POS Show Receipt Barcode'
    )
    pos_show_tax_details = fields.Boolean(
        related='pos_config_id.show_tax_details',
        readonly=False,
        string='POS Show Tax Breakdown'
    )
    pos_show_lbp_dual_currency = fields.Boolean(
        related='pos_config_id.show_lbp_dual_currency',
        readonly=False,
        string='POS Show Counter Currency Value'
    )
    pos_counter_currency_id = fields.Many2one(
        related='pos_config_id.counter_currency_id',
        readonly=False,
        string='POS Counter Currency'
    )
    pos_payment_tolerance = fields.Float(
        related='pos_config_id.payment_tolerance',
        readonly=False,
        string='POS Payment Tolerance'
    )
