# Copyright 2026 feaerfiundin
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
from .models.rs_report_override import BASE_FLAG


def uninstall_hook(env):
    """Remove the "(Odoo)" copies of the substituted reports: they are created
    by code, without an XML id, so the uninstall would leave them behind."""
    env["ir.actions.report"].sudo().with_context(active_test=False).search(
        [(BASE_FLAG, "=", True)]
    ).unlink()
