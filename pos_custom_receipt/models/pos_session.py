from odoo import models, fields, api, Command, _

class PosSession(models.Model):
    _inherit = 'pos.session'

    opening_cash_base = fields.Float(string='Opening Cash (Base)')
    opening_cash_counter = fields.Float(string='Opening Cash (Counter)')
    closing_cash_base = fields.Float(string='Closing Cash (Base)')
    closing_cash_counter = fields.Float(string='Closing Cash (Counter)')
    expected_cash_base = fields.Float(string='Expected Cash (Base)', compute='_compute_expected_cash_split')
    expected_cash_counter = fields.Float(string='Expected Cash (Counter)', compute='_compute_expected_cash_split')
    cash_difference_base = fields.Float(string='Cash Difference (Base)', compute='_compute_cash_difference_split')
    cash_difference_counter = fields.Float(string='Cash Difference (Counter)', compute='_compute_cash_difference_split')

    @api.depends('order_ids', 'opening_cash_base', 'opening_cash_counter')
    def _compute_expected_cash_split(self):
        for session in self:
            cash_payments = session.order_ids.payment_ids.filtered(lambda p: p.payment_method_id.type == 'cash')
            counter_currency = session.config_id.counter_currency_id or session.company_id.counter_currency_id
            session_date = session.start_at.date() if session.start_at else fields.Date.context_today(session)
            if counter_currency and session.company_id.currency_id:
                rate = self.env['res.currency']._get_conversion_rate(
                    from_currency=counter_currency,
                    to_currency=session.company_id.currency_id,
                    company=session.company_id,
                    date=session_date
                ) or 89500.0
            else:
                rate = session.company_id.counter_currency_rate or 89500.0

            total_paid_base = 0.0
            total_change_base = 0.0
            total_paid_counter = 0.0
            total_change_counter = 0.0

            for p in cash_payments:
                is_counter = (
                    p.is_lbp or 
                    p.paid_currency_id == counter_currency or 
                    getattr(p.payment_method_id, 'is_counter_currency', False) or 
                    (p.payment_method_id.journal_id.currency_id and p.payment_method_id.journal_id.currency_id != session.company_id.currency_id)
                )
                if is_counter:
                    c_paid = p.amount_paid_native or p.paid_amount_counter
                    if not c_paid and p.amount:
                        c_paid = p.amount / rate if session.company_id.currency_id.name == 'LBP' else p.amount * rate
                    total_paid_counter += c_paid
                    total_change_counter += p.change_counter
                else:
                    b_paid = p.amount_converted_base or p.paid_amount_base or p.amount
                    total_paid_base += b_paid
                    total_change_base += p.change_base

            outbound_payments = self.env['account.payment'].search([
                ('pos_session_id', '=', session.id),
                ('payment_type', '=', 'outbound'),
                ('state', 'in', ('posted', 'paid'))
            ])
            expense_lines = self.env['quick.expense.payment.line'].search([
                ('pos_session_id', '=', session.id),
                ('expense_id.state', '=', 'posted')
            ]) if 'quick.expense.payment.line' in self.env else self.env['account.move.line']

            outbound_base = sum(outbound_payments.filtered(lambda p: p.currency_id == session.company_id.currency_id).mapped('amount')) + \
                            sum(expense_lines.filtered(lambda l: l.payment_currency_id == session.company_id.currency_id).mapped('amount'))
            outbound_counter = sum(outbound_payments.filtered(lambda p: p.currency_id == counter_currency).mapped('amount')) + \
                               sum(expense_lines.filtered(lambda l: l.payment_currency_id == counter_currency).mapped('amount'))

            session.expected_cash_base = session.opening_cash_base + total_paid_base - total_change_base - outbound_base
            session.expected_cash_counter = session.opening_cash_counter + total_paid_counter - total_change_counter - outbound_counter

    @api.depends('closing_cash_base', 'expected_cash_base', 'closing_cash_counter', 'expected_cash_counter')
    def _compute_cash_difference_split(self):
        for session in self:
            session.cash_difference_base = session.closing_cash_base - session.expected_cash_base
            session.cash_difference_counter = session.closing_cash_counter - session.expected_cash_counter

    def _get_counter_cash_account(self, currency, mode='pos'):
        company = self.env.company
        target_code = False
        if mode == 'pos':
            if currency.name == 'LBP':
                target_code = '530001'
            elif currency.name == 'USD':
                target_code = '530002'
        else:
            if currency.name == 'USD':
                target_code = '530005'
            elif currency.name == 'LBP':
                target_code = '530006'

        if target_code:
            account = self.env['account.account'].search([
                ('code', '=', target_code),
                ('company_ids', 'in', company.id)
            ], limit=1)
            if account:
                return account

        name = f"Cash {currency.name} ({'POS' if mode == 'pos' else 'Main'})"
        account = self.env['account.account'].search([
            ('name', '=', name),
            ('company_ids', 'in', company.id)
        ], limit=1)
        if not account:
            base_code = '53000'
            code = base_code
            for i in range(3, 100):
                test_code = f"5300{i:02d}"
                if not self.env['account.account'].search([('code', '=', test_code), ('company_ids', 'in', company.id)], limit=1):
                    code = test_code
                    break
            account = self.env['account.account'].create({
                'name': name,
                'code': code,
                'account_type': 'asset_cash',
                'currency_id': currency.id,
                'company_ids': [Command.link(company.id)],
            })
        return account

    def _create_cash_statement_lines_and_cash_move_lines(self, data):
        session = self
        counter_currency = session.config_id.counter_currency_id
        if not counter_currency:
            return super()._create_cash_statement_lines_and_cash_move_lines(data)

        cash_payments = session.order_ids.payment_ids.filtered(lambda p: p.payment_method_id.type == 'cash')
        has_dual = any(
            p.paid_amount_counter or p.change_counter or p.is_lbp or
            getattr(p.payment_method_id, 'is_counter_currency', False) or
            (p.payment_method_id.journal_id.currency_id and p.payment_method_id.journal_id.currency_id != session.company_id.currency_id)
            for p in cash_payments
        )
        if not has_dual:
            return super()._create_cash_statement_lines_and_cash_move_lines(data)

        if not session.move_id:
            account_move = self.env['account.move'].create({
                'journal_id': session.config_id.journal_id.id,
                'date': fields.Date.context_today(session),
                'ref': session.name,
            })
            session.write({'move_id': account_move.id})

        MoveLine = data.get('MoveLine') or self.env['account.move.line'].with_context(check_move_validity=False, skip_invoice_sync=True)
        combine_cash_statement_line_vals = []
        combine_cash_receivable_vals = []
        
        cash_payment_methods = session.payment_method_ids.filtered(lambda pm: pm.type == 'cash')
        for payment_method in cash_payment_methods:
            pm_payments = cash_payments.filtered(lambda p: p.payment_method_id == payment_method)
            if not pm_payments:
                continue
            
            is_counter_pm = getattr(payment_method, 'is_counter_currency', False) or (payment_method.journal_id.currency_id and payment_method.journal_id.currency_id != session.company_id.currency_id)
            if is_counter_pm:
                total_paid_counter = sum(p.amount_paid_native or p.paid_amount_counter for p in pm_payments)
                total_change_counter = sum(p.change_counter for p in pm_payments)
                net_counter = total_paid_counter - total_change_counter
                net_base = sum(p.amount_converted_base or p.amount for p in pm_payments)

                if not counter_currency.is_zero(net_counter):
                    st_vals = {
                        'date': fields.Date.context_today(session),
                        'amount': net_counter,
                        'payment_ref': f"{session.name} ({payment_method.name})",
                        'pos_session_id': session.id,
                        'journal_id': payment_method.journal_id.id,
                        'counterpart_account_id': session._get_receivable_account(payment_method).id,
                    }
                    if payment_method.journal_id.currency_id and payment_method.journal_id.currency_id != counter_currency:
                        st_vals['foreign_currency_id'] = counter_currency.id
                        st_vals['amount_currency'] = net_counter
                    combine_cash_statement_line_vals.append(st_vals)
                    combine_cash_receivable_vals.append(session._get_combine_receivable_vals(
                        payment_method,
                        net_base,
                        net_base
                    ))
            else:
                total_paid_base = sum(p.amount_converted_base or p.paid_amount_base or p.amount for p in pm_payments)
                total_change_base = sum(p.change_base for p in pm_payments)
                net_base = total_paid_base - total_change_base

                if not session.currency_id.is_zero(net_base):
                    combine_cash_statement_line_vals.append({
                        'date': fields.Date.context_today(session),
                        'amount': net_base,
                        'payment_ref': f"{session.name} ({payment_method.name})",
                        'pos_session_id': session.id,
                        'journal_id': payment_method.journal_id.id,
                        'counterpart_account_id': session._get_receivable_account(payment_method).id,
                    })
                    combine_cash_receivable_vals.append(session._get_combine_receivable_vals(
                        payment_method,
                        net_base,
                        net_base
                    ))

        BankStatementLine = self.env['account.bank.statement.line']
        with self.env.cr.savepoint():
            combine_cash_statement_lines = BankStatementLine.create(combine_cash_statement_line_vals).mapped('move_id.line_ids').filtered(lambda line: line.account_id.account_type == 'asset_receivable')
            combine_cash_receivable_lines = MoveLine.create(combine_cash_receivable_vals)
        
        data.update({
            'split_cash_statement_lines': self.env['account.move.line'],
            'combine_cash_statement_lines': combine_cash_statement_lines,
            'split_cash_receivable_lines': self.env['account.move.line'],
            'combine_cash_receivable_lines': combine_cash_receivable_lines
        })
        return data

    def _post_statement_difference(self, amount):
        session = self
        counter_currency = session.config_id.counter_currency_id or session.company_id.counter_currency_id
        if not counter_currency:
            return super()._post_statement_difference(amount)

        BankStatementLine = self.env['account.bank.statement.line']
        session_date = session.start_at.date() if session.start_at else fields.Date.context_today(session)
        if counter_currency and session.company_id.currency_id:
            rate = self.env['res.currency']._get_conversion_rate(
                from_currency=counter_currency,
                to_currency=session.company_id.currency_id,
                company=session.company_id,
                date=session_date
            ) or 89500.0
        else:
            rate = session.company_id.counter_currency_rate or 89500.0

        with self.env.cr.savepoint():
            # 1. Base Cash Difference
            if session.cash_difference_base and not session.currency_id.is_zero(session.cash_difference_base):
                base_journal = session.cash_journal_id
                diff_base = session.cash_difference_base
                account_id = base_journal.loss_account_id.id if diff_base < 0 else base_journal.profit_account_id.id
                if account_id:
                    st_line = BankStatementLine.create({
                        'journal_id': base_journal.id,
                        'amount': diff_base,
                        'date': session.statement_line_ids.sorted()[-1:].date or fields.Date.context_today(session),
                        'pos_session_id': session.id,
                        'payment_ref': _("Cash difference (Base) - closing"),
                        'counterpart_account_id': account_id,
                    })
                    if st_line and hasattr(st_line, 'move_id') and st_line.move_id:
                        st_line.move_id.message_post(body=_("Related Session: %s", session._get_html_link()))

            # 2. Counter Cash Difference (USD)
            if session.cash_difference_counter and not counter_currency.is_zero(session.cash_difference_counter):
                counter_pms = session.payment_method_ids.filtered(
                    lambda pm: pm.type == 'cash' and (
                        getattr(pm, 'is_counter_currency', False) or
                        (pm.journal_id.currency_id and pm.journal_id.currency_id == counter_currency) or
                        (pm.payment_currency_id and pm.payment_currency_id == counter_currency)
                    )
                )
                counter_journal = counter_pms[:1].journal_id if counter_pms else False
                if not counter_journal:
                    counter_journal = self.env['account.journal'].search([
                        ('company_id', '=', session.company_id.id),
                        ('type', '=', 'cash'),
                        ('currency_id', '=', counter_currency.id),
                    ], limit=1)
                
                if counter_journal:
                    diff_counter = session.cash_difference_counter
                    account_id = counter_journal.loss_account_id.id if diff_counter < 0 else counter_journal.profit_account_id.id
                    if account_id:
                        st_vals = {
                            'journal_id': counter_journal.id,
                            'amount': diff_counter,
                            'date': session.statement_line_ids.sorted()[-1:].date or fields.Date.context_today(session),
                            'pos_session_id': session.id,
                            'payment_ref': _("Cash difference (Counter) - closing"),
                            'counterpart_account_id': account_id,
                        }
                        if counter_journal.currency_id and counter_journal.currency_id != counter_currency:
                            st_vals['foreign_currency_id'] = counter_currency.id
                            st_vals['amount_currency'] = diff_counter
                        st_line = BankStatementLine.create(st_vals)
                        if st_line and hasattr(st_line, 'move_id') and st_line.move_id:
                            for ml in st_line.move_id.line_ids:
                                if ml.currency_id != counter_currency:
                                    ml.currency_id = counter_currency.id
                            st_line.move_id.message_post(body=_("Related Session: %s", session._get_html_link()))

    def set_opening_control_split(self, cashbox_value=0.0, notes='', opening_cash_base=0.0, opening_cash_counter=0.0, **kwargs):
        self.ensure_one()
        self.opening_cash_base = opening_cash_base or kwargs.get('opening_cash_base', 0.0)
        self.opening_cash_counter = opening_cash_counter or kwargs.get('opening_cash_counter', 0.0)
        self.set_opening_control(cashbox_value, notes)

    def post_closing_cash_details_split(self, *args, **kwargs):
        self.ensure_one()
        counted_cash_per_method = kwargs.get('counted_cash_per_method') or {}
        for arg in args:
            if isinstance(arg, dict):
                counted_cash_per_method.update(arg)

        counter_currency = self.config_id.counter_currency_id or self.company_id.counter_currency_id
        session_date = self.start_at.date() if self.start_at else fields.Date.context_today(self)
        if counter_currency and self.company_id.currency_id:
            rate = self.env['res.currency']._get_conversion_rate(
                from_currency=counter_currency,
                to_currency=self.company_id.currency_id,
                company=self.company_id,
                date=session_date
            ) or 89500.0
        else:
            rate = self.company_id.counter_currency_rate or 89500.0

        cash_pms = self.payment_method_ids.filtered(lambda pm: pm.type == 'cash')
        if counted_cash_per_method:
            for pm in cash_pms:
                is_counter = bool(
                    getattr(pm, 'is_counter_currency', False) or
                    (pm.journal_id.currency_id and pm.journal_id.currency_id == counter_currency) or
                    (pm.payment_currency_id and pm.payment_currency_id == counter_currency)
                )
                val = counted_cash_per_method.get(pm.id)
                if val is None:
                    val = counted_cash_per_method.get(str(pm.id))
                if val is None:
                    val = counted_cash_per_method.get(pm.journal_id.id)
                if val is None:
                    val = counted_cash_per_method.get(str(pm.journal_id.id))

                if val is not None:
                    if is_counter:
                        self.closing_cash_counter = float(val)
                    else:
                        self.closing_cash_base = float(val)
                else:
                    if is_counter and not self.closing_cash_counter:
                        self.closing_cash_counter = self.expected_cash_counter
                    elif not is_counter and not self.closing_cash_base:
                        self.closing_cash_base = self.expected_cash_base
        else:
            closing_cash_base = kwargs.get('closing_cash_base')
            if closing_cash_base is None and len(args) > 1 and not isinstance(args[1], dict):
                closing_cash_base = args[1]
            closing_cash_counter = kwargs.get('closing_cash_counter')
            if closing_cash_counter is None and len(args) > 2 and not isinstance(args[2], dict):
                closing_cash_counter = args[2]

            if closing_cash_base is not None:
                self.closing_cash_base = float(closing_cash_base)
            elif not self.closing_cash_base and self.expected_cash_base:
                self.closing_cash_base = self.expected_cash_base

            if closing_cash_counter is not None:
                self.closing_cash_counter = float(closing_cash_counter)
            elif not self.closing_cash_counter and self.expected_cash_counter:
                self.closing_cash_counter = self.expected_cash_counter

        # Calculate total counted cash in base currency
        total_counted = self.closing_cash_base
        if counter_currency and self.closing_cash_counter:
            if self.company_id.currency_id.name == 'LBP':
                total_counted += self.closing_cash_counter * rate
            else:
                total_counted += self.closing_cash_counter / rate

        counted_cash = kwargs.get('counted_cash')
        if counted_cash is None and len(args) > 0 and not isinstance(args[0], dict):
            counted_cash = args[0]
        if counted_cash is None:
            counted_cash = total_counted

        return self.post_closing_cash_details(float(counted_cash or 0.0))

    def action_pos_session_open(self):
        res = super().action_pos_session_open()
        for session in self:
            if session.config_id.cash_control and not session.rescue:
                last_session = self.search([
                    ('config_id', '=', session.config_id.id),
                    ('id', '!=', session.id),
                    ('state', '=', 'closed')
                ], order='id desc', limit=1)
                if last_session:
                    session.opening_cash_base = last_session.closing_cash_base
                    session.opening_cash_counter = last_session.closing_cash_counter
        return res

    def action_pos_session_closing_control(self, balancing_account=False, amount_to_balance=0, bank_payment_method_diffs=None):
        for session in self:
            if session.config_id.cash_control:
                if not session.closing_cash_counter and session.expected_cash_counter:
                    session.closing_cash_counter = session.expected_cash_counter
                if not session.closing_cash_base and session.expected_cash_base:
                    session.closing_cash_base = session.expected_cash_base
        res = super().action_pos_session_closing_control(
            balancing_account=balancing_account,
            amount_to_balance=amount_to_balance,
            bank_payment_method_diffs=bank_payment_method_diffs
        )
        for session in self:
            if session.state != 'closed' and not isinstance(res, dict):
                session.write({'state': 'closed'})
        return res

    def get_closing_control_data(self):
        res = super().get_closing_control_data()
        session = self
        counter_currency = session.config_id.counter_currency_id or session.company_id.counter_currency_id
        session_date = session.start_at.date() if session.start_at else fields.Date.context_today(session)
        if counter_currency and session.company_id.currency_id:
            rate = self.env['res.currency']._get_conversion_rate(
                from_currency=counter_currency,
                to_currency=session.company_id.currency_id,
                company=session.company_id,
                date=session_date
            ) or 89500.0
        else:
            rate = session.company_id.counter_currency_rate or 89500.0
        orders = session._get_closed_orders()
        cash_payments = orders.payment_ids.filtered(lambda p: p.payment_method_id.type == 'cash')

        # Calculate payments collected in session
        paid_base = sum(p.amount_converted_base or p.paid_amount_base or p.amount for p in cash_payments.filtered(
            lambda p: not (p.is_lbp or (counter_currency and p.paid_currency_id == counter_currency))
        ))
        change_base = sum(p.change_base for p in cash_payments.filtered(
            lambda p: not (p.is_lbp or (counter_currency and p.paid_currency_id == counter_currency))
        ))

        paid_counter = sum(p.amount_paid_native or p.paid_amount_counter for p in cash_payments.filtered(
            lambda p: p.is_lbp or (counter_currency and p.paid_currency_id == counter_currency)
        ))
        change_counter = sum(p.change_counter for p in cash_payments.filtered(
            lambda p: p.is_lbp or (counter_currency and p.paid_currency_id == counter_currency)
        ))

        outbound_payments = self.env['account.payment'].search([
            ('pos_session_id', '=', session.id),
            ('payment_type', '=', 'outbound'),
            ('state', 'in', ('posted', 'paid'))
        ])
        expense_lines = self.env['quick.expense.payment.line'].search([
            ('pos_session_id', '=', session.id),
            ('expense_id.state', '=', 'posted')
        ]) if 'quick.expense.payment.line' in self.env else self.env['account.move.line']

        outbound_base = sum(outbound_payments.filtered(lambda p: p.currency_id == session.company_id.currency_id).mapped('amount')) + \
                        sum(expense_lines.filtered(lambda l: l.payment_currency_id == session.company_id.currency_id).mapped('amount'))
        outbound_counter = (sum(outbound_payments.filtered(lambda p: p.currency_id == counter_currency).mapped('amount')) + \
                           sum(expense_lines.filtered(lambda l: l.payment_currency_id == counter_currency).mapped('amount'))) if counter_currency else 0.0

        # Build all_payment_methods iterating over ALL configured payment methods
        all_pm_list = []
        for pm in session.config_id.payment_method_ids:
            is_counter = bool(
                getattr(pm, 'is_counter_currency', False) or
                (pm.payment_currency_id and pm.payment_currency_id == counter_currency) or
                (pm.journal_id.currency_id and pm.journal_id.currency_id == counter_currency)
            )
            curr_symbol = (counter_currency.symbol or counter_currency.name or '$') if is_counter else (session.currency_id.symbol or session.currency_id.name or 'ل.ل')
            curr_name = counter_currency.name if is_counter else session.currency_id.name
            curr_id = counter_currency.id if is_counter else session.currency_id.id
            decimal_places = 2 if is_counter else (session.currency_id.decimal_places or 0)

            pm_payments = orders.payment_ids.filtered(lambda p: p.payment_method_id == pm)
            pm_num = len(pm_payments)

            if pm.type == 'cash':
                if is_counter:
                    net_paid = round(paid_counter - change_counter, 2)
                    opening = round(session.opening_cash_counter, 2)
                    outbound = round(outbound_counter, 2)
                    expected = round(session.expected_cash_counter, 2)
                else:
                    net_paid = round(paid_base - change_base, 2)
                    opening = round(session.opening_cash_base, 2)
                    outbound = round(outbound_base, 2)
                    expected = round(session.expected_cash_base, 2)
            else:
                if is_counter and counter_currency:
                    native_total = sum(p.amount_paid_native or p.paid_amount_counter for p in pm_payments)
                    if not native_total and pm_payments:
                        native_total = sum(p.amount / rate if session.company_id.currency_id.name == 'LBP' else p.amount * rate for p in pm_payments)
                    net_paid = round(native_total, 2)
                else:
                    net_paid = round(sum(pm_payments.mapped('amount')), 2)
                opening = 0.0
                outbound = 0.0
                expected = net_paid

            all_pm_list.append({
                'id': pm.id,
                'name': pm.name,
                'type': pm.type,
                'is_cash': pm.type == 'cash',
                'is_counter_currency': is_counter,
                'journal_id': {
                    'id': pm.journal_id.id,
                    'currency_id': {
                        'id': pm.journal_id.currency_id.id,
                        'name': pm.journal_id.currency_id.name,
                        'symbol': pm.journal_id.currency_id.symbol,
                    } if pm.journal_id.currency_id else False,
                } if pm.journal_id else False,
                'payment_currency_id': {
                    'id': curr_id,
                    'name': curr_name,
                    'symbol': curr_symbol,
                },
                'currency_id': curr_id,
                'currency_name': curr_name,
                'currency_symbol': curr_symbol,
                'decimal_places': decimal_places,
                'opening': opening,
                'payment_amount': net_paid,
                'outbound_amount': outbound,
                'expected_amount': expected,
                'amount': expected,
                'number': pm_num,
            })

        # Enhance non_cash_payment_methods WITHOUT filtering out pm.type == 'cash'
        enhanced_non_cash = []
        for pm_info in res.get('non_cash_payment_methods', []):
            pm = self.env['pos.payment.method'].browse(pm_info['id'])
            is_counter = bool(
                getattr(pm, 'is_counter_currency', False) or
                (pm.payment_currency_id and pm.payment_currency_id == counter_currency) or
                (pm.journal_id.currency_id and pm.journal_id.currency_id == counter_currency)
            )
            pm_info['is_counter_currency'] = is_counter
            pm_info['journal_id'] = {
                'id': pm.journal_id.id,
                'currency_id': {
                    'id': pm.journal_id.currency_id.id,
                    'name': pm.journal_id.currency_id.name,
                    'symbol': pm.journal_id.currency_id.symbol,
                } if pm.journal_id.currency_id else False,
            } if pm.journal_id else False
            pm_info['payment_currency_id'] = {
                'id': counter_currency.id if is_counter and counter_currency else session.currency_id.id,
                'name': counter_currency.name if is_counter and counter_currency else session.currency_id.name,
                'symbol': (counter_currency.symbol or counter_currency.name) if is_counter and counter_currency else (session.currency_id.symbol or session.currency_id.name),
            }
            pm_payments = orders.payment_ids.filtered(lambda p: p.payment_method_id == pm)
            if is_counter and counter_currency:
                native_total = sum(p.amount_paid_native or p.paid_amount_counter for p in pm_payments)
                if not native_total and pm_payments:
                    native_total = sum(p.amount / rate if session.company_id.currency_id.name == 'LBP' else p.amount * rate for p in pm_payments)
                pm_info['amount'] = round(native_total, 2)
                pm_info['currency_id'] = counter_currency.id
                pm_info['currency_name'] = counter_currency.name
                pm_info['currency_symbol'] = counter_currency.symbol or counter_currency.name
            else:
                pm_info['currency_id'] = session.currency_id.id
                pm_info['currency_name'] = session.currency_id.name
                pm_info['currency_symbol'] = session.currency_id.symbol or session.currency_id.name
            enhanced_non_cash.append(pm_info)

        res.update({
            'cash_payments_base': paid_base - change_base,
            'cash_payments_counter': paid_counter - change_counter,
            'outbound_cash_base': outbound_base,
            'outbound_cash_counter': outbound_counter,
            'all_payment_methods': all_pm_list,
            'non_cash_payment_methods': enhanced_non_cash,
        })
        if counter_currency:
            rate_val = session.company_id.counter_currency_rate or (1.0 / counter_currency.rate if counter_currency.rate else 1.0)
            res.update({
                'counter_currency': {
                    'id': counter_currency.id,
                    'name': counter_currency.name,
                    'symbol': counter_currency.symbol or counter_currency.name,
                },
                'expected_cash_base': session.expected_cash_base,
                'expected_cash_counter': session.expected_cash_counter,
                'cash_difference_base': session.cash_difference_base,
                'cash_difference_counter': session.cash_difference_counter,
                'exchange_rate': rate_val,
            })
        return res

    @api.model
    def _load_pos_data_fields(self, config_id):
        fields_list = super()._load_pos_data_fields(config_id)
        if not fields_list:
            fields_list = list(self._fields.keys())
        fields_list += [
            'opening_cash_base', 'opening_cash_counter',
            'closing_cash_base', 'closing_cash_counter',
            'expected_cash_base', 'expected_cash_counter',
            'cash_difference_base', 'cash_difference_counter'
        ]
        return list(set(fields_list))
