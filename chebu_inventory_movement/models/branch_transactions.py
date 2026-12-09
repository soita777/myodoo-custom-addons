from odoo import api, fields, models, _


class PosConfig(models.Model):
    _inherit = "pos.config"

    branch_id = fields.Many2one(
        "chebu.inventory.branch",
        related="picking_type_id.warehouse_id.chebu_branch_id",
        store=True,
        readonly=True,
        index=True,
        check_company=True,
    )


class SaleOrder(models.Model):
    _inherit = "sale.order"

    branch_id = fields.Many2one(
        "chebu.inventory.branch",
        related="warehouse_id.chebu_branch_id",
        store=True,
        readonly=True,
        index=True,
        check_company=True,
    )


class PurchaseOrder(models.Model):
    _inherit = "purchase.order"

    branch_id = fields.Many2one(
        "chebu.inventory.branch",
        related="picking_type_id.warehouse_id.chebu_branch_id",
        store=True,
        readonly=True,
        index=True,
        check_company=True,
    )


class StockPicking(models.Model):
    _inherit = "stock.picking"

    branch_id = fields.Many2one(
        "chebu.inventory.branch",
        compute="_compute_branch_id",
        store=True,
        index=True,
        check_company=True,
    )

    @api.depends(
        "picking_type_id.code",
        "picking_type_id.warehouse_id.chebu_branch_id",
        "location_id.warehouse_id.chebu_branch_id",
        "location_dest_id.warehouse_id.chebu_branch_id",
    )
    def _compute_branch_id(self):
        for picking in self:
            source_branch = picking.location_id.warehouse_id.chebu_branch_id
            destination_branch = picking.location_dest_id.warehouse_id.chebu_branch_id
            operation_branch = picking.picking_type_id.warehouse_id.chebu_branch_id
            if picking.picking_type_id.code == "internal":
                picking.branch_id = destination_branch or source_branch or operation_branch
            else:
                picking.branch_id = operation_branch or destination_branch or source_branch


class AccountJournal(models.Model):
    _inherit = "account.journal"

    branch_id = fields.Many2one(
        "chebu.inventory.branch",
        string="Operating Branch",
        index=True,
        check_company=True,
    )


class AccountMove(models.Model):
    _inherit = "account.move"

    branch_id = fields.Many2one(
        "chebu.inventory.branch",
        compute="_compute_branch_id",
        store=True,
        index=True,
        check_company=True,
    )

    @api.depends(
        "journal_id.branch_id",
        "invoice_line_ids.sale_line_ids.order_id.branch_id",
        "invoice_line_ids.purchase_line_id.order_id.branch_id",
        "pos_order_ids.session_id.config_id.branch_id",
        "pos_session_ids.config_id.branch_id",
    )
    def _compute_branch_id(self):
        for move in self:
            branches = (
                move.pos_order_ids.mapped("session_id.config_id.branch_id")
                | move.pos_session_ids.mapped("config_id.branch_id")
                | move.invoice_line_ids.sale_line_ids.mapped("order_id.branch_id")
                | move.invoice_line_ids.purchase_line_id.mapped("order_id.branch_id")
            )
            move.branch_id = branches[:1] or move.journal_id.branch_id


class AccountMoveLine(models.Model):
    _inherit = "account.move.line"

    branch_id = fields.Many2one(
        related="move_id.branch_id", store=True, readonly=True, index=True
    )


