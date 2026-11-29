# Copyright 2026 feaerfiundin
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
import base64
import json
import re
import unicodedata

from lxml import etree

from odoo import api, fields, models
from odoo.exceptions import UserError

from ..lib.compiler import CompileError, compile_fragment, compile_layout
from .rs_template import TEMPLATE_KEY, _template_ids

JSON_FORMAT = "report_studio"
JSON_FORMAT_VERSION = 1
MODULE_RE = re.compile(r"^[a-z][a-z0-9_]*$")
# Features that need Report Studio at print time (see the XML export).
STUDIO_ONLY = ("o_rs_page_header", "o_rs_page_footer", "o_rs_keep_together")


def _slug(text):
    text = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_") or "report"


class RsReport(models.Model):
    _inherit = "rs.report"

    # ----- JSON (export / import in Report Studio) -----

    def _used_templates(self):
        """Templates referenced by the active versions of these reports."""
        ids = set()
        for report in self:
            ids |= _template_ids(report.current_version_id.definition)
        templates = self.sudo().with_context(active_test=False).browse(sorted(ids)).exists()
        return templates.filtered(lambda r: r.report_kind == "template") - self

    def _export_json_data(self):
        reports = []
        templates = [
            {
                "id": template.id,
                "name": template.name,
                "model": template.model_name,
                "definition": json.loads(template.current_version_id.definition),
            }
            for template in self._used_templates()
        ]
        for report in self:
            paper = report.paperformat_id.sudo()
            reports.append(
                {
                    "name": report.name,
                    "model": report.model_name,
                    "mode": report.report_mode,
                    "kind": report.report_kind,
                    "definition": json.loads(report.current_version_id.definition),
                    "print": {
                        "print_name": report.print_name or False,
                        "paperformat": paper.get_external_id().get(paper.id) or paper.name or False,
                        "print_report_name": report.print_report_name or False,
                        "attachment": report.attachment or False,
                        "attachment_use": report.attachment_use,
                    },
                    "source_version": report.current_version_id.version_no,
                }
            )
        return {
            "format": JSON_FORMAT,
            "format_version": JSON_FORMAT_VERSION,
            "reports": reports,
            # Templates referenced by the reports (not exported themselves):
            # on import they are matched by name and model, or created.
            "templates": templates,
        }

    @api.model
    def _import_templates(self, items):
        """{old id: new id} of the templates of an export file."""
        mapping = {}
        for item in items or []:
            if not isinstance(item, dict) or not isinstance(item.get("definition"), dict):
                raise UserError(self.env._("Invalid template in the file."))
            model = self._get_model(item.get("model"))
            template = self.search(
                [("report_kind", "=", "template"), ("name", "=", item.get("name")),
                 ("model_id", "=", model.id)],
                limit=1,
            )
            if not template:
                template = self.with_context(
                    rs_initial_definition=json.dumps(item["definition"]),
                    rs_initial_comment=self.env._("Imported from a file"),
                ).create(
                    {"name": item.get("name") or self.env._("Imported template"),
                     "report_kind": "template", "model_id": model.id}
                )
            mapping[item.get("id")] = template.id
        return mapping

    @api.model
    def _remap_templates(self, definition, mapping):
        for child in definition.get("children") or []:
            if isinstance(child, dict) and child.get("type") == "template":
                if child.get("template_id") not in mapping:
                    raise UserError(
                        self.env._("The file does not contain a template used by a report.")
                    )
                child["template_id"] = mapping[child["template_id"]]
        return definition

    @api.model
    def import_reports(self, content):
        """Create reports from a JSON export; return their ids.

        Reports are created at version 1, active, out of the Print menu; a
        name already in use gets " (imported)".
        """
        if isinstance(content, bytes):
            content = content.decode("utf-8")
        try:
            data = json.loads(content)
        except (TypeError, ValueError) as exc:
            raise UserError(self.env._("The file is not valid JSON: %s", exc)) from exc
        if not isinstance(data, dict) or data.get("format") != JSON_FORMAT:
            raise UserError(self.env._("This is not a Report Studio export file."))
        if data.get("format_version", 0) > JSON_FORMAT_VERSION:
            raise UserError(
                self.env._("The file comes from a newer Report Studio: update the module.")
            )
        items = data.get("reports")
        if not isinstance(items, list) or not items:
            raise UserError(self.env._("The file contains no report."))
        existing = set(self.with_context(active_test=False).search([]).mapped("name"))
        template_ids = self._import_templates(data.get("templates"))
        ids = []
        for item in items:
            if not isinstance(item, dict) or not isinstance(item.get("definition"), dict):
                raise UserError(self.env._("Invalid report in the file."))
            name = (item.get("name") or "").strip() or self.env._("Imported report")
            if name in existing:
                name = self.env._("%s (imported)", name)
            existing.add(name)
            model = self._get_model(item.get("model"))
            self.env[model.model].check_access("read")
            settings = item.get("print") or {}
            vals = {
                "name": name,
                "model_id": model.id,
                "report_mode": "qweb" if item.get("mode") == "qweb" else "blocks",
                "report_kind": "block" if item.get("kind") == "block" else "report",
                "print_name": settings.get("print_name") or False,
                "print_report_name": settings.get("print_report_name") or False,
                "attachment": settings.get("attachment") or False,
                "attachment_use": bool(settings.get("attachment_use")),
            }
            paper = settings.get("paperformat")
            if paper:
                record = self.env.ref(paper, raise_if_not_found=False) if "." in paper else None
                if not record or record._name != "report.paperformat":
                    record = self.env["report.paperformat"].search([("name", "=", paper)], limit=1)
                vals["paperformat_id"] = record.id or False
            report = self.with_context(
                rs_initial_definition=json.dumps(
                    self._remap_templates(item["definition"], template_ids)
                ),
                rs_initial_comment=self.env._("Imported from a file"),
            ).create(vals)
            ids.append(report.id)
        return ids

    # ----- XML (data file of an Odoo module) -----

    def _export_xml(self, module):
        """Data file of an Odoo module with the QWeb templates and print
        actions of the reports (active versions)."""
        if not MODULE_RE.match(module or ""):
            raise UserError(
                self.env._(
                    "Invalid module name: lowercase letters, digits and "
                    "underscores, starting with a letter."
                )
            )
        root = etree.Element("odoo")
        used = set()
        # Templates referenced by the reports: QWeb templates of the module.
        template_keys = {}
        for template in self._used_templates():
            ident = "template_%s" % _slug(template.name)
            while ident in used:
                ident += "_2"
            used.add(ident)
            template_keys[TEMPLATE_KEY % template.id] = ident
            root.append(
                etree.Comment(
                    " Template %s (%s), Report Studio version %s "
                    % (template.name.replace("--", "-"), template.model_name,
                       template.current_version_id.version_no)
                )
            )
            root.append(self._xml_template(template.sudo()._fresh_arch(), ident, {}, module))
        for report in self:
            if report.report_kind == "layout":
                root.extend(report.sudo()._xml_layout(used, module))
                continue
            ident = base = "report_%s" % _slug(report.name)
            counter = 1
            while ident in used:
                counter += 1
                ident = "%s_%d" % (base, counter)
            used.add(ident)
            # Views, external ids: read in sudo (the user can read the report,
            # not ir.ui.view / ir.model.data).
            version = report.current_version_id.sudo()
            views = version.view_id | version.document_view_id
            root.append(
                etree.Comment(
                    " %s (%s), Report Studio version %s "
                    % (report.name.replace("--", "-"), report.model_name, version.version_no)
                )
            )
            # Compiled again from the active definition: the exported file gets
            # the current compiler output (e.g. fixes for wkhtmltopdf), the same
            # content as the saved version.
            archs = report.sudo()._fresh_report_archs(version)
            sources = list(archs.values())
            if any(marker in source for source in sources for marker in STUDIO_ONLY):
                root.append(
                    etree.Comment(
                        " Note: sections repeated on every page and the "
                        "'o_rs_keep_together' class need Report Studio at print time. "
                    )
                )
            keys = {view.key: "%s%s" % (ident, "_document" if view == version.document_view_id else "")
                    for view in views}
            keys.update(template_keys)
            # The page first: the main template calls it.
            for view in version.document_view_id | version.view_id:
                root.append(self._xml_template(archs[view.key], keys[view.key], keys, module))
            if report.report_kind == "report":
                root.append(report.sudo()._xml_action(ident, module))
        etree.indent(root, space="    ")
        body = etree.tostring(root, encoding="unicode")
        return '<?xml version="1.0" encoding="utf-8" ?>\n' + body + "\n"

    @api.model
    def _xml_template(self, arch, ident, keys, module):
        node = etree.fromstring(arch)
        template = etree.Element("template", id=ident)
        template.text = node.text
        for child in list(node):
            template.append(child)
        # Calls between the templates of the report use the module name.
        for element in template.iter():
            call = element.get("t-call")
            if call in keys:
                element.set("t-call", "%s.%s" % (module, keys[call]))
        return template

    def _xml_layout(self, used, module):
        """Document layout: its QWeb template and the report.layout record that
        offers it in Configure Document Layout (as web/data/report_layout.xml)."""
        self.ensure_one()
        ident = base = "layout_%s" % _slug(self.name)
        counter = 1
        while ident in used:
            counter += 1
            ident = "%s_%d" % (base, counter)
        used.add(ident)
        if not self.template_view_id:
            self._sync_template_view()
        nodes = [
            etree.Comment(
                " Document layout %s, Report Studio version %s: offered in Configure "
                "Document Layout "
                % (self.name.replace("--", "-"), self.current_version_id.version_no)
            ),
            self._xml_template(self._fresh_arch(), ident, {}, module),
        ]
        record = etree.Element("record", id="report_%s" % ident, model="report.layout")
        etree.SubElement(record, "field", name="name").text = self.name
        etree.SubElement(record, "field", name="sequence").text = "100"
        etree.SubElement(record, "field", name="view_id", ref=ident)
        nodes.append(record)
        return nodes

    def _fresh_arch(self):
        """Stable QWeb template of a template or document layout, compiled
        again from its active version."""
        self.ensure_one()
        definition = self.current_version_id.definition
        try:
            if self.report_kind == "layout":
                return compile_layout(definition, self.template_view_id.key or "x",
                                      resolver=self._resolve_field, gettext=self._gettext)
            return compile_fragment(definition, self.model_name, TEMPLATE_KEY % self.id,
                                    resolver=self._resolve_field, gettext=self._gettext)
        except CompileError:
            return self.template_view_id.arch_db

    def _fresh_report_archs(self, version):
        """{view key: arch} of a report version compiled again; the saved
        views when the definition no longer compiles."""
        self.ensure_one()
        saved = {view.key: view.arch_db for view in version.view_id | version.document_view_id}
        try:
            fresh = dict(self._compile(version.definition, version.view_id.key))
        except UserError:
            return saved
        return fresh if set(fresh) == set(saved) else saved

    def _xml_action(self, ident, module):
        self.ensure_one()
        record = etree.Element("record", id="action_%s" % ident, model="ir.actions.report")

        def field(name, value=None, **attrs):
            element = etree.SubElement(record, "field", name=name, **attrs)
            if value is not None:
                element.text = value

        field("name", self.print_name or self.name)
        field("model", self.model_name)
        field("report_type", "qweb-pdf")
        field("report_name", "%s.%s" % (module, ident))
        field("report_file", "%s.%s" % (module, ident))
        if self.print_report_name:
            field("print_report_name", self.print_report_name)
        if self.attachment:
            field("attachment", self.attachment)
            field("attachment_use", eval=str(bool(self.attachment_use)))
        paper_ref = self.paperformat_id.get_external_id().get(self.paperformat_id.id)
        if paper_ref:
            field("paperformat_id", ref=paper_ref)
        if self.in_print_menu and self.enabled and self.active:
            model_ref = self.model_id.get_external_id().get(self.model_id.id)
            if model_ref:
                field("binding_model_id", ref=model_ref)
                field("binding_type", "report")
        return record


class RsReportExport(models.TransientModel):
    """Popup "Export Report": format choice and download."""

    _name = "rs.report.export"
    _description = "Report Studio - Export"

    report_ids = fields.Many2many("rs.report", string="Reports")
    export_format = fields.Selection(
        [
            ("xml", "QWeb XML (data file of an Odoo module)"),
            ("json", "JSON (to import into Report Studio)"),
        ],
        string="Format",
        default="xml",
        required=True,
    )
    module_name = fields.Char(
        string="Module Technical Name",
        default="custom_reports",
        help="Technical name of the module that will contain the XML file: the "
        "references between templates use it.",
    )
    data = fields.Binary(readonly=True, attachment=False)
    filename = fields.Char(readonly=True)

    @api.model
    def default_get(self, fields_list):
        values = super().default_get(fields_list)
        ids = self.env.context.get("active_ids") or []
        if "report_ids" in fields_list and self.env.context.get("active_model") == "rs.report":
            values["report_ids"] = [(6, 0, ids)]
        return values

    def action_export(self):
        self.ensure_one()
        reports = self.report_ids
        if not reports:
            raise UserError(self.env._("Select at least one report."))
        reports.check_access("read")
        stem = _slug(reports.name) if len(reports) == 1 else "reports"
        if self.export_format == "json":
            content = json.dumps(reports._export_json_data(), indent=2, ensure_ascii=False)
            filename = "%s.report_studio.json" % stem
        else:
            content = reports._export_xml(self.module_name)
            filename = "%s.xml" % stem
        self.write({"data": base64.b64encode(content.encode("utf-8")), "filename": filename})
        return {
            "type": "ir.actions.act_url",
            "url": "/web/content/?model=%s&id=%s&field=data&filename_field=filename&download=true"
            % (self._name, self.id),
            "target": "self",
        }
