from odoo import models, fields, api, Command

class PosSession(models.Model):
    _inherit = 'pos.session'

    opening_cash_base = fields.Float(string='Opening Cash (Base)')
    opening_cash_counter = fields.Float(string='Opening Cash (Counter)')
    closing_cash_base = fields.Float(string='Closing Cash (Base)')
    closing_cash_counter = fields.Float(string='Closing Cash (Counter)')
    expected_cash_base = fields.Float(string='Expected Cash (Base)', compute='_compute_expected_cash_split')
    expected_cash_counter = fields.Float(string='Expected Cash (Counter)', compute='_compute_expected_cash_split')

    @api.depends('order_ids', 'opening_cash_base', 'opening_cash_counter')
    def _compute_expected_cash_split(self):
        for session in self:
            cash_payments = session.order_ids.payment_ids.filtered(lambda p: p.payment_method_id.type == 'cash')
            total_paid_base = sum(cash_payments.mapped('paid_amount_base'))
            total_change_base = sum(cash_payments.mapped('change_base'))
            total_paid_counter = sum(cash_payments.mapped('paid_amount_counter'))
            total_change_counter = sum(cash_payments.mapped('change_counter'))

            outbound_payments = self.env['account.payment'].search([
                ('pos_session_id', '=', session.id),
                ('payment_type', '=', 'outbound'),
                ('state', 'in', ('posted', 'paid'))
            ])
            outbound_base = sum(outbound_payments.filtered(lambda p: p.currency_id == session.company_id.currency_id).mapped('amount'))
            outbound_counter = sum(outbound_payments.filtered(lambda p: p.currency_id == session.config_id.counter_currency_id).mapped('amount'))

            session.expected_cash_base = session.opening_cash_base + total_paid_base - total_change_base - outbound_base
            session.expected_cash_counter = session.opening_cash_counter + total_paid_counter - total_change_counter - outbound_counter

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
        has_dual = any(p.paid_amount_counter or p.change_counter for p in cash_payments)
        if not has_dual:
            return super()._create_cash_statement_lines_and_cash_move_lines(data)

        MoveLine = data.get('MoveLine')
        combine_cash_statement_line_vals = []
        combine_cash_receivable_vals = []
        
        cash_payment_methods = session.payment_method_ids.filtered(lambda pm: pm.type == 'cash')
        for payment_method in cash_payment_methods:
            pm_payments = cash_payments.filtered(lambda p: p.payment_method_id == payment_method)
            if not pm_payments:
                continue
            
            total_paid_base = sum(pm_payments.mapped('paid_amount_base'))
            total_change_base = sum(pm_payments.mapped('change_base'))
            net_base = total_paid_base - total_change_base
            
            total_paid_counter = sum(pm_payments.mapped('paid_amount_counter'))
            total_change_counter = sum(pm_payments.mapped('change_counter'))
            net_counter = total_paid_counter - total_change_counter

            if not session.currency_id.is_zero(net_base):
                combine_cash_statement_line_vals.append({
                    'date': fields.Date.context_today(session),
                    'amount': net_base,
                    'payment_ref': session.name,
                    'pos_session_id': session.id,
                    'journal_id': payment_method.journal_id.id,
                    'counterpart_account_id': session._get_receivable_account(payment_method).id,
                })
                combine_cash_receivable_vals.append(session._get_combine_receivable_vals(
                    payment_method,
                    net_base,
                    net_base
                ))
            
            if not counter_currency.is_zero(net_counter):
                net_counter_in_base = counter_currency._convert(
                    net_counter,
                    session.currency_id,
                    session.company_id,
                    fields.Date.context_today(session)
                )
                
                combine_cash_statement_line_vals.append({
                    'date': fields.Date.context_today(session),
                    'amount': net_counter_in_base,
                    'payment_ref': f"{session.name} ({counter_currency.name})",
                    'pos_session_id': session.id,
                    'journal_id': payment_method.journal_id.id,
                    'foreign_currency_id': counter_currency.id,
                    'amount_currency': net_counter,
                    'counterpart_account_id': session._get_receivable_account(payment_method).id,
                })
                combine_cash_receivable_vals.append(session._get_combine_receivable_vals(
                    payment_method,
                    net_counter_in_base,
                    net_counter_in_base
                ))

        BankStatementLine = self.env['account.bank.statement.line']
        combine_cash_statement_lines = BankStatementLine.create(combine_cash_statement_line_vals).mapped('move_id.line_ids').filtered(lambda line: line.account_id.account_type == 'asset_receivable')
        combine_cash_receivable_lines = MoveLine.create(combine_cash_receivable_vals)
        
        data.update({
            'split_cash_statement_lines': self.env['account.move.line'],
            'combine_cash_statement_lines': combine_cash_statement_lines,
            'split_cash_receivable_lines': self.env['account.move.line'],
            'combine_cash_receivable_lines': combine_cash_receivable_lines
        })
        return data

    def set_opening_control_split(self, cashbox_value, notes, opening_cash_base, opening_cash_counter):
        self.ensure_one()
        self.opening_cash_base = opening_cash_base
        self.opening_cash_counter = opening_cash_counter
        self.set_opening_control(cashbox_value, notes)

    def post_closing_cash_details_split(self, counted_cash, closing_cash_base, closing_cash_counter):
        self.ensure_one()
        self.closing_cash_base = closing_cash_base
        self.closing_cash_counter = closing_cash_counter
        return self.post_closing_cash_details(counted_cash)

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


    def get_closing_control_data(self):
        res = super().get_closing_control_data()
        session = self
        counter_currency = session.config_id.counter_currency_id
        if counter_currency:
            rate = 1.0 / counter_currency.rate if counter_currency.rate else 1.0
            res.update({
                'counter_currency': {
                    'id': counter_currency.id,
                    'name': counter_currency.name,
                    'symbol': counter_currency.symbol or counter_currency.name,
                },
                'expected_cash_base': session.expected_cash_base,
                'expected_cash_counter': session.expected_cash_counter,
                'exchange_rate': rate,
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
            'expected_cash_base', 'expected_cash_counter'
        ]
        return fields_list
