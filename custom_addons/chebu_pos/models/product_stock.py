from odoo import api, models


class ProductProduct(models.Model):
    _inherit = "product.product"

    @api.model
    def _load_pos_data_fields(self, config_id):
        loaded_fields = super()._load_pos_data_fields(config_id)
        if "qty_available" not in loaded_fields:
            loaded_fields.append("qty_available")
        return loaded_fields

    def _load_pos_data(self, data):
        result = super()._load_pos_data(data)
        config_id = data["pos.config"]["data"][0]["id"]
        config = self.env["pos.config"].browse(config_id)
        warehouse = config.warehouse_id or config.picking_type_id.warehouse_id
        products = self.with_company(config.company_id).browse(
            [product["id"] for product in result["data"]]
        )
        if warehouse:
            products = products.with_context(warehouse_id=warehouse.id)
        quantities = {
            product["id"]: product["qty_available"]
            for product in products.read(["qty_available"], load=False)
        }
        for product in result["data"]:
            product["qty_available"] = quantities.get(product["id"], 0.0)
        return result
