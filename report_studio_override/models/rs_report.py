# Copyright 2026 feaerfiundin
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
from odoo import models


class RsReport(models.Model):
    _inherit = "rs.report"

    def unlink(self):
        # Through the ORM, not the database cascade: the substitutions remove
        # their "(Odoo)" Print menu entries.
        self.env["rs.report.override"].sudo().with_context(active_test=False).search(
            [("rs_report_id", "in", self.ids)]
        ).unlink()
        return super().unlink()
