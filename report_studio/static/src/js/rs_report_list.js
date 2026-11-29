/** @odoo-module **/
// Copyright 2026 feaerfiundin
// License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
import { registry } from "@web/core/registry";
import { listView } from "@web/views/list/list_view";
import { ListController } from "@web/views/list/list_controller";
import { useRef } from "@odoo/owl";
import { useService } from "@web/core/utils/hooks";
import { _t } from "@web/core/l10n/translation";

// Saved Layouts list: "New" and a click on a row open the Report Studio editor
// (client action) instead of the standard form. The editor opens on top of the
// list (breadcrumb), so search and filters are kept when going back.
function editorAction(name, params) {
    return { type: "ir.actions.client", tag: "report_studio.editor", name, params };
}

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

    async createRecord() {
        await this.actionService.doAction(editorAction(_t("New Report"), { new: true }));
    }

    async openRecord(record) {
        await this.actionService.doAction(
            editorAction(record.data.name, { report_id: record.resId })
        );
    }
}

registry.category("views").add("rs_report_list", {
    ...listView,
    Controller: RsReportListController,
});
