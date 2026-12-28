from datetime import timedelta

from odoo import api, fields, models


class StockLot(models.Model):
    _inherit = "stock.lot"

    manufacture_date = fields.Date()
    expiry_date = fields.Date(index=True)
    initial_days_remaining = fields.Integer(
        string="Days Remaining",
        help="Optional day count supplied in the initial spreadsheet upload. The live count is calculated from the expiry date.",
    )
    days_remaining = fields.Integer(
        string="Calculated Days Remaining",
        compute="_compute_days_remaining",
        store=True,
        index=True,
        help="Number of calendar days from today until this batch expires. Expired batches have a negative value.",
    )
    expiry_alert = fields.Boolean(
        string="Expiring Soon",
        compute="_compute_expiry_alert",
        search="_search_expiry_alert",
    )
    quality_status = fields.Selection([
        ("released", "Released"),
        ("quarantine", "Quarantine"),
        ("rejected", "Rejected"),
    ], default="quarantine", required=True, index=True, tracking=True,
        groups="pharmaceutical_ops.group_pharmacy_quality")
    quality_reference = fields.Char(string="QA Release Reference")
    storage_note = fields.Char()

    @api.depends("expiry_date")
    def _compute_days_remaining(self):
        today = fields.Date.context_today(self)
        for lot in self:
            lot.days_remaining = (lot.expiry_date - today).days if lot.expiry_date else False

    @api.depends("expiry_date")
    def _compute_expiry_alert(self):
        today = fields.Date.context_today(self)
        warning_days = self._get_expiry_warning_days()
        cutoff = today + timedelta(days=warning_days)
        for lot in self:
            lot.expiry_alert = bool(lot.expiry_date and today <= lot.expiry_date <= cutoff)

    @api.model
    def _search_expiry_alert(self, operator, value):
        if operator not in ("=", "==", "!=", "<>"):
            raise NotImplementedError(f"Unsupported operator for Expiring Soon: {operator}")
        match = bool(value)
        if operator in ("!=", "<>"):
            match = not match
        if match:
            today = fields.Date.context_today(self)
            cutoff = today + timedelta(days=self._get_expiry_warning_days())
            return [("expiry_date", ">=", today), ("expiry_date", "<=", cutoff)]
        today = fields.Date.context_today(self)
        cutoff = today + timedelta(days=self._get_expiry_warning_days())
        return [
            "|", ("expiry_date", "=", False),
            "|", ("expiry_date", "<", today), ("expiry_date", ">", cutoff),
        ]

    @api.model
    def _get_expiry_warning_days(self):
        configured_days = self.env["ir.config_parameter"].sudo().get_param(
            "pharmaceutical_ops.expiry_warning_days", "30"
        )
        try:
            return max(0, int(configured_days))
        except (TypeError, ValueError):
            return 30

    @api.model
    def _cron_refresh_days_remaining(self):
        lots = self.search([
            ("product_id.product_tmpl_id.is_medicine", "=", True),
            ("expiry_date", "!=", False),
        ])
        if lots:
            self.env.add_to_compute(self._fields["days_remaining"], lots)
            lots._recompute_recordset(["days_remaining"])
