import base64
import csv
import io
from datetime import datetime, time, timedelta

import pytz

from odoo import _, fields, models
from odoo.exceptions import AccessError, UserError


class ChebuPosOrderExport(models.TransientModel):
    _name = "chebu.pos.order.export"
    _description = "Chebu POS Orders Export"

    date_from = fields.Date(
        string="Order Date From",
        required=True,
        default=lambda self: fields.Date.context_today(self).replace(day=1),
    )
    date_to = fields.Date(
        string="Order Date To", required=True, default=fields.Date.context_today
    )
    register_id = fields.Many2one(
        "chebu.pos.register", string="Register", domain=[("active", "=", True)]
    )
    branch_id = fields.Many2one(
        "chebu.inventory.branch",
        string="Branch",
        default=lambda self: self.env.user.default_branch_id,
        domain=lambda self: (
            [("company_id", "in", self.env.companies.ids)]
            if self.env.user.branch_access_all
            else [("id", "in", self.env.user.branch_ids.ids)]
        ),
    )
    payment_state = fields.Selection(
        [
            ("all", "All Payment Statuses"),
            ("draft", "Not Sent"),
            ("awaiting", "Awaiting Cashier"),
            ("paid", "Paid"),
        ],
        string="Payment Status",
        default="all",
        required=True,
    )

    def _date_start_utc(self, value):
        user_tz = pytz.timezone(self.env.context.get("tz") or self.env.user.tz or "UTC")
        return user_tz.localize(datetime.combine(value, time.min)).astimezone(
            pytz.UTC
        ).replace(tzinfo=None)

    @staticmethod
    def _spreadsheet_safe_text(value):
        value = str(value or "")
        if value.startswith(("=", "+", "-", "@")):
            return "'" + value
        return value

    def action_export_csv(self):
        self.ensure_one()
        if not (
            self.env.user.has_group("chebu_pos.group_chebu_pos_cashier")
            or self.env.user.has_group("point_of_sale.group_pos_manager")
        ):
            raise AccessError(_("Only Chebu POS cashiers and POS managers can export orders."))
        if self.date_from > self.date_to:
            raise UserError(_("The start date must be on or before the end date."))

        domain = [("chebu_register_id", "!=", False)]
        if self.date_from:
            domain.append(("date_order", ">=", self._date_start_utc(self.date_from)))
        if self.date_to:
            end_date = self.date_to + timedelta(days=1)
            domain.append(("date_order", "<", self._date_start_utc(end_date)))
        if self.register_id:
            domain.append(("chebu_register_id", "=", self.register_id.id))
        if self.branch_id:
            domain.append(("branch_id", "=", self.branch_id.id))
        if self.payment_state != "all":
            domain.append(("chebu_payment_state", "=", self.payment_state))

        orders = self.env["pos.order"].search(domain, order="date_order, id")
        if not orders:
            raise UserError(_("No Chebu POS orders match those filters."))

        payment_status_labels = dict(
            self.env["pos.order"]._fields["chebu_payment_state"].selection
        )
        order_state_labels = dict(self.env["pos.order"]._fields["state"].selection)
        register_type_labels = dict(
            self.env["chebu.pos.register"]._fields["register_type"].selection
        )
        stream = io.StringIO(newline="")
        writer = csv.writer(stream)
        writer.writerow(
            [
                "Receipt Number",
                "QR Verification Code",
                "Order Date",
                "Branch",
                "Register",
                "Register Type",
                "Customer",
                "Salesperson",
                "Cashier",
                "Order State",
                "Payment Status",
                "Payment Methods",
                "Product",
                "Quantity",
                "Unit Price",
                "Discount Percent",
                "Line Total",
                "Order Total",
                "Currency",
                "Sent to Cashier At",
                "Payment Validated At",
            ]
        )

        for order in orders:
            payment_methods = ", ".join(
                order.payment_ids.mapped("payment_method_id.name")
            )
            base_row = [
                self._spreadsheet_safe_text(order.pos_reference),
                self._spreadsheet_safe_text(
                    order.chebu_verification_code or order.pos_reference
                ),
                fields.Datetime.to_string(order.date_order) if order.date_order else "",
                self._spreadsheet_safe_text(order.branch_id.display_name),
                self._spreadsheet_safe_text(order.chebu_register_id.display_name),
                register_type_labels.get(order.chebu_register_type, ""),
                self._spreadsheet_safe_text(order.partner_id.display_name),
                self._spreadsheet_safe_text(
                    order.chebu_salesperson_id.display_name or order.user_id.display_name
                ),
                self._spreadsheet_safe_text(order.chebu_cashier_id.display_name),
                order_state_labels.get(order.state, order.state),
                payment_status_labels.get(order.chebu_payment_state, ""),
                self._spreadsheet_safe_text(payment_methods),
            ]
            if order.lines:
                for line in order.lines:
                    writer.writerow(
                        base_row
                        + [
                            self._spreadsheet_safe_text(line.product_id.display_name),
                            line.qty,
                            line.price_unit,
                            line.discount,
                            line.price_subtotal_incl,
                            order.amount_total,
                            order.currency_id.name,
                            fields.Datetime.to_string(order.chebu_sent_at)
                            if order.chebu_sent_at
                            else "",
                            fields.Datetime.to_string(order.chebu_validated_at)
                            if order.chebu_validated_at
                            else "",
                        ]
                    )
            else:
                writer.writerow(
                    base_row
                    + [
                        "",
                        "",
                        "",
                        "",
                        "",
                        order.amount_total,
                        order.currency_id.name,
                        fields.Datetime.to_string(order.chebu_sent_at)
                        if order.chebu_sent_at
                        else "",
                        fields.Datetime.to_string(order.chebu_validated_at)
                        if order.chebu_validated_at
                        else "",
                    ]
                )

        filename = "chebu-pos-orders-%s-to-%s.csv" % (
            fields.Date.to_string(self.date_from),
            fields.Date.to_string(self.date_to),
        )
        attachment = self.env["ir.attachment"].create(
            {
                "name": filename,
                "type": "binary",
                "datas": base64.b64encode(stream.getvalue().encode("utf-8-sig")),
                "mimetype": "text/csv",
                "res_model": self._name,
                "res_id": self.id,
            }
        )
        return {
            "type": "ir.actions.act_url",
            "url": "/web/content/%s?download=true" % attachment.id,
            "target": "self",
        }
