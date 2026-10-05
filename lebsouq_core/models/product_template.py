# -*- coding: utf-8 -*-
import json
import logging
import re
import requests
from odoo import models, fields, api, _
from odoo.exceptions import UserError, ValidationError

_logger = logging.getLogger(__name__)

COMMERCIAL_FIELDS = {
    'name', 'list_price', 'categ_id', 'slug', 'description', 
    'description_sale', 'image_1920', 'compare_at_price',
    'attribute_line_ids'
}


class ProductTemplate(models.Model):
    _inherit = 'product.template'

    company_id = fields.Many2one(
        'res.company',
        'Company',
        default=lambda self: self.env.company,
        index=True,
        help="The company this product strictly belongs to. Merchant managers are isolated to their store company."
    )

    @api.model
    def _register_hook(self):
        super()._register_hook()
        try:
            rule = self.env.ref('product.product_comp_rule', raise_if_not_found=False)
            if rule:
                desired_domain = "['|', ('company_id', '=', False), (1, '=', 1) if user.has_group('lebsouq_core.group_lebsouq_admin') or user.has_group('base.group_system') else ('company_id', 'parent_of', company_ids)]"
                if rule.domain_force != desired_domain:
                    rule.sudo().write({'domain_force': desired_domain})
        except Exception as exc:
            _logger.warning("Could not adjust product multi-company rule for LebSouq admin: %s", exc)

    storefront_product_id = fields.Integer(
        string='Storefront Product ID',
        readonly=True,
        index=True,
        copy=False,
        help="Matching public.products.id on Next.js storefront"
    )

    slug = fields.Char(
        string='Storefront Slug',
        required=True,
        copy=False,
        index=True,
        help="URL-friendly slug matching public.products.slug (e.g. 'extra-virgin-olive-oil-1l')."
    )

    primary_image_url = fields.Char(
        string='Primary Image URL',
        compute='_compute_primary_image_url',
        store=True,
        readonly=False,
        help="Direct URL to product primary image matching public.products.primary_image_url"
    )

    is_active = fields.Boolean(
        string='Active on Storefront',
        default=True,
        help="Storefront visibility toggle matching public.products.is_active"
    )

    last_synced_at = fields.Datetime(
        string='Last Synced At',
        readonly=True,
        help="Timestamp when product was last synchronized with Next.js storefront"
    )

    compare_at_price = fields.Monetary(
        string='Compare At Price',
        currency_field='currency_id',
        default=0.0,
        help="Strike-through / original retail price before discount for storefront merchandising"
    )

    gallery_image_ids = fields.One2many(
        'lebsouq.product.image',
        'product_tmpl_id',
        string='Gallery Images',
        help="Additional product gallery images matching public.product_images"
    )

    default_code = fields.Char(
        string='Internal Reference',
        compute='_compute_default_code',
        inverse='_set_default_code',
        store=True,
        readonly=True,
        help="Auto-generated unique SKU strictly immutable once assigned."
    )

    is_lebsouq_visible = fields.Boolean(
        string='Visible on LebSouq.com',
        default=True,
        index=True,
        help="Merchant toggle requesting listing of this product on LebSouq.com marketplace."
    )

    lebsouq_moderation_state = fields.Selection([
        ('draft', 'Draft / Internal'),
        ('pending_approval', 'Pending Approval'),
        ('approved', 'Approved'),
        ('rejected', 'Rejected'),
    ], string='LebSouq Moderation Status', default='pending_approval', index=True, tracking=True,
       help="Administrative lifecycle state for LebSouq.com marketplace listing.")

    rejection_reason = fields.Text(
        string='Rejection Feedback',
        readonly=True,
        help="Feedback or compliance reasons provided by LebSouq administrators when rejected."
    )

    category_profit_margin = fields.Float(
        string='Category Margin (%)',
        related='categ_id.profit_margin_percentage',
        readonly=True,
        store=True,
        help="Markup percentage inherited from the assigned category."
    )

    lebsouq_marketplace_price = fields.Monetary(
        string='Marketplace Price',
        compute='_compute_lebsouq_marketplace_price',
        store=True,
        currency_field='currency_id',
        help="Retail customer price on LebSouq.com: merchant original price + category profit margin."
    )

    quick_qty = fields.Float(
        string='Stock on Hand',
        compute='_compute_quick_qty',
        inverse='_inverse_quick_qty',
        help="Directly view and adjust available stock quantity without navigating to inventory adjustments."
    )

    # -------------------------------------------------------------------------
    # Auto-init & Helper Methods
    # -------------------------------------------------------------------------
    def _auto_init(self):
        cr = self.env.cr
        cr.execute("""
            SELECT column_name 
            FROM information_schema.columns 
            WHERE table_name = 'product_template' AND column_name = 'slug';
        """)
        if not cr.fetchone():
            cr.execute("ALTER TABLE product_template ADD COLUMN slug VARCHAR;")
            cr.execute("""
                UPDATE product_template 
                SET slug = LOWER(TRIM(BOTH '-' FROM REGEXP_REPLACE(name->>'en_US', '[^a-zA-Z0-9]+', '-', 'g'))) || '-' || id
                WHERE slug IS NULL OR slug = '';
            """)
        return super()._auto_init()

    @api.model
    def _generate_slug(self, name, current_id=None):
        """Auto-generate a URL-friendly item slug from name by:
        1. Lowercasing the whole name
        2. Replacing spaces with '-'
        3. If the slug exists in the db, add -{number of the slug} (e.g. -1, -2, -3...).
        """
        if not name:
            base_slug = 'item'
        else:
            cleaned = re.sub(r'[^a-zA-Z0-9\s-]', '', str(name)).strip().lower()
            base_slug = re.sub(r'[-\s]+', '-', cleaned).strip('-') or 'item'

        domain = [('slug', '=', base_slug)]
        if current_id:
            domain.append(('id', '!=', current_id))

        if not self.sudo().search_count(domain):
            return base_slug

        counter = 1
        while True:
            candidate = f"{base_slug}-{counter}"
            domain = [('slug', '=', candidate)]
            if current_id:
                domain.append(('id', '!=', current_id))
            if not self.sudo().search_count(domain):
                return candidate
            counter += 1

    @api.onchange('name')
    def _onchange_name_generate_slug(self):
        if self.name and not self.slug:
            self.slug = self._generate_slug(self.name, current_id=self._origin.id if self._origin else None)

    @api.onchange('slug')
    def _onchange_slug(self):
        if self.slug:
            cleaned = re.sub(r'[^a-zA-Z0-9\s-]', '', str(self.slug)).strip().lower()
            self.slug = re.sub(r'[-\s]+', '-', cleaned).strip('-')

    @api.constrains('slug')
    def _check_slug_format(self):
        slug_regex = re.compile(r'^[a-z0-9]+(?:-[a-z0-9]+)*$')
        for record in self:
            if record.slug and not slug_regex.match(record.slug):
                raise ValidationError(_(
                    "Product slug '%s' is invalid. Slugs must contain only lowercase letters, "
                    "numbers, and hyphens (e.g. 'extra-virgin-olive-oil-1l')."
                ) % record.slug)

    @api.depends('image_1920')
    def _compute_primary_image_url(self):
        base_url = self.env['ir.config_parameter'].sudo().get_param('web.base.url', '')
        for rec in self:
            if not rec.primary_image_url and rec.image_1920:
                rec.primary_image_url = f"{base_url}/web/image/product.template/{rec.id}/image_1920"

    @api.depends('list_price', 'categ_id.profit_margin_percentage')
    def _compute_lebsouq_marketplace_price(self):
        for product in self:
            margin = product.categ_id.profit_margin_percentage if product.categ_id else 0.0
            product.lebsouq_marketplace_price = round(product.list_price * (1.0 + (margin / 100.0)), 2)

    @api.depends('qty_available')
    def _compute_quick_qty(self):
        for record in self:
            record.quick_qty = record.qty_available

    def _inverse_quick_qty(self):
        for record in self:
            if not record.id or not record.is_storable:
                continue
            warehouse = self.env['stock.warehouse'].sudo().search([
                ('company_id', '=', record.company_id.id)
            ], limit=1)
            if not warehouse:
                wh_code = (re.sub(r'[^A-Za-z0-9]', '', record.company_id.name or 'WH')[:5]).upper()
                warehouse = self.env['stock.warehouse'].sudo().create({
                    'name': f"{record.company_id.name} Warehouse",
                    'code': wh_code,
                    'company_id': record.company_id.id,
                })
            if not warehouse or not warehouse.lot_stock_id:
                continue
            location = warehouse.lot_stock_id
            variant = record.product_variant_id or record.product_variant_ids[:1]
            if not variant:
                continue
            current_qty = record.qty_available
            diff = record.quick_qty - current_qty
            if diff:
                self.env['stock.quant'].sudo()._update_available_quantity(variant, location, diff)
                self.env.invalidate_all()

    # -------------------------------------------------------------------------
    # SKU Helper Methods
    # -------------------------------------------------------------------------
    def _get_store_code(self, company):
        """Resolve store prefix for SKU generation from primary warehouse, short_code, or company name."""
        if not company:
            company = self.env.company
        company = company.sudo()

        # 1. Primary warehouse code
        warehouse = self.env['stock.warehouse'].sudo().search(
            [('company_id', '=', company.id)], order='id asc', limit=1
        )
        if warehouse and warehouse.code:
            clean_wh = re.sub(r'[^A-Za-z0-9]', '', warehouse.code)
            if clean_wh:
                return clean_wh[:5].upper()

        # 2. Company short_code
        if hasattr(company, 'short_code') and company.short_code:
            clean_sc = re.sub(r'[^A-Za-z0-9]', '', company.short_code)
            if clean_sc:
                return clean_sc[:5].upper()

        # 3. Company name prefix fallback
        clean_name = re.sub(r'[^A-Za-z0-9]', '', company.name or 'STORE')
        return (clean_name[:5] or 'STORE').upper()

    def _get_or_create_sku_sequence(self, company, store_code):
        """Retrieve or create an ir.sequence scoped per store company (lebsouq.sku.{STORE_CODE})."""
        company = company.sudo()
        seq_code = f"lebsouq.sku.{store_code}"
        sequence = self.env['ir.sequence'].sudo().search([
            ('code', '=', seq_code),
            ('company_id', 'in', [company.id, False]),
        ], limit=1)
        if not sequence:
            sequence = self.env['ir.sequence'].sudo().create({
                'name': f"LebSouq SKU Sequence - {store_code}",
                'code': seq_code,
                'prefix': f"{store_code}-",
                'padding': 5,
                'company_id': company.id,
                'number_next': 1,
                'number_increment': 1,
            })
        return sequence

    def _generate_next_sku(self, company):
        """Generate next formatted SKU: {STORE_CODE}-{00000}."""
        company = company.sudo()
        store_code = self._get_store_code(company)
        sequence = self._get_or_create_sku_sequence(company, store_code)
        return sequence.next_by_id()

    # -------------------------------------------------------------------------
    # ORM Overrides: create & write
    # -------------------------------------------------------------------------
    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            # 1. Ensure company_id for merchant managers
            if not vals.get('company_id') and self.env.user.has_group('lebsouq_core.group_lebsouq_merchant_manager'):
                vals['company_id'] = self.env.company.id

            company_id = vals.get('company_id') or self.env.company.id
            company = self.env['res.company'].sudo().browse(company_id)

            # 2. Automated SKU assignment
            is_merchant = (
                self.env.user.has_group('lebsouq_core.group_lebsouq_merchant_manager')
                and not self._is_platform_admin()
            )
            if not vals.get('default_code') or is_merchant:
                vals['default_code'] = self._generate_next_sku(company)

            # 3. Slug auto-generation & uniqueness across the database
            if not vals.get('slug'):
                vals['slug'] = self._generate_slug(vals.get('name') or 'item')
            else:
                vals['slug'] = self._generate_slug(vals['slug'])

            # 4. Initial Moderation & Visibility Gate
            if is_merchant and vals.get('lebsouq_moderation_state') in ('approved', 'rejected'):
                raise UserError(_("Only LebSouq Platform Administrators can approve or reject marketplace products."))
            if vals.get('is_lebsouq_visible', True):
                vals['lebsouq_moderation_state'] = 'pending_approval'
            else:
                if 'lebsouq_moderation_state' not in vals:
                    vals['lebsouq_moderation_state'] = 'draft'

        return super().create(vals_list)

    def write(self, vals):
        # 1. Strict Immutability of SKU (default_code)
        if 'default_code' in vals:
            for product in self:
                if product.default_code and vals['default_code'] != product.default_code:
                    raise UserError(_(
                        "Product SKU '%s' is strictly immutable and cannot be altered once assigned."
                    ) % product.default_code)

        # 2. Slug formatting & uniqueness
        if 'slug' in vals:
            if vals['slug']:
                for product in self:
                    vals['slug'] = self._generate_slug(vals['slug'], current_id=product.id)
            elif 'name' in vals and vals['name']:
                for product in self:
                    vals['slug'] = self._generate_slug(vals['name'], current_id=product.id)
        elif 'name' in vals and vals['name']:
            for product in self:
                if not product.slug:
                    vals['slug'] = self._generate_slug(vals['name'], current_id=product.id)

        # 3. Storefront Visibility Toggle Rules
        if 'is_lebsouq_visible' in vals and 'lebsouq_moderation_state' not in vals:
            if not vals['is_lebsouq_visible']:
                vals['lebsouq_moderation_state'] = 'draft'
            else:
                for product in self:
                    if not product.is_lebsouq_visible:
                        vals['lebsouq_moderation_state'] = 'pending_approval'
                        break

        # 4. Moderation State Protection & Commercial Edit Invalidation by Merchants
        is_merchant = (
            self.env.user.has_group('lebsouq_core.group_lebsouq_merchant_manager')
            and not self._is_platform_admin()
        )
        if is_merchant and vals.get('lebsouq_moderation_state') in ('approved', 'rejected'):
            raise UserError(_("Only LebSouq Platform Administrators can approve or reject marketplace products."))

        if is_merchant and any(f in vals for f in COMMERCIAL_FIELDS):
            approved_products = self.filtered(lambda p: p.lebsouq_moderation_state == 'approved')
            other_products = self - approved_products
            if approved_products and other_products:
                invalidation_vals = dict(vals, lebsouq_moderation_state='pending_approval')
                res1 = super(ProductTemplate, approved_products).write(invalidation_vals)
                res2 = super(ProductTemplate, other_products).write(vals)
                return res1 and res2
            elif approved_products:
                vals['lebsouq_moderation_state'] = 'pending_approval'

        return super().write(vals)

    def _is_platform_admin(self):
        """Check whether current user is a LebSouq Platform Admin or Superuser."""
        return (
            self.env.is_admin()
            or self.env.user.has_group('lebsouq_core.group_lebsouq_platform_admin')
            or self.env.user.has_group('lebsouq_core.group_lebsouq_admin')
            or self.env.user.has_group('base.group_system')
        )

    # -------------------------------------------------------------------------
    # Moderation Actions
    # -------------------------------------------------------------------------
    def action_approve_lebsouq_listing(self):
        """Approve product listing for marketplace and trigger storefront sync."""
        if not self._is_platform_admin():
            raise UserError(_("Only LebSouq Platform Administrators can approve marketplace products."))

        for product in self:
            product.write({
                'lebsouq_moderation_state': 'approved',
                'rejection_reason': False,
            })
            product._dispatch_storefront_sync_webhook()
        return True

    def action_reject_lebsouq_listing(self, reason=None):
        """Reject product listing with administrative feedback."""
        if not self._is_platform_admin():
            raise UserError(_("Only LebSouq Platform Administrators can reject marketplace products."))

        if reason:
            for product in self:
                product.write({
                    'lebsouq_moderation_state': 'rejected',
                    'rejection_reason': reason,
                })
            return True

        self.ensure_one()
        return {
            'name': _("Reject Marketplace Listing"),
            'type': 'ir.actions.act_window',
            'res_model': 'lebsouq.product.reject.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {
                'default_product_tmpl_id': self.id,
            },
        }

    def action_submit_for_approval(self):
        """Allow merchant managers to submit or re-submit a product for review."""
        for product in self:
            if not product.is_lebsouq_visible:
                raise UserError(_("Please enable 'Visible on LebSouq.com' before submitting for approval."))
            product.write({
                'lebsouq_moderation_state': 'pending_approval',
                'rejection_reason': False,
            })
        return True

    # -------------------------------------------------------------------------
    # Outbound Webhook Sync (Matching public.products, public.product_variants, public.product_images)
    # -------------------------------------------------------------------------
    def _dispatch_storefront_sync_webhook(self):
        """Dispatch outbound sync notification to Next.js storefront endpoint."""
        self.ensure_one()
        webhook_url = self.env['ir.config_parameter'].sudo().get_param('lebsouq.storefront_webhook_url')
        webhook_secret = self.env['ir.config_parameter'].sudo().get_param('lebsouq.storefront_webhook_secret')

        if not webhook_url:
            _logger.info("LebSouq Product Webhook: URL not configured. Skipping HTTP dispatch.")
            return

        is_published = bool(self.lebsouq_moderation_state == 'approved' and self.is_lebsouq_visible and self.is_active)
        now_iso = fields.Datetime.now().isoformat()

        # Build variants array matching public.product_variants
        variants_payload = []
        for variant in self.product_variant_ids:
            variants_payload.append({
                'id': variant.storefront_variant_id or None,
                'product_id': self.storefront_product_id or None,
                'odoo_product_id': variant.id,
                'sku': variant.default_code or '',
                'price': variant.lebsouq_marketplace_price,
                'compare_at_price': variant.compare_at_price or 0.0,
                'stock_qty': variant.sudo().qty_available,
                'attributes': variant.attributes_json or '{}',
                'image_url': variant.image_url or self.primary_image_url or '',
                'is_active': variant.is_active and is_published,
                'last_synced_at': now_iso,
            })

        # Build gallery images array matching public.product_images
        images_payload = []
        for img in self.gallery_image_ids:
            images_payload.append({
                'id': img.storefront_image_id or None,
                'product_id': self.storefront_product_id or None,
                'variant_id': img.product_variant_id.id if img.product_variant_id else None,
                'image_url': img.image_url or '',
                'alt_text': img.alt_text or '',
                'sort_order': img.sort_order,
                'created_at': img.created_at.isoformat() if img.created_at else now_iso,
            })

        # Payload matching public.products
        payload = {
            'event': 'public.products.sync',
            'action': 'product_synced',
            'timestamp': now_iso,
            'product': {
                'id': self.storefront_product_id or None,
                'odoo_template_id': self.id,
                'store_id': self.company_id.id,
                'name': self.name,
                'slug': self.slug or '',
                'description': self.description_sale or self.description or '',
                'primary_image_url': self.primary_image_url or '',
                'is_active': is_published,
                'last_synced_at': now_iso,
                'category_id': self.categ_id.id if self.categ_id else None,
            },
            'product_variants': variants_payload,
            'product_images': images_payload,
        }
        headers = {
            'Content-Type': 'application/json',
            'X-LebSouq-Webhook-Secret': webhook_secret or '',
        }
        try:
            resp = requests.post(webhook_url, json=payload, headers=headers, timeout=5)
            self.sudo().write({'last_synced_at': fields.Datetime.now()})
            self.product_variant_ids.sudo().write({'last_synced_at': fields.Datetime.now()})
            _logger.info(
                "LebSouq Product Webhook: Sync dispatched for product '%s' (HTTP %s)",
                self.name, resp.status_code
            )
        except Exception as exc:
            _logger.warning(
                "LebSouq Product Webhook: Failed to reach endpoint '%s' for product '%s': %s",
                webhook_url, self.name, exc
            )


class ProductProduct(models.Model):
    _inherit = 'product.product'

    storefront_variant_id = fields.Integer(
        string='Storefront Variant ID',
        readonly=True,
        index=True,
        copy=False,
        help="Matching public.product_variants.id on Next.js storefront"
    )

    category_profit_margin = fields.Float(
        string='Category Margin (%)',
        related='product_tmpl_id.category_profit_margin',
        readonly=True,
    )

    compare_at_price = fields.Monetary(
        string='Compare At Price',
        compute='_compute_compare_at_price',
        store=True,
        readonly=False,
        currency_field='currency_id',
        help="Matching public.product_variants.compare_at_price"
    )

    lebsouq_marketplace_price = fields.Monetary(
        string='Marketplace Price',
        compute='_compute_lebsouq_marketplace_price',
        store=True,
        currency_field='currency_id',
        help="Matching public.product_variants.price"
    )

    quick_qty = fields.Float(
        string='Quick Stock',
        compute='_compute_quick_qty',
        inverse='_inverse_quick_qty',
        help="Directly set stock on hand for this specific variant in the store warehouse."
    )

    attributes_json = fields.Char(
        string='Attributes (JSON)',
        compute='_compute_attributes_json',
        store=True,
        help="Variant attributes formatted as JSON matching public.product_variants.attributes"
    )

    image_url = fields.Char(
        string='Variant Image URL',
        compute='_compute_variant_image_url',
        store=True,
        readonly=False,
        help="Direct URL to variant image matching public.product_variants.image_url"
    )

    is_active = fields.Boolean(
        string='Active on Storefront',
        default=True,
        help="Variant visibility toggle matching public.product_variants.is_active"
    )

    last_synced_at = fields.Datetime(
        string='Last Synced At',
        readonly=True,
        help="Timestamp when variant was last synchronized with Next.js storefront"
    )

    @api.depends('product_tmpl_id.compare_at_price')
    def _compute_compare_at_price(self):
        for rec in self:
            if not rec.compare_at_price and rec.product_tmpl_id:
                rec.compare_at_price = rec.product_tmpl_id.compare_at_price or 0.0

    @api.depends('lst_price', 'product_tmpl_id.categ_id.profit_margin_percentage')
    def _compute_lebsouq_marketplace_price(self):
        for rec in self:
            margin = rec.product_tmpl_id.categ_id.profit_margin_percentage if (rec.product_tmpl_id and rec.product_tmpl_id.categ_id) else 0.0
            rec.lebsouq_marketplace_price = round(rec.lst_price * (1.0 + (margin / 100.0)), 2)

    @api.depends('qty_available')
    def _compute_quick_qty(self):
        for rec in self:
            rec.quick_qty = rec.qty_available

    def _inverse_quick_qty(self):
        for record in self:
            if not record.id or not record.is_storable:
                continue
            company = record.company_id or (record.product_tmpl_id and record.product_tmpl_id.company_id) or self.env.company
            warehouse = self.env['stock.warehouse'].sudo().search([
                ('company_id', '=', company.id)
            ], limit=1)
            if not warehouse:
                wh_code = (re.sub(r'[^A-Za-z0-9]', '', company.name or 'WH')[:5]).upper()
                warehouse = self.env['stock.warehouse'].sudo().create({
                    'name': f"{company.name} Warehouse",
                    'code': wh_code,
                    'company_id': company.id,
                })
            if not warehouse or not warehouse.lot_stock_id:
                continue
            location = warehouse.lot_stock_id
            current_qty = record.qty_available
            diff = record.quick_qty - current_qty
            if diff:
                self.env['stock.quant'].sudo()._update_available_quantity(record, location, diff)
                self.env.invalidate_all()

    @api.depends('product_template_attribute_value_ids')
    def _compute_attributes_json(self):
        for rec in self:
            attrs = {}
            for ptav in rec.product_template_attribute_value_ids:
                attrs[ptav.attribute_id.name] = ptav.name
            rec.attributes_json = json.dumps(attrs, ensure_ascii=False) if attrs else "{}"

    @api.depends('image_1920', 'product_tmpl_id.primary_image_url')
    def _compute_variant_image_url(self):
        base_url = self.env['ir.config_parameter'].sudo().get_param('web.base.url', '')
        for rec in self:
            if not rec.image_url:
                if rec.image_1920:
                    rec.image_url = f"{base_url}/web/image/product.product/{rec.id}/image_1920"
                elif rec.product_tmpl_id.primary_image_url:
                    rec.image_url = rec.product_tmpl_id.primary_image_url

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        for rec in records:
            if not rec.default_code and rec.product_tmpl_id:
                if len(rec.product_tmpl_id.product_variant_ids) > 1:
                    company = rec.company_id or rec.product_tmpl_id.company_id or self.env.company
                    rec.default_code = rec.product_tmpl_id._generate_next_sku(company)
        return records

    def write(self, vals):
        if 'default_code' in vals:
            for product in self:
                if product.default_code and vals['default_code'] != product.default_code:
                    raise UserError(_(
                        "Product SKU '%s' is strictly immutable and cannot be altered once assigned."
                    ) % product.default_code)
        return super().write(vals)
