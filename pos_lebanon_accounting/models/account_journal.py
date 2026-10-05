# -*- coding: utf-8 -*-

import logging
from odoo import api, fields, models, Command

_logger = logging.getLogger(__name__)

class AccountJournal(models.Model):
    _inherit = 'account.journal'

    is_pos_till = fields.Boolean(
        string='Is POS Cash Register',
        default=False,
        help='Indicates this journal is a physical Point of Sale cash drawer till.'
    )
    is_petty_cash = fields.Boolean(
        string='Is Petty Cash / Safe',
        default=False,
        help='Indicates this journal is an internal petty cash safe or back-office drawer.'
    )
    is_counter_currency = fields.Boolean(
        string='Is Counter Currency',
        compute='_compute_is_counter_currency',
        store=True,
        help='Automatically set if the journal uses the secondary/counter currency.'
    )

    @api.depends('currency_id', 'company_id.counter_currency_id', 'company_id.currency_id')
    def _compute_is_counter_currency(self):
        for journal in self:
            counter = journal.company_id.counter_currency_id
            if counter and journal.currency_id == counter:
                journal.is_counter_currency = True
            elif journal.currency_id and journal.currency_id != journal.company_id.currency_id:
                journal.is_counter_currency = True
            else:
                journal.is_counter_currency = False

    @api.model
    def provision_dual_currency_journals(self, company_id):
        """
        Auto-provisions dual-currency liquidity accounts (5300xx series),
        POS cash and digital journals (CSHL, CSHU, WSHL, WSHU, PETU, PETL),
        and corresponding POS payment methods for the specified company.
        """
        company = self.env['res.company'].browse(
            company_id.id if hasattr(company_id, 'id') else company_id
        )
        if not company.exists():
            return False

        # Set target company context for proper model defaults and company_dependent fields
        self = self.with_company(company)

        # 1. Resolve and activate Base & Counter currencies (USD / LBP)
        usd_curr = self.env['res.currency'].search([('name', '=', 'USD')], limit=1)
        lbp_curr = self.env['res.currency'].search([('name', '=', 'LBP')], limit=1)

        base_curr = company.currency_id
        counter_curr = company.counter_currency_id

        if not counter_curr:
            if base_curr == usd_curr and lbp_curr:
                counter_curr = lbp_curr
            elif base_curr == lbp_curr and usd_curr:
                counter_curr = usd_curr
            elif lbp_curr:
                counter_curr = lbp_curr
            company.counter_currency_id = counter_curr

        if usd_curr and not usd_curr.active:
            usd_curr.active = True
        if lbp_curr and not lbp_curr.active:
            lbp_curr.active = True

        # 2. Define provisioning specifications for Accounts & Journals
        provision_specs = [
            {
                'journal_name': 'POS Cash LBP',
                'code': 'CSHL',
                'type': 'cash',
                'currency': lbp_curr,
                'account_code': '530001',
                'account_name': 'POS Cash LBP',
                'is_pos_till': True,
                'is_petty_cash': False,
                'pos_payment_name': 'Cash (LBP)',
            },
            {
                'journal_name': 'POS Cash USD',
                'code': 'CSHU',
                'type': 'cash',
                'currency': usd_curr,
                'account_code': '530002',
                'account_name': 'POS Cash USD',
                'is_pos_till': True,
                'is_petty_cash': False,
                'pos_payment_name': 'Cash (USD)',
            },
            {
                'journal_name': 'Whish Money LBP',
                'code': 'WSHL',
                'type': 'bank',
                'currency': lbp_curr,
                'account_code': '530003',
                'account_name': 'Whish Money LBP',
                'is_pos_till': False,
                'is_petty_cash': False,
                'pos_payment_name': 'Whish (LBP)',
            },
            {
                'journal_name': 'Whish Money USD',
                'code': 'WSHU',
                'type': 'bank',
                'currency': usd_curr,
                'account_code': '530004',
                'account_name': 'Whish Money USD',
                'is_pos_till': False,
                'is_petty_cash': False,
                'pos_payment_name': 'Whish (USD)',
            },
            {
                'journal_name': 'Petty Cash Safe (USD)',
                'code': 'PETU',
                'type': 'cash',
                'currency': usd_curr,
                'account_code': '530005',
                'account_name': 'Petty Cash Safe (USD)',
                'is_pos_till': False,
                'is_petty_cash': True,
                'pos_payment_name': False,
            },
            {
                'journal_name': 'Petty Cash Safe (LBP)',
                'code': 'PETL',
                'type': 'cash',
                'currency': lbp_curr,
                'account_code': '530006',
                'account_name': 'Petty Cash Safe (LBP)',
                'is_pos_till': False,
                'is_petty_cash': True,
                'pos_payment_name': False,
            },
        ]

        Account = self.env['account.account'].with_company(company)
        Journal = self.env['account.journal'].with_company(company)
        PaymentMethod = self.env['pos.payment.method'].with_company(company)
        MoveLine = self.env['account.move.line'].with_company(company)

        for spec in provision_specs:
            curr = spec['currency']
            account_currency_id = curr.id if curr and curr != company.currency_id else False
            journal_currency_id = curr.id if curr and curr != company.currency_id else False

            # Check if journal already exists for this company
            journal = Journal.search([
                ('code', '=', spec['code']),
                ('company_id', '=', company.id),
            ], limit=1)

            # A. Resolve or Provision Account
            # Note: In Odoo 18, asset_cash accounts strictly CANNOT be shared between companies (len(company_ids) == 1).
            # Accounts in branch/child companies cannot share duplicate codes with their parent company.
            account = False
            if journal and journal.default_account_id:
                account = journal.default_account_id

            if not account:
                account = Account.search([
                    ('code', '=', spec['account_code']),
                    ('company_ids', 'in', [company.id]),
                ], limit=1)

            if not account:
                account = Account.search([
                    ('name', '=', spec['account_name']),
                    ('company_ids', 'in', [company.id]),
                    ('account_type', '=', 'asset_cash'),
                ], limit=1)

            if not account:
                target_code = Account._search_new_account_code(spec['account_code'], cache={})
                account = Account.create({
                    'name': spec['account_name'],
                    'code': target_code,
                    'account_type': 'asset_cash',
                    'currency_id': account_currency_id,
                    'company_ids': [Command.set([company.id])],
                    'reconcile': False,
                })
            else:
                has_moves = MoveLine.search_count([('account_id', '=', account.id)]) > 0
                vals_to_update = {}
                if not has_moves and account_currency_id and account.currency_id.id != account_currency_id:
                    vals_to_update['currency_id'] = account_currency_id
                if not has_moves and account.account_type != 'asset_cash':
                    vals_to_update['account_type'] = 'asset_cash'
                if vals_to_update:
                    try:
                        account.write(vals_to_update)
                    except Exception as e:
                        _logger.warning("Could not update account %s for company %s: %s", account.code, company.name, str(e))

            # B. Provision Journal (CSHL, CSHU, WSHL, WSHU, PETU, PETL)
            if not journal:
                journal = Journal.create({
                    'name': spec['journal_name'],
                    'code': spec['code'],
                    'type': spec['type'],
                    'currency_id': journal_currency_id,
                    'default_account_id': account.id,
                    'company_id': company.id,
                    'is_pos_till': spec['is_pos_till'],
                    'is_petty_cash': spec['is_petty_cash'],
                })
            else:
                update_vals = {}
                if not journal.default_account_id:
                    update_vals['default_account_id'] = account.id
                if journal.is_pos_till != spec['is_pos_till']:
                    update_vals['is_pos_till'] = spec['is_pos_till']
                if journal.is_petty_cash != spec['is_petty_cash']:
                    update_vals['is_petty_cash'] = spec['is_petty_cash']
                if journal_currency_id and journal.currency_id.id != journal_currency_id:
                    update_vals['currency_id'] = journal_currency_id
                if update_vals:
                    journal.write(update_vals)

            # C. Provision POS Payment Method if applicable
            pos_payment_name = spec.get('pos_payment_name')
            if pos_payment_name:
                pm = PaymentMethod.search([
                    ('journal_id', '=', journal.id),
                    ('company_id', '=', company.id),
                ], limit=1)

                if not pm:
                    pm = PaymentMethod.search([
                        ('name', '=', pos_payment_name),
                        ('company_id', '=', company.id),
                    ], limit=1)

                if not pm:
                    PaymentMethod.create({
                        'name': pos_payment_name,
                        'journal_id': journal.id,
                        'company_id': company.id,
                    })
                elif not pm.journal_id:
                    pm.write({'journal_id': journal.id})

        return True
