# Copyright 2026 feaerfiundin
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
{
    "name": "Report Studio Substitutions",
    "summary": "Print and email the Report Studio reports in place of the "
    "standard Odoo reports",
    "version": "18.0.0.1.0",
    "development_status": "Beta",
    "category": "Reporting",
    "website": "https://github.com/feaerfiundin/odoo_report_studio",
    "author": "feaerfiundin",
    "maintainers": ["feaerfiundin"],
    "license": "AGPL-3",
    "depends": ["report_studio"],
    "data": [
        "security/ir.model.access.csv",
        "security/rs_report_override_security.xml",
        "views/rs_report_override_views.xml",
    ],
    "uninstall_hook": "uninstall_hook",
    "installable": True,
    "application": False,
}
