from odoo import api, fields, models, _
from odoo.exceptions import ValidationError


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    pharmacy_expiry_warning_days = fields.Integer(
        string="Near-expiry warning window (days)",
        default=30,
        config_parameter="pharmaceutical_ops.expiry_warning_days",
        help="Medicine batches with an expiry date within this many days appear in the Expiring Soon filter.",
    )

    @api.constrains("pharmacy_expiry_warning_days")
    def _check_pharmacy_expiry_warning_days(self):
        for settings in self:
            if settings.pharmacy_expiry_warning_days < 0:
                raise ValidationError(_("The near-expiry warning window cannot be negative."))
