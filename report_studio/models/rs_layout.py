# Copyright 2026 feaerfiundin
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
from odoo import api, fields, models
from odoo.exceptions import UserError

from ..lib.compiler import CompileError, compile_layout

LAYOUT_KEY = "report_studio.rs_layout_%s"
# Fields of the company used by Configure Document Layout: they exist on
# res.company and on its wizard (base.document.layout), whose preview renders
# the layout on the wizard itself.
LAYOUT_FIELDS = (
    "logo",
    "report_header",
    "company_details",
    "partner_id",
    "report_footer",
    "name",
    "vat",
    "phone",
    "email",
    "website",
    "country_id",
    "is_company_details_empty",
)


class RsReport(models.Model):
    """Document layouts: structures for Configure Document Layout.

    A document layout is an rs.report with report_kind "layout", always on
    res.company: fixed zones (header, before and after the document, footer)
    and the document content (customer address, title, document). Its active
    version is the stable QWeb template report_studio.rs_layout_<id>; while
    it is active, a report.layout record offers it in Configure Document
    Layout, where it is chosen for every printed document of a company. A
    layout chosen by a company cannot be deactivated, archived or deleted.
    """

    _inherit = "rs.report"

    report_layout_id = fields.Many2one(
        "report.layout", string="Layout in Configure Document Layout", readonly=True, copy=False
    )
    layout_company_ids = fields.Many2many(
        "res.company", string="Used by", compute="_compute_layout_company_ids"
    )

    def _layout_companies(self):
        """Companies whose Configure Document Layout uses this layout."""
        self.ensure_one()
        view = self.sudo().template_view_id
        Company = self.env["res.company"].sudo()
        if self.report_kind != "layout" or not view:
            return Company
        return Company.search([("external_report_layout_id", "=", view.id)])

    def _compute_layout_company_ids(self):
        for report in self:
            report.layout_company_ids = report._layout_companies()

    @api.model
    def _default_layout_definition(self):
        return {
            "children": [
                {
                    "type": "zone",
                    "zone": "header",
                    "children": [
                        {"type": "field", "path": "logo", "height": 15},
                        {"type": "field", "path": "report_header"},
                        {"type": "field", "path": "company_details"},
                    ],
                },
                {"type": "zone", "zone": "before", "children": []},
                {"type": "doc_content"},
                {"type": "zone", "zone": "after", "children": []},
                {
                    "type": "zone",
                    "zone": "footer",
                    "children": [
                        {"type": "separator", "style": "solid", "thickness": 1},
                        {"type": "field", "path": "report_footer"},
                        {"type": "page_number", "label": self.env._("Page"), "align": "right"},
                    ],
                },
            ]
        }

    @api.model
    def get_layout_fields(self):
        """Group "Document Layout" of the field selector (editor of a layout)."""
        info = self.env["res.company"].fields_get(LAYOUT_FIELDS, attributes=["type", "string", "relation"])
        wizard = self.env["base.document.layout"]._fields
        return [
            {"name": name, "string": info[name]["string"], "type": info[name]["type"],
             "relation": info[name].get("relation") or False}
            for name in LAYOUT_FIELDS
            if name in info and name in wizard
        ]

    # ----- stable QWeb template and Configure Document Layout -----

    def _sync_template_view(self):
        super()._sync_template_view()
        for layout in self.sudo().filtered(lambda r: r.report_kind == "layout"):
            key = LAYOUT_KEY % layout.id
            try:
                arch = compile_layout(
                    layout.current_version_id.definition,
                    key,
                    resolver=layout._resolve_field,
                    gettext=layout._gettext,
                )
            except CompileError as exc:
                raise UserError(
                    self.env._("Invalid document layout: %s", exc.translate(layout._gettext))
                ) from exc
            values = {"arch": arch, "name": "Report Studio layout - %s" % layout.name}
            if layout.template_view_id:
                layout.template_view_id.write(values)
            else:
                layout.template_view_id = self.env["ir.ui.view"].create(
                    dict(values, type="qweb", key=key)
                )
        self._sync_report_layout()

    def _check_layout_unused(self):
        for layout in self.sudo().filtered(lambda r: r.report_kind == "layout"):
            companies = layout._layout_companies()
            if companies:
                raise UserError(
                    self.env._(
                        "The document layout %(name)s is used by %(companies)s: choose another "
                        "layout in Configure Document Layout first.",
                        name=layout.name,
                        companies=", ".join(companies.mapped("name")),
                    )
                )

    def _sync_report_layout(self):
        """Offered in Configure Document Layout only while active."""
        for layout in self.sudo().filtered(lambda r: r.report_kind == "layout"):
            if layout.active and layout.enabled and layout.template_view_id:
                values = {"name": layout.name, "view_id": layout.template_view_id.id}
                if layout.report_layout_id:
                    layout.report_layout_id.write(values)
                else:
                    layout.report_layout_id = self.env["report.layout"].create(
                        dict(values, sequence=100)
                    )
            elif layout.report_layout_id:
                layout._check_layout_unused()
                layout.report_layout_id.unlink()

    def write(self, vals):
        result = super().write(vals)
        if {"active", "enabled", "name"} & set(vals):
            self._sync_report_layout()
        return result

    def unlink(self):
        layouts = self.filtered(lambda r: r.report_kind == "layout")
        layouts._check_layout_unused()
        records = layouts.sudo().report_layout_id
        views = layouts.sudo().template_view_id
        records.unlink()
        result = super().unlink()
        views.exists().unlink()
        return result

    def action_configure_document_layout(self):
        """Button of the layout page: Configure Document Layout of Odoo."""
        return self.env["ir.actions.actions"]._for_xml_id(
            "web.action_base_document_layout_configurator"
        )
