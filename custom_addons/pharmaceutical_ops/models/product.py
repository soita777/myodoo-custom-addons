from odoo import api, fields, models, _
from odoo.exceptions import ValidationError


class ProductTemplate(models.Model):
    _inherit = "product.template"

    is_medicine = fields.Boolean(string="Medicine")
    active_ingredient = fields.Char()
    medicine_strength = fields.Char(string="Strength")
    dosage_form = fields.Selection([
        ("tablet", "Tablet"), ("capsule", "Capsule"), ("liquid", "Liquid"),
        ("injection", "Injection"), ("topical", "Topical"), ("inhaler", "Inhaler"),
        ("device", "Medical Device"), ("other", "Other"),
    ])
    prescription_required = fields.Boolean(string="Prescription Required")
    medicine_registration = fields.Char(string="Registration Number")
    storage_instructions = fields.Char()
    cold_chain = fields.Boolean(string="Cold Chain Required")

    @api.constrains("is_medicine", "tracking")
    def _check_medicine_tracking(self):
        for product in self:
            if product.is_medicine and product.tracking != "lot":
                raise ValidationError(_("Medicines must use lot tracking so each batch can be traced and checked for expiry."))

