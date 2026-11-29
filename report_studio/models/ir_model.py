# Copyright 2026 feaerfiundin
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
from odoo import api, models
from odoo.osv import expression

# Models suggested first when choosing the model of a new report.
USEFUL_MODELS = (
    "sale.order",
    "account.move",
    "stock.picking",
    "purchase.order",
    "res.partner",
    "product.template",
)


class IrModel(models.Model):
    _inherit = "ir.model"

    @api.model
    def _search(self, domain, *args, **kwargs):
        """With the context key rs_report_models (model of a new report), only
        the models the user can use in a report (see rs.report.get_model_options)."""
        if self.env.context.get("rs_report_models"):
            allowed = [option["model"] for option in self.env["rs.report"].get_model_options()]
            domain = expression.AND([domain or [], [("model", "in", allowed)]])
        return super()._search(domain, *args, **kwargs)

    @api.model
    def name_search(self, name="", args=None, operator="ilike", limit=100):
        """For the model of a new report, with no text typed, the most used
        business models come first."""
        result = super().name_search(name, args, operator, limit)
        if name or not self.env.context.get("rs_report_models"):
            return result
        useful = self.search(list(args or []) + [("model", "in", USEFUL_MODELS)]).sorted(
            lambda model: USEFUL_MODELS.index(model.model)
        )
        first = [(model.id, model.display_name) for model in useful]
        ids = {model_id for model_id, _name in first}
        return (first + [item for item in result if item[0] not in ids])[:limit]
