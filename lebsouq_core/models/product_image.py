# -*- coding: utf-8 -*-
from odoo import models, fields, api, _

class LebsouqProductImage(models.Model):
    _name = 'lebsouq.product.image'
    _description = 'LebSouq Storefront Product Gallery Image'
    _order = 'sort_order asc, id asc'

    storefront_image_id = fields.Integer(
        string='Storefront Image ID',
        readonly=True,
        index=True,
        copy=False,
        help="Matching public.product_images.id on Next.js storefront"
    )

    product_tmpl_id = fields.Many2one(
        'product.template',
        string='Product',
        required=True,
        ondelete='cascade',
        index=True,
        help="Parent product template (public.product_images.product_id)"
    )

    product_variant_id = fields.Many2one(
        'product.product',
        string='Variant',
        ondelete='set null',
        domain="[('product_tmpl_id', '=', product_tmpl_id)]",
        help="Specific product variant (public.product_images.variant_id)"
    )

    image = fields.Binary(
        string='Image File',
        attachment=True,
        required=True,
        help="Image binary uploaded to Odoo server"
    )

    image_url = fields.Char(
        string='Image URL',
        compute='_compute_image_url',
        store=True,
        readonly=False,
        help="Public CDN or server URL for the image (public.product_images.image_url)"
    )

    alt_text = fields.Char(
        string='Alt Text',
        help="Image description for SEO and accessibility (public.product_images.alt_text)"
    )

    sort_order = fields.Integer(
        string='Sort Order',
        default=10,
        help="Display sequence in storefront image gallery (public.product_images.sort_order)"
    )

    created_at = fields.Datetime(
        string='Created At',
        default=fields.Datetime.now,
        readonly=True,
        help="Creation timestamp (public.product_images.created_at)"
    )

    @api.depends('image', 'product_tmpl_id')
    def _compute_image_url(self):
        base_url = self.env['ir.config_parameter'].sudo().get_param('web.base.url', '')
        for rec in self:
            if not rec.image_url and rec.id and rec.image:
                rec.image_url = f"{base_url}/web/image/lebsouq.product.image/{rec.id}/image"
