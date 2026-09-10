from odoo import api, fields, models

class AccountMove(models.Model):
    _inherit = 'account.move'

    def action_open_reclassify_wizard(self):
        return {
            'name': 'Force Update Account',
            'type': 'ir.actions.act_window',
            'res_model': 'account.reclassify.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {
                'active_model': 'account.move',
                'active_ids': self.ids,
            }
        }

class AccountMoveLine(models.Model):
    _inherit = 'account.move.line'

    def action_force_update_account(self, target_account):
        if not self or not target_account:
            return False
        account_id_int = target_account.id if isinstance(target_account, models.BaseModel) else int(target_account)
        self.env.cr.execute(
            "UPDATE account_move_line SET account_id = %s WHERE id IN %s",
            (account_id_int, tuple(self.ids))
        )
        self.invalidate_recordset(['account_id'])
        return True

    def write(self, vals):
        if 'account_id' in vals and not self.env.context.get('force_account_update'):
            target_account_id = vals['account_id']
            res = super(AccountMoveLine, self.with_context(
                check_move_validity=False,
                force_account_update=True,
                skip_account_move_synchronization=True
            )).write(vals)
            self.action_force_update_account(target_account_id)
            return res
        return super(AccountMoveLine, self).write(vals)
