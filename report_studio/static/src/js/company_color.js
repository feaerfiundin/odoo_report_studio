/** @odoo-module **/
// Copyright 2026 feaerfiundin
// License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
import { Component } from "@odoo/owl";

// Color input with the colors of the company (Configure Document Layout):
// "primary" / "secondary" are stored instead of a fixed color and follow the
// company settings at print time. allowNone: "×" removes the color.
export class CompanyColorInput extends Component {
    static template = "report_studio.CompanyColorInput";
    static props = {
        value: { type: String, optional: true },
        onChange: Function,
        colors: Object, // labels.company_colors
        allowNone: { type: Boolean, optional: true },
        fallback: { type: String, optional: true },
        title: { type: String, optional: true },
    };

    get isCompany() {
        return this.props.value === "primary" || this.props.value === "secondary";
    }

    get shown() {
        const value = this.props.value;
        if (value === "primary") return this.props.colors.primary_value;
        if (value === "secondary") return this.props.colors.secondary_value;
        return value || this.props.fallback || "#ffffff";
    }

    toggle(which) {
        this.props.onChange(this.props.value === which ? "" : which);
    }
}
