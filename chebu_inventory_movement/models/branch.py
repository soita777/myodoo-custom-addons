from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError


DEFAULT_BRANCH_WAREHOUSES = (
    ("MUM", "Mumias Branch", "Mumias Retail"),
    ("SAB", "Sabatia Branch", "Sabatia"),
    ("NAV", "Navakholo Branch", "Navakholo"),
)


class InventoryBranch(models.Model):
    _name = "chebu.inventory.branch"
    _description = "Inventory Operating Branch"
    _order = "company_id, name"

    name = fields.Char(required=True)
    code = fields.Char(required=True, index=True)
    company_id = fields.Many2one(
        "res.company", required=True, default=lambda self: self.env.company, index=True
    )
    partner_id = fields.Many2one("res.partner", string="Branch Contact")
    manager_id = fields.Many2one("res.users", string="Branch Manager")
    warehouse_ids = fields.One2many("stock.warehouse", "chebu_branch_id", string="Warehouses")
    active = fields.Boolean(default=True)
    notes = fields.Text()

    _sql_constraints = [
        (
            "company_code_unique",
            "UNIQUE(company_id, code)",
            "Branch code must be unique per company.",
        ),
    ]

    @api.constrains("code")
    def _check_code(self):
        for branch in self:
            if branch.code != branch.code.strip().upper():
                raise ValidationError("Branch codes must be uppercase without surrounding spaces.")

    @api.model
    def _ensure_default_branches(self, company_id):
        """Seed documented branches without duplicating manually created records."""
        company = self.env["res.company"].browse(company_id).exists()
        if not company:
            return False

        branches = self.sudo().with_context(active_test=False)
        for code, name, _warehouse_name in DEFAULT_BRANCH_WAREHOUSES:
            branch = branches.search(
                [("company_id", "=", company.id), ("code", "=", code)], limit=1
            )
            if not branch:
                branch = branches.search(
                    [("company_id", "=", company.id), ("name", "=", name)], limit=1
                )
            if not branch:
                branches.create(
                    {"name": name, "code": code, "company_id": company.id}
                )
            elif not branch.active:
                branch.active = True

        self._link_default_warehouses(company.id)
        return True

    @api.model
    def _link_default_warehouses(self, company_id=None):
        """Link exact-name retail warehouses when the branch has no warehouse yet."""
        company_id = company_id or self.env.company.id
        branches = self.sudo().with_context(active_test=False)
        warehouses = self.env["stock.warehouse"].sudo().with_context(active_test=False)

        for code, name, warehouse_name in DEFAULT_BRANCH_WAREHOUSES:
            branch = branches.search(
                [("company_id", "=", company_id), ("code", "=", code)], limit=1
            )
            if not branch:
                branch = branches.search(
                    [("company_id", "=", company_id), ("name", "=", name)], limit=1
                )
            if not branch or branch.warehouse_ids:
                continue

            warehouse = warehouses.search(
                [("company_id", "=", company_id), ("name", "=", warehouse_name)],
                limit=1,
            )
            if warehouse and not warehouse.chebu_branch_id:
                warehouse.write({"chebu_branch_id": branch.id})

        return True

    @api.model
    def _ensure_default_warehouses(self, company_id):
        """Create the documented warehouse set and map each retail warehouse to its branch."""
        company = self.env["res.company"].sudo().browse(company_id).exists()
        if not company:
            return False

        self._ensure_default_branches(company.id)
        branches = self.sudo().with_context(active_test=False)
        warehouses = self.env["stock.warehouse"].sudo().with_context(active_test=False)
        default_warehouses = [("Mumias Wholesale", "MWH", False)] + [
            (warehouse_name, code, code)
            for code, _branch_name, warehouse_name in DEFAULT_BRANCH_WAREHOUSES
        ]
        for warehouse_name, preferred_code, branch_code in default_warehouses:
            matches = warehouses.search(
                [("company_id", "=", company.id), ("name", "=", warehouse_name)],
                limit=2,
            )
            if len(matches) > 1:
                raise UserError(
                    "More than one warehouse named %s exists for %s. Resolve the duplicate before upgrading."
                    % (warehouse_name, company.display_name)
                )
            if matches:
                warehouse = matches
                if not warehouse.active:
                    warehouse.active = True
            else:
                code = preferred_code
                suffix = 2
                while warehouses.search_count(
                    [("company_id", "=", company.id), ("code", "=", code)]
                ):
                    suffix_text = str(suffix)
                    code = preferred_code[: 5 - len(suffix_text)] + suffix_text
                    suffix += 1
                warehouse = warehouses.create(
                    {
                        "name": warehouse_name,
                        "code": code,
                        "company_id": company.id,
                    }
                )

            if branch_code:
                branch = branches.search(
                    [("company_id", "=", company.id), ("code", "=", branch_code)],
                    limit=1,
                )
                if branch and warehouse.chebu_branch_id != branch:
                    warehouse.chebu_branch_id = branch
            elif warehouse.chebu_branch_id:
                warehouse.chebu_branch_id = False

        return True


class StockWarehouse(models.Model):
    _inherit = "stock.warehouse"

    chebu_branch_id = fields.Many2one(
        "chebu.inventory.branch",
        string="Operating Branch",
        index=True,
        check_company=True,
    )


class ResUsers(models.Model):
    _inherit = "res.users"

    assigned_branch_ids = fields.Many2many(
        "chebu.inventory.branch",
        "res_users_chebu_branch_rel",
        "user_id",
        "branch_id",
        string="Assigned Branches",
    )
    default_branch_id = fields.Many2one(
        "chebu.inventory.branch",
        string="Default Branch",
        check_company=True,
    )
    branch_access_all = fields.Boolean(
        string="Access All Branches",
        default=True,
        help="Disable this for staff who should only access their assigned branches.",
    )
    branch_ids = fields.Many2many(
        "chebu.inventory.branch",
        compute="_compute_branch_ids",
        string="Accessible Branches",
    )

    @api.depends("assigned_branch_ids", "branch_access_all", "company_ids")
    def _compute_branch_ids(self):
        Branch = self.env["chebu.inventory.branch"]
        for user in self:
            if user.branch_access_all:
                user.branch_ids = Branch.sudo().search(
                    [("company_id", "in", user.company_ids.ids), ("active", "=", True)]
                )
            else:
                user.branch_ids = user.sudo().assigned_branch_ids.filtered(
                    lambda branch: branch.company_id in user.company_ids
                )

    @api.constrains("default_branch_id", "assigned_branch_ids", "branch_access_all")
    def _check_default_branch_access(self):
        for user in self:
            if user.default_branch_id and user.default_branch_id.company_id not in user.company_ids:
                raise ValidationError("The default branch must belong to one of the user's companies.")
            if (
                not user.branch_access_all
                and user.default_branch_id
                and user.default_branch_id not in user.assigned_branch_ids
            ):
                raise ValidationError("The default branch must be one of the user's assigned branches.")
