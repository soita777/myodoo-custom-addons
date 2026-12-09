from odoo import api, fields, models, _
from odoo.exceptions import UserError

from .branch import DEFAULT_BRANCH_WAREHOUSES


SOURCE_WAREHOUSE_NAME = "Mumias Wholesale"


class InventoryTransferLauncher(models.TransientModel):
    _name = "chebu.inventory.transfer.launcher"
    _description = "Quick Internal Transfer Launcher"

    source_warehouse_id = fields.Many2one(
        "stock.warehouse",
        string="Stock leaving from",
        domain="[('company_id', '=', company_id), ('name', '=', 'Mumias Wholesale')]",
        default=lambda self: self._default_source_warehouse(),
    )
    source_location_id = fields.Many2one(
        "stock.location", related="source_warehouse_id.lot_stock_id", string="Source Location"
    )
    company_id = fields.Many2one("res.company", related="source_warehouse_id.company_id", store=True)
    setup_warning = fields.Char(compute="_compute_setup_warning")
    destination_line_ids = fields.One2many(
        "chebu.inventory.transfer.destination", "launcher_id", string="Transfer Destinations"
    )

    @api.model
    def _default_source_warehouse(self):
        warehouse = self.env["stock.warehouse"].search(
            [
                ("company_id", "=", self.env.company.id),
                ("name", "=", SOURCE_WAREHOUSE_NAME),
            ],
            limit=1,
        )
        return warehouse.id

    @api.depends("source_warehouse_id")
    def _compute_setup_warning(self):
        Warehouse = self.env["stock.warehouse"].with_context(active_test=False)
        for launcher in self:
            company = launcher.source_warehouse_id.company_id or self.env.company
            warehouse = Warehouse.search(
                [
                    ("company_id", "=", company.id),
                    ("name", "=", SOURCE_WAREHOUSE_NAME),
                ],
                limit=1,
            )
            if not warehouse:
                launcher.setup_warning = _(
                    "Create the Mumias Wholesale warehouse for this company before starting branch transfers."
                )
            elif not warehouse.active:
                launcher.setup_warning = _(
                    "Activate the Mumias Wholesale warehouse for this company before starting branch transfers."
                )
            elif len(
                launcher._get_branch_destination_warehouses(company.id, warehouse.id)
            ) < len(DEFAULT_BRANCH_WAREHOUSES):
                launcher.setup_warning = _(
                    "Link the Mumias Retail, Sabatia, and Navakholo warehouses to their branches before starting transfers."
                )
            else:
                launcher.setup_warning = False

    @api.model
    def _get_branch_destination_warehouses(self, company_id, source_warehouse_id=False):
        Branch = self.env["chebu.inventory.branch"].with_context(active_test=False)
        destinations = self.env["stock.warehouse"].with_context(active_test=False)

        for code, branch_name, expected_warehouse_name in DEFAULT_BRANCH_WAREHOUSES:
            branch = Branch.search(
                [("company_id", "=", company_id), ("code", "=", code)], limit=1
            )
            if not branch:
                branch = Branch.search(
                    [("company_id", "=", company_id), ("name", "=", branch_name)],
                    limit=1,
                )
            if not branch:
                continue

            linked = branch.warehouse_ids.filtered(
                lambda warehouse: warehouse.active
                and warehouse.company_id.id == company_id
                and warehouse.id != source_warehouse_id
            )
            exact_match = linked.filtered(
                lambda warehouse: warehouse.name == expected_warehouse_name
            )
            destinations |= exact_match[:1] or linked.sorted("name")[:1]

        return destinations

    @api.model
    def _destination_commands(self, company_id, source_warehouse_id=False):
        return [
            fields.Command.create({"destination_warehouse_id": warehouse.id})
            for warehouse in self._get_branch_destination_warehouses(
                company_id, source_warehouse_id
            )
        ]

    @api.onchange("source_warehouse_id")
    def _onchange_source_warehouse_id(self):
        for launcher in self:
            company_id = launcher.company_id.id or self.env.company.id
            self.env["chebu.inventory.branch"]._link_default_warehouses(company_id)
            launcher.destination_line_ids = self._destination_commands(
                company_id, launcher.source_warehouse_id.id
            )

    @api.model
    def default_get(self, fields_list):
        values = super().default_get(fields_list)
        company_id = self.env.company.id
        self.env["chebu.inventory.branch"]._link_default_warehouses(company_id)
        if "destination_line_ids" in fields_list:
            values["destination_line_ids"] = self._destination_commands(
                company_id, values.get("source_warehouse_id")
            )
        return values

    def action_open_warehouse_config(self):
        action = self.env.ref("stock.action_warehouse_form").read()[0]
        action.update(
            {
                "domain": [("company_id", "=", self.env.company.id)],
                "context": dict(self.env.context, default_company_id=self.env.company.id),
            }
        )
        return action


class InventoryTransferDestination(models.TransientModel):
    _name = "chebu.inventory.transfer.destination"
    _description = "Quick Transfer Destination"

    launcher_id = fields.Many2one(
        "chebu.inventory.transfer.launcher", required=True, ondelete="cascade"
    )
    destination_warehouse_id = fields.Many2one("stock.warehouse", required=True)
    source_warehouse_id = fields.Many2one(
        related="launcher_id.source_warehouse_id", string="Source Warehouse"
    )
    source_location_id = fields.Many2one(related="launcher_id.source_location_id")
    destination_location_id = fields.Many2one(
        related="destination_warehouse_id.lot_stock_id", string="Destination Location"
    )
    route_label = fields.Char(compute="_compute_route_label")

    @api.depends("source_warehouse_id", "destination_warehouse_id")
    def _compute_route_label(self):
        for line in self:
            line.route_label = _("%s to %s") % (
                line.source_location_id.display_name or _("Source"),
                line.destination_location_id.display_name or _("Destination"),
            )

    def action_start_transfer(self):
        self.ensure_one()
        warehouse = self.source_warehouse_id
        company = warehouse.company_id if warehouse else self.env.company
        if not warehouse:
            warehouse = self.env["stock.warehouse"].with_context(active_test=False).search(
                [
                    ("company_id", "=", company.id),
                    ("name", "=", SOURCE_WAREHOUSE_NAME),
                ],
                limit=1,
            )
        if not warehouse:
            raise UserError(
                _("Create the Mumias Wholesale warehouse for this company before starting branch transfers.")
            )
        if not warehouse.active:
            raise UserError(
                _("Activate the Mumias Wholesale warehouse for this company before starting branch transfers.")
            )
        if warehouse.company_id != self.env.company:
            raise UserError(_("Use the active Mumias Wholesale warehouse for the current company."))
        if warehouse.name != SOURCE_WAREHOUSE_NAME or warehouse.company_id != company:
            raise UserError(
                _("Branch transfers must start from this company's Mumias Wholesale warehouse.")
            )

        destination = self.destination_warehouse_id
        if not warehouse.lot_stock_id or not destination.lot_stock_id:
            raise UserError(_("Both warehouses must have an internal stock location."))
        if destination.company_id != warehouse.company_id:
            raise UserError(_("The source and destination warehouses must belong to the same company."))
        if not destination.active or not destination.chebu_branch_id:
            raise UserError(_("Choose an active warehouse linked to an operating branch."))
        allowed_destinations = self.env["chebu.inventory.transfer.launcher"]._get_branch_destination_warehouses(
            company.id, warehouse.id
        )
        if destination.id not in allowed_destinations.ids:
            raise UserError(_("Choose a warehouse linked to one of the configured operating branches."))

        picking_type = warehouse.int_type_id
        if not picking_type:
            raise UserError(_("The source warehouse has no internal transfer operation type."))
        picking = self.env["stock.picking"].create(
            {
                "company_id": warehouse.company_id.id,
                "picking_type_id": picking_type.id,
                "location_id": warehouse.lot_stock_id.id,
                "location_dest_id": destination.lot_stock_id.id,
                "origin": _("Quick Transfer: %s to %s") % (warehouse.name, destination.name),
            }
        )
        return picking.get_formview_action()
