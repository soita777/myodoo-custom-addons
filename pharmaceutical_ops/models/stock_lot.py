from odoo import fields, models


class StockLot(models.Model):
    _inherit = "stock.lot"

    manufacture_date = fields.Date()
    expiry_date = fields.Date(index=True)
    quality_status = fields.Selection([
        ("released", "Released"),
        ("quarantine", "Quarantine"),
        ("rejected", "Rejected"),
    ], default="quarantine", required=True, index=True, tracking=True,
        groups="pharmaceutical_ops.group_pharmacy_quality")
    quality_reference = fields.Char(string="QA Release Reference")
    storage_note = fields.Char()
