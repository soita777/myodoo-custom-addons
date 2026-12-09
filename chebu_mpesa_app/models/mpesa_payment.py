from odoo import api, fields, models, _


class ChebuMpesaPayment(models.Model):
    _name = 'chebu.mpesa.payment'
    _description = 'M-Pesa Payment'
    _inherit = ['mail.thread', 'mail.activity.mixin']

    name = fields.Char(string='Payment Reference', required=True, copy=False, default='New', index=True, tracking=True)
    customer_reference = fields.Char(
        string='Customer Reference',
        copy=False,
        index=True,
        help='The customer, invoice, account, or order reference associated with this payment.',
    )
    partner_id = fields.Many2one('res.partner', string='Customer', index=True, tracking=True)
    mode_of_payment = fields.Selection([
        ('mpesa', 'M-Pesa'),
        ('cash', 'Cash'),
        ('bank_transfer', 'Bank Transfer'),
        ('card', 'Card'),
        ('other', 'Other'),
    ], string='Mode of Payment', default='mpesa', required=True, index=True)
    amount = fields.Float(string='Amount (KES)', required=True, tracking=True)
    currency_id = fields.Many2one('res.currency', string='Currency', default=lambda self: self.env.ref('base.KES'))
    phone_number = fields.Char(string='Phone Number', required=True, tracking=True)
    status = fields.Selection([
        ('draft', 'Draft'),
        ('pending', 'Pending'),
        ('success', 'Success'),
        ('failed', 'Failed'),
    ], string='Status', default='draft', index=True, tracking=True, required=True)
    cashier_id = fields.Many2one(
        'res.users', string='Cashier', default=lambda self: self.env.user,
        tracking=True, index=True, help='Cashier responsible for recording and following up this payment.',
    )
    submitted_by_id = fields.Many2one('res.users', string='Submitted By', readonly=True, copy=False, tracking=True)
    submitted_at = fields.Datetime(string='Submitted At', readonly=True, copy=False, tracking=True)
    processed_by_id = fields.Many2one('res.users', string='Processed By', readonly=True, copy=False, tracking=True)
    processed_at = fields.Datetime(string='Processed At', readonly=True, copy=False, tracking=True)
    transaction_id = fields.Char(string='Transaction ID', copy=False, index=True, tracking=True)
    response_message = fields.Text(string='Response Message')
    company_id = fields.Many2one('res.company', string='Company', default=lambda self: self.env.company)

    def _log_workflow_action(self, description):
        for payment in self:
            payment.message_post(body=description, message_type='comment', subtype_xmlid='mail.mt_note')

    def action_submit(self):
        for payment in self:
            if payment.status != 'draft':
                continue
            payment.write({
                'status': 'pending',
                'submitted_by_id': self.env.user.id,
                'submitted_at': fields.Datetime.now(),
            })
            payment._log_workflow_action(_('Payment submitted for processing by %s.') % self.env.user.name)
        return True

    def action_mark_success(self):
        for payment in self:
            if payment.status != 'pending':
                continue
            payment.write({
                'status': 'success',
                'processed_by_id': self.env.user.id,
                'processed_at': fields.Datetime.now(),
            })
            payment._log_workflow_action(_('Payment marked successful by %s.') % self.env.user.name)
        return True

    def action_mark_failed(self):
        for payment in self:
            if payment.status != 'pending':
                continue
            payment.write({
                'status': 'failed',
                'processed_by_id': self.env.user.id,
                'processed_at': fields.Datetime.now(),
            })
            payment._log_workflow_action(_('Payment marked failed by %s.') % self.env.user.name)
        return True

    def action_retry(self):
        for payment in self:
            if payment.status != 'failed':
                continue
            payment.write({'status': 'pending', 'processed_by_id': False, 'processed_at': False})
            payment._log_workflow_action(_('Payment returned to pending by %s.') % self.env.user.name)
        return True

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', 'New') == 'New':
                vals['name'] = self.env['ir.sequence'].sudo().next_by_code('chebu.mpesa.payment') or 'MPESA'
        return super().create(vals_list)
