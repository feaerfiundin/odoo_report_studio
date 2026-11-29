# Copyright 2026 feaerfiundin
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
"""Reusable blocks become Report Studio records of type "block" (page,
versions, chatter, Active switch, archive).

End migration: it runs when all the modules are loaded, so the models of the
blocks (e.g. account.move, not a dependency) are in the registry. Each block
in a savepoint; the old rs_block table is dropped only when all the blocks
are migrated."""
import json
import logging

from odoo import SUPERUSER_ID, api

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    cr.execute("SELECT to_regclass('rs_block')")
    if not cr.fetchone()[0]:
        return
    env = api.Environment(cr, SUPERUSER_ID, {})
    cr.execute("SELECT name, model_name, definition, user_id FROM rs_block ORDER BY id")
    Report = env["rs.report"]
    failed = 0
    for name, model_name, definition, user_id in cr.fetchall():
        model = env["ir.model"]._get(model_name)
        if not model or model_name not in env:
            _logger.warning("Reusable block %s not migrated: model %s not found", name, model_name)
            failed += 1
            continue
        try:
            with cr.savepoint():
                block = json.loads(definition)
                Report.with_user(user_id or SUPERUSER_ID).sudo().with_context(
                    rs_initial_definition=json.dumps({"children": [block]}),
                    rs_initial_comment="Migrated reusable block",
                ).create({"name": name, "report_kind": "block", "model_id": model.id})
        except Exception:  # noqa: BLE001 - keep migrating the other blocks
            _logger.exception("Reusable block %s not migrated", name)
            failed += 1
    if failed:
        _logger.warning("%s reusable blocks not migrated: table rs_block kept", failed)
    else:
        cr.execute("DROP TABLE rs_block CASCADE")
