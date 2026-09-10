from odoo import api, fields, models

class AccountReclassifyWizard(models.TransientModel):
    _name = 'account.reclassify.wizard'
    _description = 'Force Reclassify Account Wizard'

    account_id = fields.Many2one(
        'account.account',
        string='Destination Account',
        required=True,
        domain="[('deprecated', '=', False)]"
    )

    def action_apply_reclassify(self):
        self.ensure_one()
        active_ids = self.env.context.get('active_ids', [])
        active_model = self.env.context.get('active_model', 'account.move.line')
        if active_model == 'account.move':
            moves = self.env['account.move'].browse(active_ids)
            move_lines = moves.mapped('line_ids')
        else:
            move_lines = self.env['account.move.line'].browse(active_ids)
        if move_lines and self.account_id:
            move_lines.action_force_update_account(self.account_id)
        return {'type': 'ir.actions.act_window_close'}
