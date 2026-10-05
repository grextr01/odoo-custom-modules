import logging
import re
import requests
from odoo import models, fields, api, _
from odoo.exceptions import ValidationError, UserError

_logger = logging.getLogger(__name__)

STORE_COMMERCIAL_FIELDS = {
    'name', 'slug', 'short_code', 'tag',
    'store_logo', 'store_banner', 'logo_url', 'banner_url',
    'governorate', 'district', 'physical_address', 'street',
    'description', 'is_active',
}


class ResCompany(models.Model):
    _inherit = 'res.company'
    STORE_COMMERCIAL_FIELDS = STORE_COMMERCIAL_FIELDS

    # LebSouq Platform Flags
    is_merchant_store = fields.Boolean(
        string='Is LebSouq Merchant Store',
        default=False,
        index=True,
        help="Indicates whether this company is an onboarded merchant store under LebSouq platform."
    )
    is_active = fields.Boolean(
        string='Is Active on Storefront',
        default=True,
        index=True,
        help="Corresponds to public.stores.is_active. Controls visibility on the Next.js storefront."
    )
    is_platform_admin = fields.Boolean(
        string='Is Platform Admin',
        compute='_compute_is_platform_admin',
        help="Technical flag indicating whether the current active user is a LebSouq Platform Administrator."
    )

    def _compute_is_platform_admin(self):
        is_admin = self._is_platform_admin()
        for company in self:
            company.is_platform_admin = is_admin

    # Core Identifiers (Matching public.stores)
    odoo_company_id = fields.Integer(
        string='Odoo Company ID',
        compute='_compute_odoo_company_id',
        help="Matches public.stores.odoo_company_id."
    )
    short_code = fields.Char(
        string='Short Code',
        size=5,
        copy=False,
        index=True,
        help="Max 5 alphanumeric characters identifying the merchant store and its primary warehouse."
    )
    slug = fields.Char(
        string='Store Slug',
        copy=False,
        index=True,
        help="Matches public.stores.slug. URL identifier for Next.js storefront (/stores/[slug])."
    )

    # Branding & Media (Matching public.stores)
    store_logo = fields.Binary(
        string='Store Logo',
        attachment=True,
        help="Merchant store logo image uploaded and stored in the Odoo filestore."
    )
    store_banner = fields.Binary(
        string='Store Hero Banner',
        attachment=True,
        help="Merchant store hero banner image uploaded and stored in the Odoo filestore."
    )
    logo_url = fields.Char(
        string='Store Logo URL',
        compute='_compute_media_urls',
        store=True,
        readonly=False,
        help="Direct public URL to merchant store logo (public.stores.logo_url)."
    )
    banner_url = fields.Char(
        string='Store Banner URL',
        compute='_compute_media_urls',
        store=True,
        readonly=False,
        help="Direct public URL to merchant storefront hero banner (public.stores.banner_url)."
    )
    tag = fields.Char(
        string='Category Tag',
        help="Primary marketplace category tag (public.stores.tag), e.g. 'Handmade Crafts', 'Fashion', 'Food & Beverages'."
    )

    # Location & Address (Matching public.stores)
    governorate = fields.Selection([
        ('beirut', 'Beirut'),
        ('mount_lebanon', 'Mount Lebanon'),
        ('north', 'North Lebanon'),
        ('akkar', 'Akkar'),
        ('south', 'South Lebanon'),
        ('nabatieh', 'Nabatieh'),
        ('bekaa', 'Bekaa'),
        ('baalbek_hermel', 'Baalbek-Hermel'),
    ], string='Governorate', help="Matches public.stores.governorate.")

    district = fields.Char(
        string='District / Caza',
        help="Matches public.stores.district (e.g. Metn, Keserwan, Tripoli, Saida)."
    )
    physical_address = fields.Text(
        string='Physical Address',
        help="Matches public.stores.physical_address. Detailed street address of the retail store."
    )
    description = fields.Text(
        string='Store Description',
        help="Matches public.stores.description. Public storefront profile text."
    )

    # Store Moderation & Governance Workflow
    lebsouq_moderation_state = fields.Selection([
        ('draft', 'Draft / Unsubmitted'),
        ('pending_approval', 'Pending Approval'),
        ('approved', 'Live on Storefront'),
        ('rejected', 'Rejected'),
    ], string='Moderation Status', default='pending_approval', index=True, copy=False,
       help="Workflow moderation status governing whether this merchant store is permitted to sync and display on LebSouq storefront.")

    rejection_reason = fields.Text(
        string='Rejection Reason / Feedback',
        copy=False,
        help="Administrative feedback provided by LebSouq Platform Administrators if the store is rejected."
    )

    # Storefront Sync Metadata
    storefront_sync_status = fields.Selection([
        ('pending', 'Pending Sync'),
        ('synced', 'Synced to Storefront'),
        ('failed', 'Sync Failed'),
    ], string='Storefront Sync Status', default='pending', copy=False)

    last_synced_at = fields.Datetime(
        string='Last Synced At',
        readonly=True,
        copy=False,
        help="Matches public.stores.last_synced_at timestamp."
    )
    last_sync_date = fields.Datetime(
        string='Last Storefront Sync',
        related='last_synced_at',
        readonly=True
    )

    # Store Administrator (Manager User)
    manager_user_id = fields.Many2one(
        'res.users',
        string='Store Administrator',
        copy=False,
        help="Designated administrator user account assigned exclusively to this store."
    )

    def action_view_store_admin(self):
        self.ensure_one()
        if not self.manager_user_id:
            raise ValidationError(_("No store administrator user is linked to this store."))
        return {
            'name': _('Store Administrator - %s') % self.manager_user_id.name,
            'type': 'ir.actions.act_window',
            'res_model': 'res.users',
            'res_id': self.manager_user_id.id,
            'views': [(False, 'form')],
            'view_mode': 'form',
            'target': 'current',
        }

    def _provision_store_admin(self, login=None, name=None, email=None, password=None):
        """Automatically create admin.{store} user assigned exclusively to this store company."""
        merchant_group = self.env.ref('lebsouq_core.group_lebsouq_merchant_manager', raise_if_not_found=False)
        created_users = self.env['res.users']
        for company in self.with_context(skip_auto_provision_admin=True):
            if not company.is_merchant_store:
                continue
            if company.manager_user_id:
                continue

            slug = company.slug
            if not slug:
                slug = self._generate_store_slug(company.name or f"store-{company.id}", current_id=company.id)
                company.write({'slug': slug})

            admin_login = (login or f"admin.{slug}").strip()
            candidate_login = admin_login
            counter = 1
            while self.env['res.users'].search_count([('login', '=ilike', candidate_login)]):
                candidate_login = f"{admin_login}.{counter}"
                counter += 1

            user_vals = {
                'name': name or f"{company.name} Admin",
                'login': candidate_login,
                'email': email or f"{candidate_login}@lebsouq.internal",
                'company_id': company.id,
                'company_ids': [(6, 0, [company.id])],
            }
            if merchant_group:
                user_vals['groups_id'] = [(4, merchant_group.id)]
            user_vals['password'] = password or candidate_login
            user_vals['must_change_password'] = True

            manager_user = self.env['res.users'].create(user_vals)
            manager_user.write({
                'company_id': company.id,
                'company_ids': [(6, 0, [company.id])],
            })
            company.write({'manager_user_id': manager_user.id})
            created_users |= manager_user
            _logger.info(
                "LebSouq: Auto-provisioned store administrator '%s' (login: %s) for store '%s' (ID: %s)",
                manager_user.name, manager_user.login, company.name, company.id
            )
        return created_users

    def action_provision_store_admin(self):
        """Button action on company form to manually create or open store administrator user."""
        self.ensure_one()
        if not self.manager_user_id:
            self._provision_store_admin()
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('Store Administrator Created'),
                'message': _('Administrator user "%s" with username "%s" created. Initial temporary password is set to "%s" and must be changed upon first login.') % (
                    self.manager_user_id.name, self.manager_user_id.login, self.manager_user_id.login
                ),
                'type': 'success',
                'sticky': True,
                'next': {
                    'name': _('Store Administrator - %s') % self.manager_user_id.name,
                    'type': 'ir.actions.act_window',
                    'res_model': 'res.users',
                    'res_id': self.manager_user_id.id,
                    'views': [(False, 'form')],
                    'view_mode': 'form',
                    'target': 'current',
                }
            }
        }

    _sql_constraints = [
        ('short_code_unique', 'UNIQUE(short_code)', 'The merchant short code must be unique across all stores!'),
        ('slug_unique', 'UNIQUE(slug)', 'The merchant slug must be unique across all stores!'),
    ]

    def _compute_odoo_company_id(self):
        for company in self:
            company.odoo_company_id = company.id or 0

    @api.constrains('short_code')
    def _check_short_code(self):
        for company in self:
            if company.is_merchant_store and company.short_code:
                if not re.match(r'^[A-Za-z0-9]{1,5}$', company.short_code):
                    raise ValidationError(_("Short code must be 1 to 5 alphanumeric characters (e.g. BEIR1)."))

    @api.constrains('slug')
    def _check_slug(self):
        for company in self:
            if company.is_merchant_store and company.slug:
                if not re.match(r'^[a-z0-9-]+$', company.slug):
                    raise ValidationError(_("Slug must contain only lowercase letters, numbers, and hyphens (e.g. store-name)."))

    @api.depends('store_logo', 'store_banner')
    def _compute_media_urls(self):
        base_url = self.env['ir.config_parameter'].sudo().get_param('web.base.url', '').rstrip('/')
        for company in self:
            cid = company._origin.id if company._origin else company.id
            if company.store_logo and cid and isinstance(cid, int):
                company.logo_url = f"{base_url}/api/v1/stores/{cid}/logo"
            elif not company.logo_url:
                company.logo_url = ""

            if company.store_banner and cid and isinstance(cid, int):
                company.banner_url = f"{base_url}/api/v1/stores/{cid}/banner"
            elif not company.banner_url:
                company.banner_url = ""

    @api.model
    def _generate_store_slug(self, name, current_id=None):
        """Auto-generate a unique store slug from store name by:
        1. Lowercasing the whole name
        2. Replacing spaces with '-'
        3. If the slug exists in the db, add -{number of the slug} (e.g. -1, -2, -3...).
        """
        if not name:
            base_slug = 'store'
        else:
            cleaned = re.sub(r'[^a-zA-Z0-9\s-]', '', str(name)).strip().lower()
            base_slug = re.sub(r'[-\s]+', '-', cleaned).strip('-') or 'store'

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
        if self.is_merchant_store and self.name and not self.slug:
            self.slug = self._generate_store_slug(self.name, current_id=self._origin.id if self._origin else None)

    @api.onchange('slug')
    def _onchange_slug(self):
        if self.slug:
            cleaned = re.sub(r'[^a-zA-Z0-9\s-]', '', str(self.slug)).strip().lower()
            self.slug = re.sub(r'[-\s]+', '-', cleaned).strip('-')

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('store_logo') and not vals.get('logo'):
                vals['logo'] = vals['store_logo']
            if vals.get('is_merchant_store') or vals.get('slug'):
                if not vals.get('slug'):
                    vals['slug'] = self._generate_store_slug(vals.get('name') or 'store')
                else:
                    vals['slug'] = self._generate_store_slug(vals['slug'])
        companies = super().create(vals_list)
        for company in companies:
            if (company.store_logo and not company.logo_url) or (company.store_banner and not company.banner_url):
                company._compute_media_urls()
            if not self.env.context.get('skip_auto_provision_admin') and company.is_merchant_store and not company.manager_user_id:
                company._provision_store_admin()
        return companies

    def _is_platform_admin(self):
        if self.env.su:
            return True
        user = self.env.user
        if not user:
            return False
        return bool(
            user.has_group('base.group_system')
            or user.has_group('lebsouq_core.group_lebsouq_admin')
            or user.has_group('lebsouq_core.group_lebsouq_platform_admin')
        )

    # -------------------------------------------------------------------------
    # Store Moderation Actions (Platform Admins Only)
    # -------------------------------------------------------------------------
    def action_approve_lebsouq_store(self):
        """Approve merchant store for marketplace storefront and dispatch outbound webhook."""
        if not self._is_platform_admin():
            raise UserError(_("Only LebSouq Platform Administrators can approve merchant stores."))

        for company in self:
            if not company.is_merchant_store:
                continue
            company.write({
                'lebsouq_moderation_state': 'approved',
                'rejection_reason': False,
            })
            company._dispatch_storefront_sync_webhook(action='store_approved')
        return True

    def action_reject_lebsouq_store(self, reason=None):
        """Reject merchant store with administrative feedback."""
        if not self._is_platform_admin():
            raise UserError(_("Only LebSouq Platform Administrators can reject merchant stores."))

        if reason:
            for company in self:
                if not company.is_merchant_store:
                    continue
                company.write({
                    'lebsouq_moderation_state': 'rejected',
                    'rejection_reason': reason,
                    'storefront_sync_status': 'pending',
                })
            return True

        self.ensure_one()
        return {
            'name': _("Reject Merchant Store"),
            'type': 'ir.actions.act_window',
            'res_model': 'lebsouq.store.reject.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {
                'default_company_id': self.id,
            },
        }

    def action_submit_for_approval(self):
        """Submit or re-submit a merchant store for administrator review."""
        for company in self:
            if not company.is_merchant_store:
                continue
            if not self._is_platform_admin() and company.id != self.env.user.company_id.id:
                raise UserError(_("You are only authorized to submit your own store for approval."))
            company.write({
                'lebsouq_moderation_state': 'pending_approval',
                'rejection_reason': False,
            })
        return True

    # -------------------------------------------------------------------------
    # Outbound Storefront Sync Webhook (Strictly matching public.stores)
    # -------------------------------------------------------------------------
    def _dispatch_storefront_sync_webhook(self, action='store_approved'):
        """Dispatch outbound sync notification to Next.js storefront endpoint strictly matching public.stores."""
        self.ensure_one()
        webhook_url = self.env['ir.config_parameter'].sudo().get_param('lebsouq.storefront_webhook_url')
        webhook_secret = self.env['ir.config_parameter'].sudo().get_param('lebsouq.storefront_webhook_secret')

        if (self.store_logo and not self.logo_url) or (self.store_banner and not self.banner_url):
            self._compute_media_urls()

        warehouse = self.env['stock.warehouse'].search([('company_id', '=', self.id)], limit=1)

        now_iso = fields.Datetime.now().isoformat()
        store_record = {
            'id': self.id,
            'odoo_company_id': self.id,
            'name': self.name,
            'slug': self.slug,
            'logo_url': self.logo_url or '',
            'banner_url': self.banner_url or '',
            'governorate': self.governorate or '',
            'district': self.district or '',
            'physical_address': self.physical_address or self.street or '',
            'is_active': bool(self.is_active and self.lebsouq_moderation_state == 'approved'),
            'last_synced_at': now_iso,
            'tag': self.tag or '',
            'description': self.description or '',
            # Logistics metadata
            'short_code': self.short_code or '',
            'currency': self.currency_id.name if self.currency_id else 'USD',
            'manager_name': self.manager_user_id.name if self.manager_user_id else '',
            'manager_email': self.manager_user_id.email if self.manager_user_id else '',
            'manager_login': self.manager_user_id.login if self.manager_user_id else '',
            'warehouse_id': warehouse.id if warehouse else False,
            'warehouse_code': warehouse.code if warehouse else '',
        }

        payload = {
            'event': 'public.stores.sync',
            'action': action,
            'timestamp': now_iso,
            'store': store_record,
        }

        if not webhook_url:
            _logger.info("LebSouq Webhook: Storefront webhook URL is not configured. Skipping outbound HTTP dispatch for store '%s'.", self.name)
            self.write({
                'storefront_sync_status': 'pending',
                'last_synced_at': fields.Datetime.now(),
            })
            return

        try:
            headers = {
                'Content-Type': 'application/json',
                'User-Agent': 'LebSouq-Odoo-Sync/18.0',
                'X-LebSouq-Webhook-Secret': webhook_secret or '',
            }
            response = requests.post(
                webhook_url,
                json=payload,
                headers=headers,
                timeout=5
            )
            if 200 <= response.status_code < 300:
                _logger.info("LebSouq Webhook: Storefront sync succeeded for store '%s' (HTTP %s)", self.name, response.status_code)
                self.write({
                    'storefront_sync_status': 'synced',
                    'last_synced_at': fields.Datetime.now(),
                })
            else:
                _logger.warning("LebSouq Webhook: Storefront sync endpoint returned HTTP %s for store '%s': %s", response.status_code, self.name, response.text[:200])
                self.write({
                    'storefront_sync_status': 'failed',
                    'last_synced_at': fields.Datetime.now(),
                })
        except Exception as exc:
            _logger.warning("LebSouq Webhook: Failed to reach storefront endpoint '%s' for store '%s': %s", webhook_url, self.name, str(exc))
            self.write({
                'storefront_sync_status': 'failed',
                'last_synced_at': fields.Datetime.now(),
            })

    def write(self, vals):
        if vals.get('store_logo') and 'logo' not in vals:
            vals['logo'] = vals['store_logo']

        if 'slug' in vals:
            if vals['slug']:
                for company in self:
                    vals['slug'] = self._generate_store_slug(vals['slug'], current_id=company.id)
            elif 'name' in vals and vals['name']:
                for company in self:
                    vals['slug'] = self._generate_store_slug(vals['name'], current_id=company.id)

        # Non-admin Merchant Store Manager Access Restrictions
        if not self._is_platform_admin():
            for company in self:
                # 1. Enforce that non-admins can strictly only edit their own merchant store
                if company.id != self.env.user.company_id.id or not company.is_merchant_store:
                    raise UserError(_("You are only authorized to edit your own merchant store's information."))

                # 2. Block direct modification of core system / governance fields
                for restricted in ('parent_id', 'is_merchant_store', 'currency_id'):
                    if restricted in vals:
                        val = vals[restricted]
                        curr_val = getattr(company, restricted)
                        curr_cmp = curr_val.id if hasattr(curr_val, 'id') else curr_val
                        if val != curr_cmp:
                            raise UserError(_("You are not authorized to modify the '%s' parameter.") % restricted)

                # 3. Block unauthorized approval/rejection bypass
                if 'lebsouq_moderation_state' in vals and vals['lebsouq_moderation_state'] in ('approved', 'rejected'):
                    raise UserError(_("Only LebSouq Platform Administrators can approve or reject stores."))

        # Invalidate approval if commercial profile is updated on an approved store
        should_remoderate = (
            'lebsouq_moderation_state' not in vals
            and any(f in vals for f in self.STORE_COMMERCIAL_FIELDS)
        )
        if should_remoderate:
            approved_stores = self.filtered(lambda c: c.is_merchant_store and c.lebsouq_moderation_state == 'approved')
            if approved_stores:
                _logger.info(
                    "LebSouq: Store commercial profile updated for %s. Reverting moderation state to 'pending_approval'.",
                    approved_stores.mapped('name')
                )
                if len(approved_stores) == len(self):
                    vals = dict(vals, lebsouq_moderation_state='pending_approval', storefront_sync_status='pending')
                else:
                    super(ResCompany, approved_stores).write({
                        'lebsouq_moderation_state': 'pending_approval',
                        'storefront_sync_status': 'pending',
                    })

        res = super().write(vals)
        if 'store_logo' in vals or 'store_banner' in vals:
            for company in self:
                company._compute_media_urls()
        if not self.env.context.get('skip_auto_provision_admin') and 'manager_user_id' not in vals:
            if vals.get('is_merchant_store'):
                for company in self:
                    if company.is_merchant_store and not company.manager_user_id:
                        company._provision_store_admin()
        return res


