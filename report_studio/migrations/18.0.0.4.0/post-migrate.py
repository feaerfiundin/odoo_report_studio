# Copyright 2026 feaerfiundin
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
"""18.0.0.4.0: "Active" (enabled) and "Archived" (active) become two states.

Archived reports are not active; the others stay active.
"""


def migrate(cr, version):
    cr.execute("UPDATE rs_report SET enabled = active")
