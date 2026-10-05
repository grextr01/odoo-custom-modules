# -*- coding: utf-8 -*-
import logging
import re
import requests
from odoo import models, fields, api, _
from odoo.exceptions import ValidationError, AccessError

_logger = logging.getLogger(__name__)


class ProductCategory(models.Model):
    _inherit = 'product.category'

    slug = fields.Char(
        string='Storefront Slug',
        required=True,
        copy=False,
        index=True,
        help="URL slug matching storefront public.categories.slug (e.g. 'olive-oil-soaps')."
    )

    tone = fields.Char(
        string='Storefront Tone / Styling',
        help="Visual theme/tone descriptor for category cards on Next.js storefront (matches public.categories.tone)."
    )

    profit_margin_percentage = fields.Float(
        string='Profit Margin (%)',
        default=0.0,
        digits=(5, 2),
        help="Markup percentage applied on top of merchant list price for marketplace listing (e.g. 15.0 for 15%)."
    )

    _sql_constraints = [
        ('slug_uniq', 'unique(slug)', 'The category slug must be unique!'),
    ]

    # -------------------------------------------------------------------------
    # Helper Methods
    # -------------------------------------------------------------------------
    def _is_platform_admin(self):
        """Check whether current user is a LebSouq Platform Admin or Superuser."""
        return (
            self.env.is_admin()
            or self.env.su
            or self.env.user.has_group('lebsouq_core.group_lebsouq_platform_admin')
            or self.env.user.has_group('lebsouq_core.group_lebsouq_admin')
            or self.env.user.has_group('base.group_system')
        )

    def _auto_init(self):
        cr = self.env.cr
        cr.execute("""
            SELECT column_name 
            FROM information_schema.columns 
            WHERE table_name = 'product_category' AND column_name = 'slug';
        """)
        if not cr.fetchone():
            cr.execute("ALTER TABLE product_category ADD COLUMN slug VARCHAR;")
            cr.execute("""
                UPDATE product_category 
                SET slug = LOWER(TRIM(BOTH '-' FROM REGEXP_REPLACE(name, '[^a-zA-Z0-9]+', '-', 'g')))
                WHERE slug IS NULL OR slug = '';
            """)
        return super()._auto_init()

    def _check_merchant_category_restriction(self):
        """Ensure store admins/merchants cannot create, write, or unlink categories."""
        if not self._is_platform_admin():
            raise AccessError(_(
                "Only LebSouq Platform Administrators can create, modify, or delete categories. "
                "Store administrators can only select existing categories for items."
            ))

    @staticmethod
    def _generate_slug(name):
        """Generate a URL-friendly slug from name."""
        if not name:
            return 'category'
        slug = str(name).strip().lower()
        slug = re.sub(r'[^a-z0-9]+', '-', slug)
        return slug.strip('-') or 'category'

    # -------------------------------------------------------------------------
    # Constraints
    # -------------------------------------------------------------------------
    @api.constrains('slug')
    def _check_slug_format(self):
        slug_regex = re.compile(r'^[a-z0-9]+(?:-[a-z0-9]+)*$')
        for record in self:
            if record.slug and not slug_regex.match(record.slug):
                raise ValidationError(_(
                    "Category slug '%s' is invalid. Slugs must contain only lowercase letters, "
                    "numbers, and hyphens (e.g. 'olive-oil-soaps')."
                ) % record.slug)

    @api.constrains('profit_margin_percentage')
    def _check_profit_margin(self):
        for record in self:
            if record.profit_margin_percentage < 0.0:
                raise ValidationError(_("Profit margin percentage cannot be negative."))

    # -------------------------------------------------------------------------
    # ORM Overrides
    # -------------------------------------------------------------------------
    @api.model_create_multi
    def create(self, vals_list):
        self._check_merchant_category_restriction()
        for vals in vals_list:
            raw_slug = vals.get('slug') or vals.get('name') or 'category'
            base_slug = self._generate_slug(raw_slug)
            slug = base_slug
            counter = 1
            while self.search_count([('slug', '=', slug)]):
                slug = f"{base_slug}-{counter}"
                counter += 1
            vals['slug'] = slug

        records = super().create(vals_list)
        for record in records:
            record._dispatch_category_sync_webhook('created')
        return records

    def write(self, vals):
        self._check_merchant_category_restriction()
        if 'slug' in vals and vals['slug']:
            vals['slug'] = self._generate_slug(vals['slug'])

        margin_changed = 'profit_margin_percentage' in vals
        res = super().write(vals)

        # Recompute marketplace price on products if margin changed
        if margin_changed:
            products = self.env['product.template'].sudo().search([('categ_id', 'in', self.ids)])
            if products:
                products._compute_lebsouq_marketplace_price()

        for record in self:
            record._dispatch_category_sync_webhook('updated')
        return res

    def unlink(self):
        self._check_merchant_category_restriction()
        for record in self:
            record._dispatch_category_sync_webhook('deleted')
        return super().unlink()

    # -------------------------------------------------------------------------
    # Outbound Webhook Sync
    # -------------------------------------------------------------------------
    def _dispatch_category_sync_webhook(self, action):
        """Dispatch category synchronization event to Next.js storefront."""
        self.ensure_one()
        webhook_url = self.env['ir.config_parameter'].sudo().get_param('lebsouq.storefront_webhook_url')
        webhook_secret = self.env['ir.config_parameter'].sudo().get_param('lebsouq.storefront_webhook_secret')

        if not webhook_url:
            _logger.info("LebSouq Category Webhook: URL not configured. Skipping dispatch.")
            return

        payload = {
            'event': 'public.categories.sync',
            'action': action,
            'timestamp': fields.Datetime.now().isoformat(),
            'category': {
                'id': self.id,
                'name': self.name,
                'slug': self.slug,
                'parent_id': self.parent_id.id if self.parent_id else None,
                'tone': self.tone or '',
                'profit_margin_percentage': self.profit_margin_percentage,
            }
        }
        headers = {
            'Content-Type': 'application/json',
            'X-LebSouq-Webhook-Secret': webhook_secret or '',
        }
        try:
            resp = requests.post(webhook_url, json=payload, headers=headers, timeout=5)
            _logger.info(
                "LebSouq Category Webhook: Dispatched '%s' for category '%s' (HTTP %s)",
                action, self.name, resp.status_code
            )
        except Exception as exc:
            _logger.warning(
                "LebSouq Category Webhook: Failed to reach endpoint '%s' for category '%s': %s",
                webhook_url, self.name, exc
            )
