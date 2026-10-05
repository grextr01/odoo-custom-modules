# -*- coding: utf-8 -*-

from . import models

def post_init_hook(env):
    for company in env['res.company'].search([]):
        env['account.journal'].with_company(company).provision_dual_currency_journals(company)
