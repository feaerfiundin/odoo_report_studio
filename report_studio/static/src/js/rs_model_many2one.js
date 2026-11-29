/** @odoo-module **/
// Copyright 2026 feaerfiundin
// License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
import { registry } from "@web/core/registry";
import { Many2OneField, many2OneField } from "@web/views/fields/many2one/many2one_field";

// Model of a new report: a few suggestions (the most used business models
// first, see ir.model name_search) and "Search More..." for the full list.
export class RsModelMany2One extends Many2OneField {
    get Many2XAutocompleteProps() {
        return { ...super.Many2XAutocompleteProps, searchLimit: 3 }; // Odoo shows limit + 1 suggestions
    }
}

registry.category("fields").add("rs_model_many2one", {
    ...many2OneField,
    component: RsModelMany2One,
});
