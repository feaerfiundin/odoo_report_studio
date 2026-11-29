/** @odoo-module **/
// Copyright 2026 feaerfiundin
// License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
import { registry } from "@web/core/registry";
import { listView } from "@web/views/list/list_view";
import { ListController } from "@web/views/list/list_controller";
import { useRef } from "@odoo/owl";
import { useService } from "@web/core/utils/hooks";
import { _t } from "@web/core/l10n/translation";

// Saved Layouts list: the standard list (New and a click on a row open the
// report page), plus the Import button for Report Studio JSON files.

export class RsReportListController extends ListController {
    static template = "report_studio.RsReportListView";

    setup() {
        super.setup();
        this.importInput = useRef("importInput");
        this.notificationService = useService("notification");
        this.ormService = useService("orm");
    }

    onClickImport() {
        this.importInput.el.value = "";
        this.importInput.el.click();
    }

    // Import the reports of a JSON file exported by Report Studio.
    async onImportFile(ev) {
        const file = ev.target.files[0];
        if (!file) {
            return;
        }
        try {
            const ids = await this.ormService.call("rs.report", "import_reports", [await file.text()]);
            this.notificationService.add(_t("Reports imported: %s", ids.length), { type: "success" });
            await this.model.load();
        } catch (error) {
            const message = error?.data?.message || error?.message || _t("Import failed");
            this.notificationService.add(message, { type: "danger" });
        }
    }
}

registry.category("views").add("rs_report_list", {
    ...listView,
    Controller: RsReportListController,
});
