from datetime import datetime, time, timedelta

import pytz

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError


class ChebuPosRegister(models.Model):
    _name = "chebu.pos.register"
    _description = "Chebu POS Register"
    _order = "name"

    name = fields.Char(required=True)
    code = fields.Char(required=True, copy=False)
    register_type = fields.Selection(
        [("cashier", "Cashier"), ("sales", "Sales")],
        required=True,
        default="cashier",
    )
    active = fields.Boolean(default=True)
    company_id = fields.Many2one(
        "res.company",
        default=lambda self: self.env.company,
        required=True,
    )
    pos_config_id = fields.Many2one("pos.config", string="POS Configuration")
    linked_cashier_register_id = fields.Many2one(
        "chebu.pos.register",
        string="Linked Cashier Register",
        domain="[('register_type', '=', 'cashier'), ('company_id', '=', company_id)]",
        help="Cashier station that receives orders handed off from this Sales register.",
    )
    authorized_user_ids = fields.Many2many(
        "res.users",
        "chebu_pos_register_authorized_user_rel",
        "register_id",
        "user_id",
        string="Authorized Staff",
        help="Leave empty to allow any POS user. Otherwise, only selected staff can use this register.",
    )
    branch_id = fields.Many2one(
        related="pos_config_id.branch_id",
        store=True,
        index=True,
        string="Operating Branch",
    )
    user_id = fields.Many2one("res.users", string="Assigned User")
    previous_user_id = fields.Many2one("res.users", string="Previous Operator", readonly=True)
    session_id = fields.Many2one("pos.session", string="POS Session")
    currency_id = fields.Many2one(related="company_id.currency_id")
    order_count = fields.Integer(compute="_compute_sales_dashboard")
    today_order_count = fields.Integer(compute="_compute_sales_dashboard")
    today_collection = fields.Monetary(compute="_compute_sales_dashboard", currency_field="currency_id")
    total_collection = fields.Monetary(compute="_compute_sales_dashboard", currency_field="currency_id")
    recent_order_ids = fields.Many2many("pos.order", compute="_compute_sales_dashboard")
    status = fields.Selection(
        [("available", "Available"), ("active", "Active"), ("locked", "Locked")],
        default="available",
        required=True,
    )
    last_login = fields.Datetime()
    last_logout = fields.Datetime()

    _sql_constraints = [
        ("chebu_register_code_unique", "unique(code)", "Register code must be unique."),
        (
            "chebu_register_pos_config_unique",
            "unique(pos_config_id)",
            "A POS configuration can only be assigned to one Chebu register.",
        ),
    ]

    @api.model
    def _ensure_mumias_registers(self):
        admin = self.env.ref("base.user_admin")
        registers = [
            ("Mumias Retail Cashier", "BRC801", "cashier"),
            ("Mumias Retail Sales", "BRC802", "sales"),
        ]
        for name, code, register_type in registers:
            register = self.search([("code", "=", code)], limit=1)
            values = {"name": name, "register_type": register_type}
            if register:
                if not register.authorized_user_ids:
                    values["authorized_user_ids"] = [fields.Command.link(admin.id)]
                register.write(values)
                continue
            values.update(
                {
                    "code": code,
                    "authorized_user_ids": [fields.Command.link(admin.id)],
                    "status": "available",
                    "active": True,
                }
            )
            self.create(values)

    @api.model
    def _ensure_navakholo_registers(self):
        admin = self.env.ref("base.user_admin")
        registers = [
            ("Navakholo Cashier", "BRC822", "cashier"),
            ("Navakholo Sales", "BRS833", "sales"),
        ]
        registers_by_code = {}
        for name, code, register_type in registers:
            register = self.search([("code", "=", code)], limit=1)
            values = {"name": name, "register_type": register_type}
            if register:
                # The initial seed used Administrator as the only allowed
                # operator. Remove that default so Navakholo staff can claim
                # the station; preserve any later explicit staff assignment.
                if register.authorized_user_ids == admin:
                    values["authorized_user_ids"] = [fields.Command.clear()]
                register.write(values)
            else:
                values.update(
                    {
                        "code": code,
                        "status": "available",
                        "active": True,
                    }
                )
                register = self.create(values)
            registers_by_code[code] = register

        cashier_register = registers_by_code.get("BRC822")
        sales_register = registers_by_code.get("BRS833")
        if cashier_register and sales_register:
            sales_register.write({"linked_cashier_register_id": cashier_register.id})
            self.env["pos.order"].sudo().search(
                [
                    ("chebu_register_id", "=", sales_register.id),
                    ("chebu_cashier_register_id", "=", False),
                ]
            ).write({"chebu_cashier_register_id": cashier_register.id})

    @api.constrains("register_type", "company_id", "linked_cashier_register_id")
    def _check_linked_cashier_register(self):
        for register in self:
            cashier = register.linked_cashier_register_id
            if not cashier:
                continue
            if register.register_type != "sales" or cashier.register_type != "cashier":
                raise ValidationError(
                    _("Only a Sales register can link to a Cashier register.")
                )
            if cashier.company_id != register.company_id:
                raise ValidationError(
                    _("The linked Cashier register must belong to the same company.")
                )
            if register.branch_id and cashier.branch_id and register.branch_id != cashier.branch_id:
                raise ValidationError(
                    _("The linked Cashier register must belong to the same branch.")
                )

    @api.constrains("status", "user_id")
    def _check_register_status(self):
        for record in self:
            if record.status == "active" and not record.user_id:
                raise UserError(_("An active register must have an assigned user."))
            if record.user_id and record.status == "available":
                raise UserError(
                    _("A register in use cannot be marked available while still assigned to a user.")
                )

    def _serialize(self):
        self.ensure_one()
        return {
            "id": self.id,
            "name": self.name,
            "code": self.code,
            "register_type": self.register_type,
            "register_type_label": dict(self._fields["register_type"].selection).get(
                self.register_type, self.register_type
            ),
            "status": self.status,
            "status_label": dict(self._fields["status"].selection).get(
                self.status, self.status
            ),
            "active": self.active,
            "authorized_user_ids": self.authorized_user_ids.ids,
            "user_id": self.user_id.id if self.user_id else False,
            "user_name": self.user_id.name if self.user_id else "",
            "session_id": self.session_id.id if self.session_id else False,
            "session_name": self.session_id.name if self.session_id else "",
            "pos_config_id": self.pos_config_id.id if self.pos_config_id else False,
            "pos_config_name": self.pos_config_id.name if self.pos_config_id else "",
            "linked_cashier_register_id": self.linked_cashier_register_id.id
            if self.linked_cashier_register_id
            else False,
            "linked_cashier_register_code": self.linked_cashier_register_id.code
            if self.linked_cashier_register_id
            else "",
            "branch_id": self.branch_id.id if self.branch_id else False,
            "branch_name": self.branch_id.name if self.branch_id else "",
        }

    @api.depends("session_id", "company_id", "linked_cashier_register_id")
    def _compute_sales_dashboard(self):
        pos_orders = self.env["pos.order"]
        paid_states = ["paid", "done", "invoiced"]
        for register in self:
            register_order_domain = [
                "|",
                ("session_id.chebu_register_id", "=", register.id),
                ("chebu_cashier_register_id", "=", register.id),
            ]
            paid_domain = [
                "&",
                ("state", "in", paid_states),
                "|",
                ("session_id.chebu_register_id", "=", register.id),
                ("chebu_cashier_register_id", "=", register.id),
            ]
            register.order_count = pos_orders.search_count(paid_domain)
            totals = pos_orders.read_group(paid_domain, ["amount_total:sum"], [])
            register.total_collection = totals[0].get("amount_total", 0.0) if totals else 0.0

            today = fields.Date.context_today(register)
            timezone = pytz.timezone(
                self.env.context.get("tz") or self.env.user.tz or "UTC"
            )
            start_local = timezone.localize(datetime.combine(today, time.min))
            end_local = timezone.localize(datetime.combine(today + timedelta(days=1), time.min))
            today_domain = paid_domain + [
                ("date_order", ">=", start_local.astimezone(pytz.UTC).replace(tzinfo=None)),
                ("date_order", "<", end_local.astimezone(pytz.UTC).replace(tzinfo=None)),
            ]
            register.today_order_count = pos_orders.search_count(today_domain)
            today_totals = pos_orders.read_group(today_domain, ["amount_total:sum"], [])
            register.today_collection = (
                today_totals[0].get("amount_total", 0.0) if today_totals else 0.0
            )
            register.recent_order_ids = pos_orders.search(
                register_order_domain, order="date_order desc, id desc", limit=10
            )

    @api.model
    def get_registers_for_pos(self):
        registers = self.search([("active", "=", True)])
        return [
            register._serialize()
            for register in registers
            if register._user_can_operate(self.env.user)
        ]

    def _user_can_operate(self, user):
        self.ensure_one()
        return (
            user.has_group("base.group_system")
            or not self.authorized_user_ids
            or user in self.authorized_user_ids
        )

    @api.model
    def claim_register(self, register_id, user_id=None, session_id=None):
        register = self.browse(int(register_id)).exists()
        if not register:
            raise UserError(_("Register not found."))
        if not register.active:
            raise UserError(_("Register is currently unavailable."))
        if register.status == "locked":
            raise UserError(_("Register is locked and cannot be opened."))

        user = self.env["res.users"].browse(int(user_id)).exists() if user_id else self.env.user
        if not user:
            raise UserError(_("No user was supplied to claim this register."))
        if user != self.env.user and not self.env.user.has_group("point_of_sale.group_pos_manager"):
            raise AccessError(_("You can only open a register for your own user."))
        if not register._user_can_operate(user):
            raise AccessError(_("You are not authorized to use this register."))

        session = self.env["pos.session"]
        if session_id:
            session = self.env["pos.session"].browse(int(session_id)).exists()
            if not session:
                raise UserError(_("POS session not found."))
            if register.pos_config_id and session.config_id != register.pos_config_id:
                raise UserError(_("This register is assigned to a different POS configuration."))
            if session.chebu_register_id and session.chebu_register_id != register:
                raise UserError(_("This POS session is already assigned to another register."))

        if register.user_id and register.user_id.id != user.id and register.status == "active":
            raise UserError(_("Register already in use by %s.") % register.user_id.name)

        if register.user_id and register.user_id.id == user.id and register.status == "active":
            if session:
                register.sudo().session_id = session
                session.chebu_register_id = register
            register.sudo().last_login = fields.Datetime.now()
            return {"success": True, "register": register._serialize()}

        register.sudo().write(
            {"user_id": user.id, "status": "active", "last_login": fields.Datetime.now()}
        )
        if session:
            register.sudo().session_id = session
            session.chebu_register_id = register
        return {"success": True, "register": register._serialize()}

    @api.model
    def release_register(self, register_id, user_id=None):
        register = self.browse(int(register_id)).exists()
        if not register:
            raise UserError(_("Register not found."))

        if user_id and int(user_id) != self.env.user.id:
            raise AccessError(_("You can only close your own register."))
        if register.user_id and register.user_id != self.env.user and not self.env.user.has_group(
            "point_of_sale.group_pos_manager"
        ):
            raise UserError(_("You cannot close another user's register."))

        register.sudo().write(
            {
                "previous_user_id": register.user_id.id or register.previous_user_id.id,
                "user_id": False,
                "session_id": False,
                "status": "available",
                "last_logout": fields.Datetime.now(),
            }
        )
        return {"success": True, "register": register._serialize()}

    def action_start_sale(self):
        self.ensure_one()
        if not self._user_can_operate(self.env.user):
            raise AccessError(_("You are not authorized to use this register."))
        if self.status == "locked":
            raise UserError(_("This register is locked and cannot start a sale."))
        if self.status == "active" and self.user_id != self.env.user:
            raise AccessError(_("This register is currently in use by another user."))

        pos_config = self.pos_config_id
        if not pos_config:
            pos_configs = self.env["pos.config"].search(
                [("company_id", "=", self.company_id.id)], limit=2
            )
            if len(pos_configs) == 1:
                pos_config = pos_configs
                assigned_register = self.search(
                    [
                        ("company_id", "=", self.company_id.id),
                        ("pos_config_id", "=", pos_config.id),
                        ("id", "!=", self.id),
                    ],
                    limit=1,
                )
                if assigned_register:
                    raise UserError(
                        _(
                            "The only POS configuration is already assigned to %s. "
                            "Ask a Point of Sale manager to assign a separate configuration "
                            "in Register Settings."
                        )
                        % assigned_register.name
                    )
                self.sudo().pos_config_id = pos_config
            elif pos_configs:
                raise UserError(
                    _(
                        "This company has multiple POS configurations. Ask a Point of Sale "
                        "manager to assign the correct one in Register Settings."
                    )
                )
            else:
                raise UserError(
                    _(
                        "No POS configuration is set up for this company. Create one in "
                        "Point of Sale settings before starting a sale."
                    )
                )

        open_session = self.env["pos.session"].sudo().search(
            [
                ("config_id", "=", pos_config.id),
                ("state", "in", ["opening_control", "opened", "closing_control"]),
            ],
            limit=1,
        )
        if (
            open_session
            and open_session.chebu_register_id
            and open_session.chebu_register_id != self
        ):
            raise UserError(
                _(
                    "This POS configuration has an open session assigned to %s. "
                    "Use that register or close the session before starting here."
                )
                % open_session.chebu_register_id.name
            )

        return {
            "type": "ir.actions.act_url",
            "name": _("New Sale"),
            "url": "/pos/ui?config_id=%s&chebu_register_id=%s"
            % (pos_config.id, self.id),
            "target": "self",
        }

    def action_open_settings(self):
        self.ensure_one()
        if not self.env.user.has_group("point_of_sale.group_pos_manager"):
            raise AccessError(_("Only Point of Sale managers can edit register settings."))
        settings_view = self.env.ref("chebu_pos.view_chebu_pos_register_settings_form")
        return {
            "type": "ir.actions.act_window",
            "name": _("Register Settings"),
            "res_model": "chebu.pos.register",
            "view_mode": "form",
            "views": [(settings_view.id, "form")],
            "res_id": self.id,
            "target": "current",
        }

    def action_view_pos_orders(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": _("Register Transactions"),
            "res_model": "pos.order",
            "view_mode": "list,form",
            "views": [
                (self.env.ref("chebu_pos.view_chebu_pos_sales_orders_list").id, "list"),
                (False, "form"),
            ],
            "domain": [
                "|",
                ("session_id.chebu_register_id", "=", self.id),
                ("chebu_cashier_register_id", "=", self.id),
            ],
            "context": {"create": False, "edit": False, "delete": False},
        }

    def action_view_pos_session(self):
        self.ensure_one()
        if not self.session_id:
            raise UserError(_("This register does not have an open POS session."))
        return {
            "type": "ir.actions.act_window",
            "name": _("POS Session"),
            "res_model": "pos.session",
            "view_mode": "form",
            "res_id": self.session_id.id,
        }
