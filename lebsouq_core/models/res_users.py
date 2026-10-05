# -*- coding: utf-8 -*-
import logging
from odoo import api, fields, models

_logger = logging.getLogger(__name__)


class ResUsers(models.Model):
    _inherit = 'res.users'

    must_change_password = fields.Boolean(
        string="Force Password Change",
        default=False,
        copy=False,
        help="If enabled, the user must set a new password on their next login before accessing the backend."
    )

    def _mfa_url(self):
        """Intercept login flow if user is flagged for mandatory password change."""
        self.ensure_one()
        if self.must_change_password:
            return '/web/force_password_change'
        return super()._mfa_url()
