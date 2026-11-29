# Copyright 2026 feaerfiundin
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
import json

from odoo import api, fields, models
from odoo.exceptions import UserError

from ..lib.compiler import CompileError, compile_fragment

TEMPLATE_KEY = "report_studio.rs_template_%s"


def _template_ids(definition):
    """Ids of the templates referenced by a definition (JSON string)."""
    try:
        children = json.loads(definition or "{}").get("children") or []
    except (TypeError, ValueError, AttributeError):
        return set()
    return {
        child.get("template_id")
        for child in children
        if isinstance(child, dict) and child.get("type") == "template"
    }


class RsReport(models.Model):
    """Templates: page level reusable content.

    A template is an rs.report with report_kind "template": same page as the
    reports without print settings (versions, notes, JSON, QWeb / XML,
    chatter, Active switch, archive). Unlike the reusable blocks it is not
    copied: a report holds a reference (block "template", page level only)
    and every print uses the active version of the template, through a stable
    QWeb template (report_studio.rs_template_<id>) kept on the active version.
    It is changed only from the template itself.
    """

    _inherit = "rs.report"

    template_view_id = fields.Many2one(
        "ir.ui.view", string="Template View", readonly=True, copy=False
    )

    # ----- stable QWeb template -----

    def _template_info(self, template_id):
        """Compiler callback: key, model and name of a template (None if missing)."""
        template = self.sudo().with_context(active_test=False).browse(template_id).exists()
        if not template or template.report_kind != "template":
            return None
        if not template.template_view_id:
            template._sync_template_view()
        return {
            "key": TEMPLATE_KEY % template.id,
            "model": template.model_name,
            "name": template.name,
        }

    def _sync_template_view(self):
        """Point the stable QWeb template to the active version."""
        for template in self.sudo().filtered(lambda r: r.report_kind == "template"):
            key = TEMPLATE_KEY % template.id
            try:
                arch = compile_fragment(
                    template.current_version_id.definition or '{"children": []}',
                    template.model_name,
                    key,
                    resolver=template._resolve_field,
                    gettext=template._gettext,
                )
            except CompileError as exc:
                raise UserError(
                    self.env._("Invalid template: %s", exc.translate(template._gettext))
                ) from exc
            values = {"arch": arch, "name": "Report Studio template - %s" % template.name}
            if template.template_view_id:
                template.template_view_id.write(values)
            else:
                template.template_view_id = self.env["ir.ui.view"].create(
                    dict(values, type="qweb", key=key)
                )

    def write(self, vals):
        result = super().write(vals)
        if "current_version_id" in vals:
            self._sync_template_view()
        return result

    def _reports_using_templates(self):
        """Reports whose active version or draft references these templates."""
        ids = set(self.ids)
        users = self.browse()
        reports = self.sudo().with_context(active_test=False).search([("report_kind", "=", "report")])
        for report in reports:
            definitions = report.version_ids.mapped("definition") + [report.draft_definition]
            if any(_template_ids(definition) & ids for definition in definitions):
                users |= report
        return users

    def unlink(self):
        templates = self.filtered(lambda r: r.report_kind == "template")
        if templates:
            # Reports deleted together with the template do not count.
            users = templates._reports_using_templates() - self
            if users:
                raise UserError(
                    self.env._(
                        "The template is used by these reports (also in old versions or "
                        "drafts): %s. Archive it instead.",
                        ", ".join(users.mapped("name")),
                    )
                )
        views = templates.sudo().template_view_id
        result = super().unlink()
        views.exists().unlink()
        return result

    # ----- editor -----

    @api.model
    def get_templates_for_model(self, report_model):
        """Active templates usable in a report of report_model: same model, or
        reached by a many2one field of the report model ("links")."""
        if report_model not in self.env:
            return []
        fields_info = self.env[report_model].fields_get(attributes=["type", "relation", "string"])
        result = []
        for template in self.search([("report_kind", "=", "template"), ("enabled", "=", True)]):
            links = sorted(
                (
                    {"name": name, "string": info.get("string") or name}
                    for name, info in fields_info.items()
                    if info["type"] == "many2one" and info.get("relation") == template.model_name
                ),
                key=lambda link: link["string"],
            )
            same_model = template.model_name == report_model
            if not same_model and not links:
                continue
            result.append(
                {
                    "id": template.id,
                    "name": template.name,
                    "model": template.model_name,
                    "same_model": same_model,
                    "links": links,
                    "version": template.current_version_id.version_no,
                }
            )
        return result

    @api.model
    def create_template_from_editor(self, name, model_name, children):
        """"Save as Template": the blocks of the page become a new template
        (template references are left out: a template cannot contain them)."""
        if not (name or "").strip():
            raise UserError(self.env._("Enter the name of the template."))
        if isinstance(children, str):
            children = json.loads(children)
        children = [
            child for child in children or []
            if isinstance(child, dict) and child.get("type") != "template"
        ]
        if not children:
            raise UserError(self.env._("The page has no blocks to save as a template."))
        return (
            self.with_context(
                rs_initial_definition=json.dumps({"children": children}),
                rs_initial_comment=self.env._("Saved from the editor"),
            )
            .create(
                {
                    "name": name.strip(),
                    "report_kind": "template",
                    "model_id": self._get_model(model_name).id,
                }
            )
            .id
        )
