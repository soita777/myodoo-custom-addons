from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError


class ChebuPosPaymentValidation(models.TransientModel):
    _name = "chebu.pos.payment.validation"
    _description = "Chebu POS Payment Validation"

    order_id = fields.Many2one("pos.order", required=True, readonly=True)
    verification_code = fields.Char(string="Cashier QR Code / Receipt Number", required=True)
    payment_method_id = fields.Many2one("pos.payment.method", string="Payment Method", required=True)
    customer_id = fields.Many2one(related="order_id.partner_id", readonly=True)
    order_amount_total = fields.Monetary(
        related="order_id.amount_total", currency_field="currency_id", readonly=True
    )
    currency_id = fields.Many2one(related="order_id.currency_id", readonly=True)
    order_line_ids = fields.One2many(related="order_id.lines", readonly=True)

    @api.onchange("verification_code")
    def _onchange_verification_code(self):
        self.order_id = False
        self.payment_method_id = False
        code = (self.verification_code or "").strip()
        if not code:
            return
        if not self.env.user.has_group("chebu_pos.group_chebu_pos_cashier"):
            raise AccessError(_("Only Chebu POS cashiers can look up receipt QR codes."))

        order_model = self.env["pos.order"].sudo()
        company_domain = [
            ("company_id", "in", self.env.user.company_ids.ids),
            ("chebu_register_type", "=", "sales"),
        ]
        code_domain = [
            "|",
            ("chebu_verification_code", "=", code),
            ("pos_reference", "=", code),
        ]
        orders = order_model.search(
            company_domain + [("chebu_payment_state", "=", "awaiting")] + code_domain,
            limit=2,
        )
        if not orders:
            paid_order = order_model.search(
                company_domain + [("chebu_payment_state", "=", "paid")] + code_domain,
                limit=1,
            )
            if paid_order:
                return {
                    "warning": {
                        "title": _("Payment Already Confirmed"),
                        "message": _("This receipt has already been paid."),
                    }
                }
            return {
                "warning": {
                    "title": _("Order Not Found"),
                    "message": _("No pending cashier order matches this receipt QR code."),
                }
            }
        if len(orders) > 1:
            return {
                "warning": {
                    "title": _("Receipt Number Is Not Unique"),
                    "message": _("Use the receipt number shown on the printed receipt."),
                }
            }

        order = orders[0]
        self.order_id = order

    def action_validate(self):
        self.ensure_one()
        if not self.env.user.has_group("chebu_pos.group_chebu_pos_cashier"):
            raise AccessError(_("Only Chebu POS cashiers can validate payment."))
        order = self.order_id.sudo()
        if not order:
            raise UserError(_("Scan a valid pending order receipt QR code first."))
        if order.company_id not in self.env.user.company_ids:
            raise AccessError(_("You are not allowed to validate this order."))
        if order.chebu_payment_state != "awaiting":
            raise UserError(_("This order is no longer awaiting payment validation."))
        if (self.verification_code or "").strip() != order.chebu_verification_code:
            raise UserError(_("That receipt number does not match the order."))
        if self.payment_method_id not in order.session_id.config_id.payment_method_ids:
            raise UserError(_("Choose a payment method configured for this POS."))
        if order.state in ("paid", "done", "invoiced"):
            raise UserError(_("This order already has a recorded payment."))
        order._chebu_complete_cashier_payment(self.payment_method_id)
        return {"type": "ir.actions.act_window_close"}
