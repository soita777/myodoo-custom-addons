from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError


class PosOrder(models.Model):
    _inherit = "pos.order"

    chebu_verification_code = fields.Char(
        string="Verification Code", copy=False, readonly=True, index=True
    )
    chebu_register_id = fields.Many2one(
        "chebu.pos.register",
        string="Chebu Register",
        related="session_id.chebu_register_id",
        store=True,
        readonly=True,
        index=True,
    )
    chebu_register_type = fields.Selection(
        related="chebu_register_id.register_type",
        string="Register Type",
        store=True,
        readonly=True,
        index=True,
    )
    chebu_cashier_register_id = fields.Many2one(
        "chebu.pos.register",
        string="Receiving Cashier Register",
        copy=False,
        readonly=True,
        index=True,
    )
    branch_id = fields.Many2one(
        "chebu.inventory.branch",
        related="session_id.branch_id",
        string="Operating Branch",
        store=True,
        readonly=True,
        index=True,
    )
    chebu_payment_state = fields.Selection(
        [("draft", "Not Sent"), ("awaiting", "Awaiting Payment Validation"), ("paid", "Paid")],
        string="Chebu Payment Status",
        default="draft",
        copy=False,
        index=True,
    )
    chebu_salesperson_id = fields.Many2one(
        "res.users", string="Sales Person", readonly=True, copy=False
    )
    chebu_sent_at = fields.Datetime(string="Sent to Cashier At", readonly=True, copy=False)
    chebu_cashier_id = fields.Many2one(
        "res.users", string="Validated By", readonly=True, copy=False
    )
    chebu_validated_at = fields.Datetime(
        string="Payment Validated At", readonly=True, copy=False
    )

    @api.model
    def chebu_submit_to_cashier(self, order_data):
        """Save an unpaid POS order and prepare its cashier QR receipt."""
        if not self.env.user.has_group("point_of_sale.group_pos_user"):
            raise AccessError(_("Only POS users can send orders to the cashier."))
        if not isinstance(order_data, dict) or not order_data.get("uuid"):
            raise UserError(_("The POS order data is incomplete."))
        order_data = dict(order_data)
        session = self.env["pos.session"].browse(order_data.get("session_id")).exists()
        register = session.chebu_register_id if session else False
        if not register or register.register_type != "sales":
            raise AccessError(_("Only orders from a sales register can be sent to the cashier."))
        if register.user_id != self.env.user or register.status != "active":
            raise AccessError(_("You must be signed in to the assigned sales register."))
        existing = self.search([("uuid", "=", order_data["uuid"])], limit=1)
        if existing and existing.session_id != session:
            raise AccessError(_("This order belongs to a different POS session."))
        if existing and existing.chebu_payment_state == "awaiting":
            return {
                "id": existing.id,
                "verification_code": existing.chebu_verification_code,
                "already_sent": True,
            }
        if existing and existing.chebu_payment_state != "draft":
            raise UserError(_("This order has already been completed."))
        order_data["state"] = "draft"
        order_data["payment_ids"] = []
        order_ids = self.sync_from_ui([order_data])["pos.order"]
        order = self.browse(order_ids[0]["id"])
        if not order.lines:
            raise UserError(_("Add at least one product before sending this order to the cashier."))
        order.write({
            "chebu_payment_state": "draft",
            "chebu_verification_code": order.chebu_verification_code
            or self._chebu_next_verification_code(),
            "chebu_salesperson_id": self.env.user.id,
            "chebu_sent_at": False,
            "chebu_cashier_register_id": False,
        })
        return {
            "id": order.id,
            "verification_code": order.chebu_verification_code,
            "already_sent": False,
        }

    @api.model
    def chebu_confirm_cashier_handoff(self, order_id, order_uuid):
        """Make a printed Sales order available to the linked cashier."""
        if not self.env.user.has_group("point_of_sale.group_pos_user"):
            raise AccessError(_("Only POS users can send orders to the cashier."))
        try:
            order = self.browse(int(order_id)).exists()
        except (TypeError, ValueError):
            order = self.browse()
        if not order or order.uuid != order_uuid:
            raise UserError(_("The printed receipt does not match this POS order."))

        register = order.session_id.chebu_register_id
        if not register or register.register_type != "sales":
            raise AccessError(_("Only orders from a Sales register can be sent to the cashier."))
        if register.user_id != self.env.user or register.status != "active":
            raise AccessError(_("You must be signed in to the assigned Sales register."))
        if order.chebu_payment_state == "awaiting":
            return {"success": True, "already_sent": True}
        if order.chebu_payment_state != "draft":
            raise UserError(_("This order is no longer available for cashier handoff."))
        if not order.chebu_verification_code:
            raise UserError(_("Print a valid cashier QR receipt before sending this order."))
        if not order.lines:
            raise UserError(_("Add at least one product before sending this order to the cashier."))

        order.write({
            "chebu_payment_state": "awaiting",
            "chebu_sent_at": fields.Datetime.now(),
            "chebu_cashier_register_id": register.linked_cashier_register_id.id or False,
        })
        self._chebu_notify_cashiers(order, register)
        return {"success": True, "already_sent": False}

    def _chebu_notify_cashiers(self, order, sales_register):
        """Notify the linked active cashier station, or branch cashiers as fallback."""
        linked_cashier = sales_register.linked_cashier_register_id
        if linked_cashier:
            if linked_cashier.status != "active" or not linked_cashier.user_id:
                return
            cashier_users = linked_cashier.user_id
        else:
            cashier_registers = self.env["chebu.pos.register"].sudo().search(
                [
                    ("register_type", "=", "cashier"),
                    ("status", "=", "active"),
                    ("company_id", "=", sales_register.company_id.id),
                    ("user_id", "!=", False),
                ]
            )
            if sales_register.branch_id:
                cashier_registers = cashier_registers.filtered(
                    lambda register: register.branch_id == sales_register.branch_id
                )
            cashier_users = cashier_registers.mapped("user_id").filtered(
                lambda user: user.has_group("chebu_pos.group_chebu_pos_cashier")
            )

        message = _("Sales order %(reference)s (QR %(code)s) is waiting for payment.") % {
            "reference": order.pos_reference or order.name,
            "code": order.chebu_verification_code,
        }
        payload = {
            "message": message,
            "order_id": order.id,
            "reference": order.pos_reference,
            "verification_code": order.chebu_verification_code,
            "sales_register": sales_register.display_name,
            "cashier_register_id": linked_cashier.id if linked_cashier else False,
            "cashier_register_code": linked_cashier.code if linked_cashier else "",
            "branch": order.branch_id.display_name if order.branch_id else False,
        }
        for cashier in cashier_users:
            self.env["bus.bus"]._sendone(
                cashier.partner_id,
                "chebu_pos.new_order",
                payload,
            )

    @api.model
    def _chebu_next_verification_code(self):
        code = self.env["ir.sequence"].next_by_code("chebu.pos.cashier.qr")
        if not code:
            raise UserError(_("The cashier QR sequence is not configured. Upgrade the Chebu POS app."))
        return code

    def action_chebu_send_to_cashier(self):
        raise UserError(
            _(
                "Send Sales orders from the POS register so the QR receipt is printed "
                "before the cashier is notified."
            )
        )

    def action_pos_order_paid(self):
        sales_register_orders = self.filtered(
            lambda order: order.chebu_payment_state == "awaiting"
            or order.session_id.chebu_register_id.register_type == "sales"
        )
        if sales_register_orders and not self.env.user.has_group(
            "chebu_pos.group_chebu_pos_cashier"
        ):
            raise AccessError(
                _("Only Chebu POS cashiers can confirm payment for sales-register orders.")
            )

        result = super().action_pos_order_paid()

        # Cashier-register orders use Odoo's native payment screen. Keep their
        # Chebu payment status in sync after the cashier presses Validate.
        cashier_orders = self.filtered(
            lambda order: order.chebu_register_type == "cashier"
            and order.chebu_payment_state != "paid"
            and order.state in ("paid", "done", "invoiced")
        )
        if cashier_orders:
            cashier_orders.write(
                {
                    "chebu_payment_state": "paid",
                    "chebu_cashier_id": self.env.user.id,
                    "chebu_validated_at": fields.Datetime.now(),
                }
            )
        return result

    def action_chebu_validate_payment(self):
        if not self.env.user.has_group("chebu_pos.group_chebu_pos_cashier"):
            raise AccessError(_("Only Chebu POS cashiers can validate payment."))
        self.ensure_one()
        if self.chebu_payment_state != "awaiting":
            raise UserError(_("This order is not awaiting payment validation."))
        return {
            "type": "ir.actions.act_window",
            "name": _("Validate POS Payment"),
            "res_model": "chebu.pos.payment.validation",
            "view_mode": "form",
            "target": "new",
            "context": {
                "default_order_id": self.id,
                "default_verification_code": self.chebu_verification_code,
            },
        }
