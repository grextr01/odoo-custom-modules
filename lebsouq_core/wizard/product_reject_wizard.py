# -*- coding: utf-8 -*-
from odoo import models, fields, _
from odoo.exceptions import UserError


class LebSouqProductRejectWizard(models.TransientModel):
    _name = 'lebsouq.product.reject.wizard'
    _description = 'LebSouq Product Rejection Wizard'

    product_tmpl_id = fields.Many2one(
        'product.template',
        string='Product Template',
        required=True,
        readonly=True
    )
    product_name = fields.Char(
        string='Product Name',
        related='product_tmpl_id.name',
        readonly=True
    )
    product_sku = fields.Char(
        string='SKU',
        related='product_tmpl_id.default_code',
        readonly=True
    )
    rejection_reason = fields.Text(
        string='Rejection Reason / Feedback',
        required=True,
        help="Detail the reason for rejecting this product listing so the merchant can fix it."
    )

    def action_confirm_reject(self):
        self.ensure_one()
        if not self.rejection_reason or not self.rejection_reason.strip():
            raise UserError(_("Please provide a rejection reason."))
        self.product_tmpl_id.action_reject_lebsouq_listing(reason=self.rejection_reason.strip())
        return {'type': 'ir.actions.act_window_close'}
