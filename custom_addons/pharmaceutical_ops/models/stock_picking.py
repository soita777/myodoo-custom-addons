from odoo import _, fields, models
from odoo.exceptions import UserError


class StockPicking(models.Model):
    _inherit = "stock.picking"

    def button_validate(self):
        today = fields.Date.context_today(self)
        for picking in self:
            # Enforce on stock leaving internal/transit locations. Receipts and
            # internal movements remain available for QA and stock rotation.
            outgoing_lines = picking.move_line_ids.filtered(
                lambda line: line.location_id.usage in ("internal", "transit")
                and line.location_dest_id.usage in ("customer", "supplier")
            )
            blocked = []
            for line in outgoing_lines:
                product = line.product_id.product_tmpl_id
                if not product.is_medicine:
                    continue
                lot = line.lot_id
                if not lot:
                    blocked.append(_("%s: batch/lot is required") % product.display_name)
                elif lot.quality_status != "released":
                    blocked.append(_("%s / %s: batch is %s") % (product.display_name, lot.name, lot.quality_status))
                elif lot.expiry_date and lot.expiry_date < today:
                    blocked.append(_("%s / %s: batch expired on %s") % (product.display_name, lot.name, lot.expiry_date))
            if blocked:
                raise UserError(_("This delivery cannot be validated:\n• %s") % "\n• ".join(blocked))
        return super().button_validate()
