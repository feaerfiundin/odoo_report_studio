# Copyright 2026 feaerfiundin
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
import json

from odoo import api, models
from odoo.exceptions import UserError

from ..lib.compiler import CompileError, compile_templates


class RsReport(models.Model):
    """Reusable blocks (custom content of the editor toolbox).

    A reusable block is an rs.report with report_kind "block": same page,
    versions, chatter, Active switch and archive as the reports, no print
    action. Its field paths are relative to its own model (e.g. res.partner:
    ``name``, ``street``). Inserted into a report of another model, the paths
    get the prefix of the linking field (``partner_id.name``). The insertion
    is a copy of the active version: later changes of the block do not touch
    the reports. Inactive or archived blocks are not offered.
    """

    _inherit = "rs.report"

    def _check_block(self, model_name, block):
        """The block must compile on its model (same rules as the reports)."""
        if model_name not in self.env:
            raise UserError(self.env._("Model %s not found.", model_name))
        self.env[model_name].check_access("read")
        if not isinstance(block, dict) or block.get("type") in (None, "column"):
            raise UserError(self.env._("This block cannot be saved as a reusable block."))
        try:
            compile_templates(
                {"children": [block]},
                model_name,
                "report_studio.rs_block_check",
                resolver=self._resolve_field,
                gettext=self._gettext,
            )
        except CompileError as exc:
            raise UserError(
                self.env._("Invalid block: %s", exc.translate(self._gettext))
            ) from exc

    @api.model
    def create_block_from_editor(self, name, model_name, block):
        """Save a block of the editor; paths already relative to model_name."""
        if isinstance(block, str):
            block = json.loads(block)
        if not (name or "").strip():
            raise UserError(self.env._("Enter the name of the block."))
        self._check_block(model_name, block)
        return (
            self.with_context(
                rs_initial_definition=json.dumps({"children": [block]}),
                rs_initial_comment=self.env._("Saved from the editor"),
            )
            .create(
                {
                    "name": name.strip(),
                    "report_kind": "block",
                    "model_id": self._get_model(model_name).id,
                }
            )
            .id
        )

    def _block_content(self):
        """Block inserted by the editor: the content of the active version
        (several blocks are wrapped in a plain section)."""
        self.ensure_one()
        children = self._current_version_children()
        if len(children) == 1:
            return children[0]
        return {"type": "section", "children": children}

    def _current_version_children(self):
        try:
            definition = json.loads(self.current_version_id.definition or "{}")
        except (TypeError, ValueError):
            return []
        return definition.get("children") or []

    @api.model
    def get_blocks_for_model(self, report_model, exclude_id=False):
        """Active blocks usable in a report of report_model.

        A block is usable when it is on the same model, or when the report
        model has many2one fields to the block model ("links").
        """
        if report_model not in self.env:
            return []
        fields_info = self.env[report_model].fields_get(
            attributes=["type", "relation", "string"]
        )
        result = []
        blocks = self.search(
            [("report_kind", "=", "block"), ("enabled", "=", True), ("id", "!=", exclude_id)]
        )
        for block in blocks:
            if block.report_mode != "blocks" or not block._current_version_children():
                continue
            links = sorted(
                (
                    {"name": name, "string": info.get("string") or name}
                    for name, info in fields_info.items()
                    if info["type"] == "many2one"
                    and info.get("relation") == block.model_name
                ),
                key=lambda link: link["string"],
            )
            same_model = block.model_name == report_model
            if not same_model and not links:
                continue
            content = block._block_content()
            result.append(
                {
                    "id": block.id,
                    "name": block.name,
                    "model": block.model_name,
                    "type": content.get("type"),
                    "same_model": same_model,
                    "links": links,
                    "definition": content,
                }
            )
        return result
