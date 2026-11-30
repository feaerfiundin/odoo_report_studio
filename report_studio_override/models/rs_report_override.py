# Copyright 2026 feaerfiundin
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
from odoo import api, fields, models
from odoo.exceptions import ValidationError

# Field of the "(Odoo)" copies of the substituted reports, and context key of
# their print action: printed from their Print menu entry, the standard report
# is rendered without substitution.
BASE_FLAG = "rs_base_report"
BASE_SUFFIX = " (Odoo)"


class RsReportOverride(models.Model):
    """A Report Studio report printed in place of a standard Odoo report.

    The substitution happens when the PDF is rendered (ir.actions.report), so
    it applies to every way of printing the standard report: Print buttons and
    Print menu, email templates that attach it, Send & Print of the invoices,
    customer portal. The records of the other modules are never changed: an
    update of those modules keeps the substitution, archiving it or
    uninstalling the module restores the standard report.
    """

    _name = "rs.report.override"
    _description = "Report Studio Substitution"
    _order = "model_id, original_report_id, company_id"

    active = fields.Boolean(default=True)
    original_report_id = fields.Many2one(
        "ir.actions.report",
        string="Standard Report",
        required=True,
        ondelete="cascade",
        domain=[
            ("report_type", "=", "qweb-pdf"),
            ("rs_managed", "=", False),
            (BASE_FLAG, "=", False),
        ],
        help="Odoo report replaced by the Report Studio report: every button, "
        "Print menu entry and email template that prints it gets the Report "
        "Studio report.",
    )
    original_report_name = fields.Char(
        related="original_report_id.report_name", store=True, index=True
    )
    model = fields.Char(related="original_report_id.model", store=True)
    model_id = fields.Many2one(
        "ir.model",
        string="Document",
        compute="_compute_model_id",
        store=True,
        ondelete="cascade",
    )
    rs_report_id = fields.Many2one(
        "rs.report",
        string="Report Studio Report",
        required=True,
        ondelete="cascade",
        domain="[('report_kind', '=', 'report'), ('model_name', '=', model)]",
    )
    company_id = fields.Many2one(
        "res.company",
        required=True,
        default=lambda self: self.env.company,
        help="The substitution applies to the documents of this company.",
    )
    in_print_menu = fields.Boolean(
        compute="_compute_usage",
        help="The standard report is listed in the Print menu of the document.",
    )
    mail_template_ids = fields.Many2many(
        "mail.template",
        compute="_compute_usage",
        string="Email Templates",
        help="Email templates that attach the standard report: they attach the "
        "Report Studio report.",
    )
    base_report_id = fields.Many2one(
        "ir.actions.report",
        compute="_compute_usage",
        string="Standard Report Entry",
        help="Print menu entry that still prints the standard Odoo report.",
    )
    warning = fields.Char(compute="_compute_warning")

    @api.depends("model")
    def _compute_model_id(self):
        for override in self:
            override.model_id = (
                self.env["ir.model"]._get(override.model) if override.model else False
            )

    @api.depends("original_report_id")
    def _compute_usage(self):
        Template = self.env["mail.template"].sudo().with_context(active_test=False)
        for override in self:
            original = override.original_report_id
            override.in_print_menu = bool(original.binding_model_id)
            override.mail_template_ids = (
                Template.search([("report_template_ids", "in", original.ids)])
                if original
                else False
            )
            override.base_report_id = self._base_report(original)

    @api.depends("rs_report_id.active", "rs_report_id.enabled")
    def _compute_warning(self):
        for override in self:
            rs_report = override.rs_report_id
            override.warning = (
                rs_report
                and not (rs_report.active and rs_report.enabled)
                and self.env._(
                    "The Report Studio report is disabled or archived: the "
                    "standard report is printed."
                )
            )

    @api.depends("original_report_id", "rs_report_id", "company_id")
    def _compute_display_name(self):
        for override in self:
            override.display_name = "%s → %s" % (
                override.original_report_id.name or "",
                override.rs_report_id.name or "",
            )

    @api.constrains("original_report_id", "rs_report_id", "company_id", "active")
    def _check_override(self):
        for override in self:
            original = override.original_report_id
            if original.rs_managed or original[BASE_FLAG]:
                raise ValidationError(
                    self.env._("Choose a standard Odoo report, not a Report Studio report.")
                )
            if override.rs_report_id.report_kind != "report":
                raise ValidationError(self.env._("Choose a Report Studio report."))
            if override.rs_report_id.model_name != original.model:
                raise ValidationError(
                    self.env._(
                        "The Report Studio report must print the same document "
                        "as the standard report (%(model)s).",
                        model=original.model,
                    )
                )
            if override.active and self.search_count([
                ("id", "!=", override.id),
                ("original_report_id", "=", original.id),
                ("company_id", "=", override.company_id.id),
            ]):
                raise ValidationError(
                    self.env._(
                        "%(report)s is already substituted in %(company)s.",
                        report=original.name,
                        company=override.company_id.name,
                    )
                )

    # ----- CRUD: "(Odoo)" entries and invoice flag -----

    @api.model_create_multi
    def create(self, vals_list):
        overrides = super().create(vals_list)
        overrides._sync()
        return overrides

    def write(self, vals):
        originals = self.original_report_id
        res = super().write(vals)
        if {"active", "original_report_id", "rs_report_id"} & set(vals):
            self._sync(originals)
        return res

    def unlink(self):
        originals = self.original_report_id
        res = super().unlink()
        self.browse()._sync(originals)
        return res

    def _sync(self, originals=None):
        originals = (originals or self.env["ir.actions.report"]) | self.original_report_id
        for original in originals.exists():
            self._sync_base_report(original)
        for override in self.exists().filtered("active"):
            override._sync_invoice_flag()

    @api.model
    def _base_report(self, original):
        if not original:
            return self.env["ir.actions.report"]
        return (
            self.env["ir.actions.report"]
            .sudo()
            .with_context(active_test=False)
            .search(
                [
                    ("report_name", "=", original.report_name),
                    (BASE_FLAG, "=", True),
                ],
                limit=1,
            )
        )

    @api.model
    def _sync_base_report(self, original):
        """Keep a "Name (Odoo)" Print menu entry of the standard report while
        it is substituted in some company (shown only in those companies, see
        ir.actions.actions.get_bindings)."""
        original = original.sudo()
        base = self._base_report(original)
        used = self.sudo().search_count([("original_report_id", "=", original.id)])
        if not used:
            base.unlink()
            return
        vals = {
            "binding_model_id": original.binding_model_id.id,
            "binding_type": original.binding_type,
            "paperformat_id": original.paperformat_id.id,
            "print_report_name": original.print_report_name,
            "groups_id": [(6, 0, original.groups_id.ids)],
        }
        if not base:
            vals.update({
                BASE_FLAG: True,
                # a view of the standard report: never stored as the document
                "attachment": False,
                "attachment_use": False,
            })
            if "is_invoice_report" in original._fields:
                vals["is_invoice_report"] = False
            base = original.copy(vals)
        else:
            base.write(vals)
        for lang, _name in self.env["res.lang"].get_installed():
            name = original.with_context(lang=lang).name
            base.with_context(lang=lang).name = name + BASE_SUFFIX

    def _sync_invoice_flag(self):
        """The accounting engine handles the invoice reports in a special way
        (company of the invoices, electronic invoice embedded in the PDF):
        the Report Studio report replacing one gets the same flag."""
        self.ensure_one()
        Report = self.env["ir.actions.report"]
        action = self.rs_report_id.action_id.sudo()
        if (
            action
            and "is_invoice_report" in Report._fields
            and hasattr(Report, "_is_invoice_report")
            and Report._is_invoice_report(self.original_report_id.id)
            and not action.is_invoice_report
        ):
            action.is_invoice_report = True

    # ----- substitution -----

    @api.model
    def _substitute(self, report, res_ids):
        """Print action replacing ``report`` (sudo ir.actions.report) for the
        records ``res_ids``, or an empty recordset.

        The company is the one of the records when they all share it, the
        current company otherwise."""
        if len(report) != 1 or report.report_type != "qweb-pdf":
            return self.env["ir.actions.report"]
        overrides = self.sudo().search([("original_report_name", "=", report.report_name)])
        if not overrides:
            return self.env["ir.actions.report"]
        company = self.env.company
        Model = self.env.get(report.model)
        if res_ids and Model is not None and "company_id" in Model._fields:
            companies = Model.sudo().browse(res_ids).exists().company_id
            if len(companies) == 1:
                company = companies
        override = overrides.filtered(lambda o: o.company_id == company)[:1]
        rs_report = override.rs_report_id
        if rs_report.active and rs_report.enabled and rs_report.action_id:
            return rs_report.action_id.sudo()
        return self.env["ir.actions.report"]

    def action_open_rs_report(self):
        self.ensure_one()
        return self.rs_report_id.get_formview_action()
