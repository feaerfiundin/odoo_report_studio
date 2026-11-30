# Copyright 2026 feaerfiundin
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
from odoo import api, fields, models

from .rs_report_override import BASE_FLAG


class IrActionsReport(models.Model):
    _inherit = "ir.actions.report"

    rs_base_report = fields.Boolean(
        string="Standard Report Entry (Report Studio)",
        copy=False,
        readonly=True,
        help="Print menu entry \"Name (Odoo)\" of a substituted report: it "
        "prints the standard report.",
    )
    rs_managed = fields.Boolean(
        string="Report Studio Report",
        compute="_compute_rs_managed",
        search="_search_rs_managed",
    )

    def _rs_action_ids(self):
        reports = self.env["rs.report"].sudo().with_context(active_test=False)
        return set(reports.search([("action_id", "!=", False)]).action_id.ids)

    def _compute_rs_managed(self):
        ids = self._rs_action_ids()
        for report in self:
            report.rs_managed = report.id in ids

    def _search_rs_managed(self, operator, value):
        if operator not in ("=", "!="):
            return NotImplemented
        positive = (operator == "=") == bool(value)
        return [("id", "in" if positive else "not in", list(self._rs_action_ids()))]

    # ----- substitution of the standard reports (rs.report.override) -----

    @api.model
    def _get_report(self, report_ref):
        """By report_name, the standard report and not its "(Odoo)" copy (same
        report_name): the copy has no attachment and no invoice flag."""
        report = super()._get_report(report_ref)
        if isinstance(report_ref, str) and len(report) == 1 and report[BASE_FLAG]:
            original = report.search(
                [("report_name", "=", report_ref), (BASE_FLAG, "=", False)], limit=1
            )
            report = original or report
        return report

    def unlink(self):
        # Substitutions of the deleted reports, through the ORM (see rs.report).
        self.env["rs.report.override"].sudo().with_context(active_test=False).search(
            [("original_report_id", "in", self.ids)]
        ).unlink()
        return super().unlink()

    def read(self, fields=None, load="_classic_read"):
        """The web client loads a report action with read() and sends its
        context to the PDF download: the "(Odoo)" entries carry the flag that
        prints the standard report."""
        result = super().read(fields, load=load)
        if not fields:
            bases = set(self.filtered(BASE_FLAG).ids)
            for vals in result:
                if vals.get("id") in bases:
                    vals["context"] = {BASE_FLAG: True}
        return result

    def _rs_substitute_ref(self, report_ref, res_ids):
        """report_name of the Report Studio report replacing ``report_ref``,
        or ``report_ref`` itself. The "(Odoo)" entries print the standard
        report (context flag)."""
        if self.env.context.get(BASE_FLAG) or not report_ref:
            return report_ref
        if isinstance(res_ids, int):
            res_ids = [res_ids]
        report = self._get_report(report_ref)
        substitute = self.env["rs.report.override"]._substitute(report, res_ids)
        return substitute.report_name if substitute else report_ref

    def _render_qweb_pdf(self, report_ref, res_ids=None, data=None):
        report_ref = self._rs_substitute_ref(report_ref, res_ids)
        return super()._render_qweb_pdf(report_ref, res_ids=res_ids, data=data)

    def _pre_render_qweb_pdf(self, report_ref, res_ids=None, data=None):
        report_ref = self._rs_substitute_ref(report_ref, res_ids)
        return super()._pre_render_qweb_pdf(report_ref, res_ids=res_ids, data=data)

    def _render_qweb_html(self, report_ref, docids, data=None):
        report_ref = self._rs_substitute_ref(report_ref, docids)
        return super()._render_qweb_html(report_ref, docids, data=data)
