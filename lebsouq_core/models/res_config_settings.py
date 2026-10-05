# -*- coding: utf-8 -*-
from odoo import models, fields


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    lebsouq_storefront_webhook_url = fields.Char(
        string='Storefront Webhook URL',
        config_parameter='lebsouq.storefront_webhook_url',
        help="Endpoint of the Next.js storefront (e.g. https://lebsouq.com/api/webhooks/stores) for public.stores synchronization."
    )
    lebsouq_storefront_webhook_secret = fields.Char(
        string='Storefront Webhook Secret',
        config_parameter='lebsouq.storefront_webhook_secret',
        help="Secret key used to sign or authenticate outbound webhook payloads to the Next.js storefront."
    )
    lebsouq_master_company_id = fields.Many2one(
        'res.company',
        string='Master Parent Company',
        config_parameter='lebsouq.master_company_id',
        domain="[('parent_id', '=', False)]",
        help="The master parent entity (e.g. LebSouq SAL) from which merchant stores inherit Chart of Accounts and governance."
    )
