from markupsafe import Markup, escape

from odoo import _, api, fields, models
from odoo.tools.float_utils import float_repr, float_round


class ProductTemplate(models.Model):
    _inherit = "product.template"

    branch_stock_summary = fields.Html(
        string="Available Stock by Branch",
        compute="_compute_branch_stock_summary",
        readonly=True,
    )

    @api.depends("product_variant_ids", "product_variant_ids.free_qty", "uom_id")
    @api.depends_context("uid", "company", "allowed_company_ids")
    def _compute_branch_stock_summary(self):
        company_ids = self.env.companies.ids
        branches = self.env["chebu.inventory.branch"].sudo().search(
            [
                ("active", "=", True),
                ("company_id", "in", company_ids),
            ],
            order="company_id, name",
        )

        for template in self:
            branch_cards = []
            for branch in branches:
                warehouses = branch.warehouse_ids.filtered(
                    lambda warehouse: warehouse.company_id == branch.company_id
                )
                if warehouses:
                    available_qty = 0.0
                    for warehouse in warehouses:
                        variants = (
                            template.with_company(warehouse.company_id)
                            .product_variant_ids.with_context(warehouse_id=warehouse.id)
                        )
                        available_qty += sum(variants.mapped("free_qty"))

                    available_qty = float_round(
                        available_qty,
                        precision_rounding=template.uom_id.rounding,
                    )
                    quantity_label = "%s %s" % (
                        float_repr(
                            available_qty,
                            precision_digits=template.uom_id.decimal_places,
                        ),
                        template.uom_id.name,
                    )
                else:
                    quantity_label = _("No warehouse assigned")

                branch_cards.append(
                    Markup(
                        '<div class="col-12 col-md-4">'
                        '<div class="d-flex justify-content-between align-items-center '
                        'border rounded p-3 h-100">'
                        '<span>{}</span><strong>{}</strong>'
                        "</div></div>"
                    ).format(escape(branch.name), escape(quantity_label))
                )

            if branch_cards:
                cards_html = Markup("").join(branch_cards)
            else:
                cards_html = Markup(
                    '<p class="text-muted mb-0">{}</p>'
                ).format(escape(_("No active branches in your allowed companies.")))

            template.branch_stock_summary = Markup(
                '<div class="o_chebu_branch_stock card mb-3">'
                '<div class="card-body">'
                '<h3 class="h5">{}</h3>'
                '<div class="row g-2">{}</div>'
                "</div></div>"
            ).format(escape(_("Available Stock by Branch")), cards_html)
