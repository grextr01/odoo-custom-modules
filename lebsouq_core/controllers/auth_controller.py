# -*- coding: utf-8 -*-
import logging
import werkzeug.utils
from odoo import http, _
from odoo.http import request
from odoo.addons.web.controllers import home as web_home

_logger = logging.getLogger(__name__)


class LebsouqAuthController(web_home.Home):

    @http.route(
        '/web/force_password_change',
        type='http', auth='public', methods=['GET', 'POST'],
        sitemap=False, website=False
    )
    def web_force_password_change(self, redirect=None, **kwargs):
        """Dedicated view requiring the user to change their temporary password."""
        # Determine target user from partial session (pre_uid) or active session (uid)
        uid = request.session.pre_uid or request.session.uid
        if not uid:
            return request.redirect('/web/login')

        user = request.env['res.users'].sudo().browse(uid)
        if not user.exists() or not user.must_change_password:
            # User is already compliant; redirect to backend
            return request.redirect(redirect or '/odoo')

        error = None
        if request.httprequest.method == 'POST':
            new_password = (kwargs.get('new_password') or '').strip()
            confirm_password = (kwargs.get('confirm_password') or '').strip()

            slug_pwd = f"admin.{user.company_id.slug}" if (user.company_id and user.company_id.slug) else None

            if not new_password or not confirm_password:
                error = _("Please fill in both password fields.")
            elif new_password != confirm_password:
                error = _("New passwords do not match. Please re-enter them.")
            elif len(new_password) < 6:
                error = _("Password must be at least 6 characters long.")
            elif new_password == user.login or (slug_pwd and new_password == slug_pwd):
                error = _("Your new password cannot be the same as your temporary password or username.")
            else:
                try:
                    # 1. Update password
                    user._change_password(new_password)
                    # 2. Clear must_change_password flag
                    user.write({'must_change_password': False})

                    # 3. If user has 2FA (TOTP) enabled, hand off to TOTP
                    next_mfa = user._mfa_url()
                    if next_mfa:
                        return request.redirect(next_mfa)

                    # 4. Finalize pre-session if not yet fully authenticated
                    if not request.session.uid and request.session.pre_uid:
                        request.session.finalize(request.env)
                        request.update_env(user=request.session.uid)
                        request.update_context(**request.session.context)

                    _logger.info("LebSouq: User %s (#%d) successfully completed first-login password change.", user.login, user.id)
                    return request.redirect(redirect or '/odoo')
                except Exception as e:
                    _logger.exception("Error changing password for user %s", user.login)
                    error = str(e)

        request.session.touch()
        values = {
            'user': user,
            'login': user.login,
            'name': user.name,
            'error': error,
            'redirect': redirect,
        }
        return request.render('lebsouq_core.force_password_change_template', values)

    @http.route()
    def web_login(self, redirect=None, **kw):
        """Prevent bypassing password change if pre-session user hits /web/login."""
        if request.httprequest.method == 'GET' and not request.session.uid and request.session.pre_uid:
            user = request.env['res.users'].sudo().browse(request.session.pre_uid)
            if user.exists() and user.must_change_password:
                return request.redirect('/web/force_password_change')
        return super().web_login(redirect=redirect, **kw)

    @http.route()
    def web_client(self, s_action=None, **kw):
        """Redirect users with pending password change if accessing backend."""
        if request.session.uid:
            user = request.env['res.users'].sudo().browse(request.session.uid)
            if user.exists() and user.must_change_password:
                return request.redirect('/web/force_password_change')
        return super().web_client(s_action=s_action, **kw)
