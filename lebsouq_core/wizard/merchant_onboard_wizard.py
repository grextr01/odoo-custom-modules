# -*- coding: utf-8 -*-
import logging
import re
import requests
from odoo import models, fields, api, _
from odoo.exceptions import ValidationError, UserError

_logger = logging.getLogger(__name__)


class LebsouqMerchantOnboardWizard(models.TransientModel):
    _name = 'lebsouq.merchant.onboard.wizard'
    _description = 'LebSouq Merchant Onboarding Wizard'

    name = fields.Char(
        string='Store Name',
        required=True,
        help="Official trade or brand name of the merchant store."
    )
    short_code = fields.Char(
        string='Short Code',
        size=5,
        required=True,
        help="Unique 1-5 alphanumeric characters for store and warehouse prefix (e.g. BEIR1, ACHRF)."
    )
    slug = fields.Char(
        string='Store Slug',
        required=True,
        help="URL identifier for the storefront (matches public.stores.slug, e.g. 'cedar-market')."
    )
    tag = fields.Char(
        string='Category Tag',
        default='Handmade Crafts',
        help="Marketplace category tag (matches public.stores.tag), e.g. 'Food & Beverages', 'Fashion', 'Handmade Crafts'."
    )
    store_logo = fields.Binary(
        string='Store Logo',
        help="Upload the merchant store logo (PNG, JPG, SVG, WebP). Stored on the local server."
    )
    store_banner = fields.Binary(
        string='Store Hero Banner',
        help="Upload the merchant storefront hero banner (PNG, JPG, WebP). Stored on the local server."
    )
    logo_url = fields.Char(
        string='Store Logo URL',
        help="Direct public URL to merchant store logo (optional override, auto-generated if logo is uploaded)."
    )
    banner_url = fields.Char(
        string='Store Banner URL',
        help="Direct public URL to merchant storefront hero banner (optional override, auto-generated if banner is uploaded)."
    )

    # Location & Address
    governorate = fields.Selection([
        ('beirut', 'Beirut'),
        ('mount_lebanon', 'Mount Lebanon'),
        ('north', 'North Lebanon'),
        ('akkar', 'Akkar'),
        ('south', 'South Lebanon'),
        ('nabatieh', 'Nabatieh'),
        ('bekaa', 'Bekaa'),
        ('baalbek_hermel', 'Baalbek-Hermel'),
    ], string='Governorate', required=True, default='beirut')

    district = fields.Char(
        string='District / Caza',
        required=True,
        help="Administrative district (e.g. Metn, Keserwan, Baabda, Tripoli, Saida)."
    )
    physical_address = fields.Text(
        string='Physical Address',
        required=True,
        help="Detailed physical address of the retail store (matches public.stores.physical_address)."
    )
    street = fields.Char(
        string='Street',
        help="Short street address for company partner."
    )
    description = fields.Text(
        string='Store Description',
        help="Public marketplace profile text displayed on Next.js storefront (public.stores.description)."
    )
    is_active = fields.Boolean(
        string='Active on Storefront',
        default=True,
        help="Controls initial is_active state in public.stores."
    )

    # Manager Credentials (admin.{store})
    manager_login = fields.Char(
        string='Admin Username',
        compute='_compute_manager_login',
        store=True,
        readonly=False,
        help="Login username for the store administrator (defaults to admin.{slug})."
    )
    manager_name = fields.Char(
        string='Admin Full Name',
        compute='_compute_manager_name',
        store=True,
        readonly=False,
        help="Full display name of the designated store administrator."
    )
    manager_email = fields.Char(
        string='Contact Email',
        help="Optional contact email for notifications or password recovery."
    )
    manager_password = fields.Char(
        string='Initial Password',
        compute='_compute_manager_password',
        store=True,
        readonly=False,
        help="Initial temporary password for the store administrator (defaults to username admin.{slug}). The user is forced to change it upon first login."
    )

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get('slug') and vals.get('name'):
                vals['slug'] = self.env['res.company']._generate_store_slug(vals['name'])
            elif vals.get('slug'):
                vals['slug'] = self.env['res.company']._generate_store_slug(vals['slug'])
            if not vals.get('manager_login') and vals.get('slug'):
                vals['manager_login'] = f"admin.{vals['slug']}"
            if not vals.get('manager_name') and vals.get('name'):
                vals['manager_name'] = f"{vals['name']} Admin"
            if not vals.get('manager_password'):
                vals['manager_password'] = vals.get('manager_login') or (f"admin.{vals['slug']}" if vals.get('slug') else '')
        return super().create(vals_list)

    @api.depends('slug')
    def _compute_manager_login(self):
        for wizard in self:
            if wizard.slug:
                wizard.manager_login = f"admin.{wizard.slug}"
            elif not wizard.manager_login:
                wizard.manager_login = ""

    @api.depends('slug', 'manager_login')
    def _compute_manager_password(self):
        for wizard in self:
            if wizard.manager_login:
                wizard.manager_password = wizard.manager_login
            elif wizard.slug:
                wizard.manager_password = f"admin.{wizard.slug}"
            elif not wizard.manager_password:
                wizard.manager_password = ""

    @api.depends('name')
    def _compute_manager_name(self):
        for wizard in self:
            if wizard.name:
                wizard.manager_name = f"{wizard.name} Admin"
            elif not wizard.manager_name:
                wizard.manager_name = "Store Admin"

    @api.onchange('name')
    def _onchange_name(self):
        if self.name and not self.slug:
            self.slug = self.env['res.company']._generate_store_slug(self.name)
        if self.name and (not self.manager_name or self.manager_name == "Store Admin"):
            self.manager_name = f"{self.name} Admin"
        if self.slug:
            self.manager_login = f"admin.{self.slug}"

    @api.onchange('slug')
    def _onchange_slug(self):
        if self.slug:
            cleaned = re.sub(r'[^a-zA-Z0-9\s-]', '', str(self.slug)).strip().lower()
            self.slug = re.sub(r'[-\s]+', '-', cleaned).strip('-')
            self.manager_login = f"admin.{self.slug}"

    @api.onchange('physical_address')
    def _onchange_physical_address(self):
        if self.physical_address and not self.street:
            self.street = self.physical_address.split('\n')[0][:128]

    @api.constrains('short_code')
    def _check_short_code(self):
        for wizard in self:
            code = (wizard.short_code or '').strip().upper()
            if not code or not re.match(r'^[A-Z0-9]{1,5}$', code):
                raise ValidationError(
                    _("Short code must be between 1 and 5 alphanumeric characters (e.g. 'BEIR1').")
                )
            if self.env['res.company'].search([('short_code', '=ilike', code)], limit=1):
                raise ValidationError(_("A store with short code '%s' already exists.") % code)
            if self.env['stock.warehouse'].search([('code', '=ilike', code)], limit=1):
                raise ValidationError(_("A warehouse with code '%s' already exists.") % code)

    @api.constrains('slug')
    def _check_slug(self):
        for wizard in self:
            slug = (wizard.slug or '').strip().lower()
            if not slug or not re.match(r'^[a-z0-9-]+$', slug):
                raise ValidationError(
                    _("Slug must only contain lowercase letters, numbers, and hyphens.")
                )

    @api.constrains('manager_login')
    def _check_manager_login(self):
        for wizard in self:
            login = (wizard.manager_login or '').strip()
            if not login:
                raise ValidationError(_("Admin login username cannot be empty."))
            if self.env['res.users'].search([('login', '=ilike', login)], limit=1):
                raise ValidationError(_("A user with login '%s' already exists.") % login)

    @api.constrains('manager_email')
    def _check_manager_email(self):
        for wizard in self:
            if wizard.manager_email:
                email = wizard.manager_email.strip().lower()
                if '@' not in email or '.' not in email.split('@')[-1]:
                    raise ValidationError(_("Please provide a valid manager email address or leave it blank."))

    def action_onboard_merchant(self):
        """Execute merchant onboarding workflow and synchronize to public.stores schema."""
        self.ensure_one()

        short_code = self.short_code.strip().upper()
        slug = self.env['res.company']._generate_store_slug(self.slug or self.name)
        manager_login = (self.manager_login or f"admin.{slug}").strip()
        manager_email = self.manager_email.strip().lower() if self.manager_email else f"{manager_login}@lebsouq.internal"
        manager_name = self.manager_name or f"{self.name} Admin"
        street_address = self.street or (self.physical_address.split('\n')[0] if self.physical_address else '')

        # 1. Identify Master Company and Parameters
        master_company_id = self.env['ir.config_parameter'].sudo().get_param('lebsouq.master_company_id')
        master_company = False
        if master_company_id:
            master_company = self.env['res.company'].browse(int(master_company_id)).exists()
        if not master_company:
            master_company = self.env['res.company'].search([('name', 'ilike', 'LebSouq')], limit=1)
        if not master_company:
            master_company = self.env.ref('base.main_company', raise_if_not_found=False) or self.env.company.root_id

        # Currency USD
        currency_usd = self.env.ref('base.USD', raise_if_not_found=False)
        if not currency_usd:
            currency_usd = self.env['res.currency'].search([('name', '=', 'USD')], limit=1)
        if not currency_usd:
            currency_usd = master_company.currency_id

        # Lebanon Country
        country_lb = self.env.ref('base.lb', raise_if_not_found=False)
        if not country_lb:
            country_lb = self.env['res.country'].search([('code', '=', 'LB')], limit=1)

        # 2. Step (a): Create res.company with public.stores aligned metadata
        _logger.info("LebSouq Onboarding: Creating merchant company for store '%s'...", self.name)
        company_vals = {
            'name': self.name,
            'currency_id': currency_usd.id,
            'parent_id': master_company.id,
            'country_id': country_lb.id if country_lb else False,
            'street': street_address,
            'short_code': short_code,
            'slug': slug,
            'tag': self.tag,
            'store_logo': self.store_logo,
            'store_banner': self.store_banner,
            'logo_url': self.logo_url,
            'banner_url': self.banner_url,
            'governorate': self.governorate,
            'district': self.district,
            'physical_address': self.physical_address,
            'description': self.description,
            'is_merchant_store': True,
            'is_active': self.is_active,
            'lebsouq_moderation_state': 'pending_approval',
            'storefront_sync_status': 'pending',
        }
        new_company = self.env['res.company'].with_context(skip_auto_provision_admin=True).create(company_vals)

        new_company.partner_id.write({
            'street': street_address,
            'country_id': country_lb.id if country_lb else False,
            'is_company': True,
        })

        # 3. Step (b): Automatically apply master chart template
        _logger.info("LebSouq Onboarding: Applying Chart of Accounts to company '%s'...", new_company.name)
        template_code = (
            master_company.chart_template
            or self.env['account.chart.template']._guess_chart_template(new_company.country_id)
            or 'generic_coa'
        )
        try:
            self.env['account.chart.template'].try_loading(
                template_code,
                company=new_company,
                install_demo=False
            )
        except Exception as exc:
            _logger.warning(
                "LebSouq Onboarding: Chart template loading notice for '%s': %s",
                new_company.name, str(exc)
            )

        # 4. Step (c): Provision dedicated stock.warehouse & verify transit topology
        _logger.info("LebSouq Onboarding: Provisioning warehouse '%s' with code '%s'...", f"{self.name} Warehouse", short_code)
        warehouse = self.env['stock.warehouse'].create({
            'name': f"{self.name} Warehouse",
            'code': short_code,
            'company_id': new_company.id,
            'partner_id': new_company.partner_id.id,
        })

        # Verify and ensure lot_stock_id (Internal Location) is resolved and indexed
        if not warehouse.lot_stock_id:
            int_loc = self.env['stock.location'].search([
                ('company_id', '=', new_company.id),
                ('usage', '=', 'internal')
            ], limit=1)
            if int_loc:
                warehouse.write({'lot_stock_id': int_loc.id})
        _logger.info(
            "LebSouq Onboarding: Store warehouse '%s' lot_stock_id resolved to ID %s.",
            warehouse.name, warehouse.lot_stock_id.id if warehouse.lot_stock_id else False
        )

        # Identify and ensure master hub warehouse exists for cross-company transfers
        master_warehouse = self.env['stock.warehouse'].search([('company_id', '=', master_company.id)], limit=1)
        if not master_warehouse:
            master_warehouse = self.env['stock.warehouse'].create({
                'name': f"{master_company.name} Central Hub",
                'code': 'CENT',
                'company_id': master_company.id,
                'partner_id': master_company.partner_id.id,
            })
            _logger.info("LebSouq Onboarding: Created master central transit hub warehouse '%s'.", master_warehouse.name)
        else:
            _logger.info(
                "LebSouq Onboarding: Master central transit hub '%s' (lot_stock_id: %s) verified for cross-company transit.",
                master_warehouse.name, master_warehouse.lot_stock_id.id if master_warehouse.lot_stock_id else False
            )

        # 5. Step (d): Create dedicated res.users store administrator assigned ONLY to this store
        _logger.info("LebSouq Onboarding: Creating store administrator user '%s'...", manager_login)
        manager_user = new_company._provision_store_admin(
            login=manager_login,
            name=manager_name,
            email=manager_email,
            password=self.manager_password
        )

        # 7. Step (f): Store is placed in 'pending_approval' awaiting LebSouq Platform Admin review
        _logger.info(
            "LebSouq Onboarding: Store '%s' placed in 'pending_approval' state. Outbound storefront sync deferred until admin approval.",
            new_company.name
        )

        # 8. Return notification action showing the created user to the admin
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('Store Registered & Pending Admin Approval'),
                'message': _('Store "%s" (Code: %s) registered! Administrator user "%s" (login: %s) created. Store is currently PENDING LebSouq Admin Approval before being synced to the storefront.') % (
                    new_company.name, short_code, manager_user.name, manager_user.login
                ),
                'type': 'warning',
                'sticky': True,
                'next': {
                    'name': _('Store Administrator - %s') % manager_user.name,
                    'type': 'ir.actions.act_window',
                    'res_model': 'res.users',
                    'res_id': manager_user.id,
                    'views': [(False, 'form')],
                    'view_mode': 'form',
                    'target': 'current',
                }
            }
        }

    def _dispatch_storefront_webhook(self, new_company, warehouse=None, manager_user=None):
        """Delegate outbound webhook dispatch to res.company implementation."""
        return new_company._dispatch_storefront_sync_webhook(action='store_created')
