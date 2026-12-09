/** @odoo-module **/

import { registry } from "@web/core/registry";
import { ListController } from "@web/views/list/list_controller";
import { listView } from "@web/views/list/list_view";

class CompanyDeviceListController extends ListController {
    importDevices() {
        const { context, resModel } = this.env.searchModel;
        return this.actionService.doAction({
            type: "ir.actions.client",
            tag: "import",
            params: { active_model: resModel, context },
        });
    }

    exportDevices() {
        return this.onExportData();
    }
}

registry.category("views").add("company_device_list", {
    ...listView,
    Controller: CompanyDeviceListController,
    buttonTemplate: "CompanyDevices.ListView.Buttons",
});
