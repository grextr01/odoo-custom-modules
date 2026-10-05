# -*- coding: utf-8 -*-
from odoo import models, fields, _
from odoo.exceptions import UserError


class LebSouqStoreRejectWizard(models.TransientModel):
    _name = 'lebsouq.store.reject.wizard'
    _description = 'LebSouq Store Rejection Wizard'

    company_id = fields.Many2one(
        'res.company',
        string='Store Company',
        required=True,
        readonly=True
    )
    store_name = fields.Char(
        string='Store Name',
        related='company_id.name',
        readonly=True
    )
    store_slug = fields.Char(
        string='Store Slug',
        related='company_id.slug',
        readonly=True
    )
    rejection_reason = fields.Text(
        string='Rejection Reason / Feedback',
        required=True,
        help="Detail the reason for rejecting this merchant store profile so the merchant or admin can address it."
    )

    def action_confirm_reject(self):
        self.ensure_one()
        if not self.rejection_reason or not self.rejection_reason.strip():
            raise UserError(_("Please provide a rejection reason."))
        self.company_id.action_reject_lebsouq_store(reason=self.rejection_reason.strip())
        return {'type': 'ir.actions.act_window_close'}
