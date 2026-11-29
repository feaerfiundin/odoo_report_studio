# Copyright 2026 feaerfiundin
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
import base64
import json
import tempfile

from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import TransactionCase, new_test_user, tagged
from odoo.tools.safe_eval import safe_eval


@tagged("post_install", "-at_install")
class TestRsReport(TransactionCase):
    def setUp(self):
        super().setUp()
        self.model = self.env["ir.model"]._get("sale.order")
        self.report = self.env["rs.report"].create({
            "name": "Test report",
            "model_id": self.model.id,
        })

    def test_initial_version_and_action(self):
        self.assertEqual(self.report.version_count, 1)
        self.assertTrue(self.report.action_id)
        self.assertEqual(
            self.report.action_id.report_name,
            self.report.current_version_id.view_id.key,
        )

    def test_new_version_and_restore(self):
        definition = {"type": "page", "children": [{"type": "text", "content": "Ciao"}]}
        v2 = self.report._create_version(json.dumps(definition), comment="test")
        self.assertEqual(self.report.current_version_id, v2)
        self.assertEqual(self.report.action_id.report_name, v2.view_id.key)
        v1 = self.report.version_ids.filtered(lambda v: v.version_no == 1)
        v3 = self.report.action_restore_version(v1)
        self.assertEqual(v3.version_no, 3)
        self.assertEqual(self.report.current_version_id, v3)

    def test_version_content_is_immutable_comment_is_not(self):
        version = self.report.version_ids[0]
        with self.assertRaises(UserError):
            version.write({"definition": json.dumps({"children": []})})
        self.report.set_version_comment(version.id, "New comment")
        self.assertEqual(version.comment, "New comment")

    def test_draft_activate_and_delete_versions(self):
        definition = json.dumps({"children": [{"type": "text", "content": "v2"}]})
        v1 = self.report.current_version_id
        v2 = self.report.version_ids.browse(self.report.action_save_version(definition, "two"))
        # draft: saved, not printed, consumed by the next version
        draft = json.dumps({"children": [{"type": "text", "content": "draft"}]})
        self.report.save_draft(draft, "work in progress")
        self.assertEqual(self.report.draft_definition, draft)
        self.assertEqual(self.report.current_version_id, v2)
        self.assertEqual(self.report.action_id.report_name, v2.view_id.key)
        self.report.action_save_version(draft, self.report.draft_comment)
        self.assertFalse(self.report.draft_definition)
        self.assertEqual(self.report.current_version_id.comment, "work in progress")
        self.report.save_draft(draft)
        self.report.discard_draft()
        self.assertFalse(self.report.draft_definition)
        # activate an older version without copying it
        count = self.report.version_count
        self.report.activate_version_by_id(v1.id)
        self.assertEqual(self.report.current_version_id, v1)
        self.assertEqual(self.report.action_id.report_name, v1.view_id.key)
        self.assertEqual(self.report.version_count, count)
        # delete an old version (and its view), never the active one
        view = v2.view_id
        self.report.delete_version_by_id(v2.id)
        self.assertFalse(v2.exists())
        self.assertFalse(view.exists())
        with self.assertRaises(UserError):
            self.report.delete_version_by_id(v1.id)
        viewer = new_test_user(self.env, login="rs_versions_viewer",
                               groups="base.group_user,report_studio.group_rs_viewer")
        with self.assertRaises(AccessError):
            self.report.with_user(viewer).set_version_comment(v1.id, "no")
        with self.assertRaises(AccessError):
            self.report.with_user(viewer).save_draft(draft)

    def test_reusable_block_linked_by_many2one(self):
        Report = self.env["rs.report"]
        section = {"type": "section", "title": {"text": "Customer"}, "children": [
            {"type": "field", "path": "name"}, {"type": "field", "path": "street"}]}
        block_id = Report.create_block_from_editor("Customer data", "res.partner", section)
        with self.assertRaises(UserError):
            Report.create_block_from_editor("Bad", "res.partner",
                                            {"type": "field", "path": "missing_field"})
        with self.assertRaises(UserError):
            Report.create_block_from_editor(" ", "res.partner", section)
        usable = {b["id"]: b for b in Report.get_blocks_for_model("sale.order")}
        self.assertIn(block_id, usable)
        links = [link["name"] for link in usable[block_id]["links"]]
        self.assertIn("partner_id", links)
        self.assertIn("partner_shipping_id", links)
        self.assertFalse(usable[block_id]["same_model"])
        self.assertEqual(usable[block_id]["definition"], section)
        # a model without links to res.partner does not get it
        self.assertNotIn(block_id, [b["id"] for b in Report.get_blocks_for_model("uom.uom")])
        same = {b["id"]: b for b in Report.get_blocks_for_model("res.partner")}
        self.assertTrue(same[block_id]["same_model"])
        # not offered to itself
        self.assertNotIn(block_id, [b["id"] for b in Report.get_blocks_for_model("res.partner", block_id)])

    def test_reusable_block_lifecycle(self):
        Report = self.env["rs.report"]
        block = Report.browse(Report.create_block_from_editor(
            "Footer", "sale.order", {"type": "text", "content": "Thanks"}))
        self.assertEqual(block.report_kind, "block")
        self.assertFalse(block.action_id)                     # never printed
        with self.assertRaises(UserError):
            block.action_add_print_menu()
        self.assertNotIn(block, Report.search([("report_kind", "=", "report")]))
        self.assertNotIn("report:%s" % block.id, [i["key"] for i in Report.get_source_catalog()])
        # versions as the reports; the active one is inserted
        block.action_save_version(json.dumps({"children": [
            {"type": "text", "content": "Thank you"}, {"type": "separator"}]}), "two blocks")
        self.assertEqual(block.version_count, 2)
        self.assertFalse(block.action_id)
        offered = {b["id"]: b for b in Report.get_blocks_for_model("sale.order")}
        self.assertEqual(offered[block.id]["definition"]["type"], "section")
        self.assertEqual(len(offered[block.id]["definition"]["children"]), 2)
        block.activate_version_by_id(block.version_ids.filtered(lambda v: v.version_no == 1).id)
        offered = {b["id"]: b for b in Report.get_blocks_for_model("sale.order")}
        self.assertEqual(offered[block.id]["definition"]["content"], "Thanks")
        # inactive or archived: not offered
        block.enabled = False
        self.assertNotIn(block.id, [b["id"] for b in Report.get_blocks_for_model("sale.order")])
        block.enabled = True
        block.action_archive()
        self.assertFalse(block.enabled)
        self.assertNotIn(block.id, [b["id"] for b in Report.get_blocks_for_model("sale.order")])
        with self.assertRaises(UserError):
            block.name = "Changed"
        # new block from the blocks page (default_report_kind from the action)
        page_block = Report.with_context(default_report_kind="block").create(
            {"name": "From page", "setup_model_id": self.env["ir.model"]._get("res.partner").id})
        self.assertEqual(page_block.report_kind, "block")
        self.assertFalse(page_block.action_id)
        # JSON export / import keeps the type
        data = page_block._export_json_data()
        self.assertEqual(data["reports"][0]["kind"], "block")
        imported = Report.browse(Report.import_reports(json.dumps(data)))
        self.assertEqual(imported.report_kind, "block")

    def test_invalid_field_is_rejected(self):
        bad = {"type": "page", "children": [{"type": "field", "path": "missing_field"}]}
        with self.assertRaises(UserError):
            self.report._create_version(json.dumps(bad))

    def test_table_source_must_be_x2many(self):
        bad = {"type": "page", "children": [{
            "type": "table",
            "source": "partner_id",
            "columns": [{"path": "name"}],
        }]}
        with self.assertRaises(UserError):
            self.report._create_version(json.dumps(bad))

    def test_preview_rejects_invalid_definition_before_rendering(self):
        bad = {"type": "page", "children": [{"type": "field", "path": "missing_field"}]}
        with self.assertRaises(UserError):
            self.report._render_preview_pdf(json.dumps(bad), res_id=1)

    def test_copy_version_creates_report_without_history(self):
        definition = {"type": "page", "children": [{"type": "text", "content": "Copy"}]}
        self.report._create_version(json.dumps(definition), comment="v2")
        source_version = self.report.current_version_id
        copy = self.report.action_copy_version_to_new_report(source_version, name="New")
        self.assertEqual(copy.name, "New")
        self.assertEqual(copy.version_count, 1)
        self.assertEqual(copy.current_version_id.version_no, 1)
        self.assertEqual(copy.current_version_id.definition, source_version.definition)
        self.assertEqual(self.report.version_count, 2)

    def test_active_and_archived_states(self):
        self.report.action_add_print_menu()
        self.assertTrue(self.report.enabled)
        self.assertTrue(self.report.action_id.binding_model_id)
        # inactive: out of the Print menu, still listed
        self.report.enabled = False
        self.assertFalse(self.report.action_id.binding_model_id)
        self.assertIn(self.report, self.env["rs.report"].search([]))
        self.report.enabled = True
        self.assertEqual(self.report.action_id.binding_model_id, self.report.model_id)
        # archived: loses Active, cannot be activated until restored
        self.report.action_archive()
        self.assertFalse(self.report.enabled)
        self.assertFalse(self.report.action_id.binding_model_id)
        with self.assertRaises(UserError):
            self.report.enabled = True
        self.report.action_unarchive()
        self.assertFalse(self.report.enabled)     # restored, still inactive
        self.report.enabled = True
        self.assertEqual(self.report.action_id.binding_model_id, self.report.model_id)

    def test_print_menu_only_with_button(self):
        """A new report is not in the Print menu until it is added."""
        action = self.report.action_id
        self.assertFalse(self.report.in_print_menu)
        self.assertFalse(action.binding_model_id)
        self.report.action_add_print_menu()
        self.assertEqual(action.binding_model_id, self.model)
        self.assertEqual(action.binding_type, "report")
        # a new version does not change the choice
        self.report._create_version(json.dumps({"children": []}))
        self.assertEqual(action.binding_model_id, self.model)
        self.report.action_remove_print_menu()
        self.assertFalse(action.binding_model_id)
        self.report.enabled = False
        with self.assertRaises(UserError):
            self.report.action_add_print_menu()
        self.report.enabled = True
        self.report.active = False
        with self.assertRaises(UserError):
            self.report.action_add_print_menu()

    def test_print_settings_copied_to_action(self):
        paper = self.env["report.paperformat"].search([], limit=1)
        self.report.write({
            "print_name": "Print order",
            "paperformat_id": paper.id,
            "print_report_name": "'Order - %s' % object.name",
            "attachment": "(object.name + '.pdf')",
            "attachment_use": True,
        })
        action = self.report.action_id
        self.assertEqual(action.name, "Print order")
        self.assertEqual(action.paperformat_id, paper)
        self.assertEqual(action.print_report_name, "'Order - %s' % object.name")
        self.assertEqual(action.attachment, "(object.name + '.pdf')")
        self.assertTrue(action.attachment_use)
        # empty menu name: back to the report name
        self.report.print_name = False
        self.assertEqual(action.name, "Test report")
        with self.assertRaises(ValidationError):
            self.report.print_report_name = "'Order' %"

    def test_print_page_roles(self):
        editor = new_test_user(self.env, login="rs_print_editor",
                               groups="base.group_user,report_studio.group_rs_editor")
        viewer = new_test_user(self.env, login="rs_print_viewer",
                               groups="base.group_user,report_studio.group_rs_viewer")
        paper = self.env["report.paperformat"].search([], limit=1)
        as_editor = self.report.with_user(editor)
        as_editor.action_add_print_menu()
        as_editor.write({"paperformat_id": paper.id, "print_name": "From editor"})
        self.assertEqual(self.report.action_id.binding_model_id, self.model)
        self.assertEqual(self.report.action_id.name, "From editor")
        with self.assertRaises(AccessError):
            self.report.with_user(viewer).action_remove_print_menu()
        self.assertTrue(self.report.with_user(viewer).in_print_menu)  # reading allowed
        # page and menu
        action = self.env.ref("report_studio.action_rs_report_print")
        menu = self.env.ref("report_studio.menu_report_studio_print")
        self.assertEqual(menu.action, action)
        self.assertEqual(menu.parent_id, self.env.ref("report_studio.menu_report_studio_root"))
        form = self.env["rs.report"].with_user(editor).get_views(
            [(self.env.ref("report_studio.rs_report_print_view_form").id, "form")])["views"]["form"]["arch"]
        self.assertIn("action_add_print_menu", form)
        form_viewer = self.env["rs.report"].with_user(viewer).get_views(
            [(self.env.ref("report_studio.rs_report_print_view_form").id, "form")])["views"]["form"]["arch"]
        self.assertNotIn("action_add_print_menu", form_viewer)

    def test_saved_layouts_list_filters(self):
        action = self.env.ref("report_studio.action_rs_report_list")
        self.assertEqual(self.env.ref("report_studio.menu_report_studio_root").action, action)
        self.assertEqual(self.env.ref("report_studio.menu_report_studio_layouts").action, action)
        context = safe_eval(action.context)
        self.assertFalse(context)  # no default filter, archived hidden as in Odoo
        inactive = self.report.copy({"name": "Inactive"})
        inactive.enabled = False
        archived = self.report.copy({"name": "Archived"})
        archived.action_archive()
        Report = self.env["rs.report"].with_context(context)
        domain = safe_eval(action.domain)           # only reports, not blocks or templates
        self.assertEqual(domain, [("report_kind", "=", "report")])
        everything = Report.search(domain)
        self.assertIn(self.report, everything)
        self.assertIn(inactive, everything)
        self.assertNotIn(archived, everything)
        # filters of the search view
        search = self.env.ref("report_studio.rs_report_view_search").arch_db
        self.assertIn("filter_inactive", search)
        self.assertEqual(Report.search(domain + [("enabled", "=", False)]), inactive)  # Inactive
        self.assertEqual(Report.search(domain + [("active", "=", False)]), archived)   # Archived
        # List and search load; Active follows Last Modified.
        views = Report.get_views([(action.view_id.id, "list"), (action.search_view_id.id, "search")])
        arch = views["views"]["list"]["arch"]
        self.assertIn('js_class="rs_report_list"', arch)
        self.assertLess(arch.index('name="write_date"'), arch.index('name="enabled"'))

    def test_render_canvas_marks_blocks_with_real_data(self):
        order = self._sale_order()
        definition = json.dumps({"children": [
            {"type": "field", "path": "name"},
            {"type": "field", "path": ""},
            {"type": "if", "path": "amount_total", "op": "<", "value": 0,
             "children": [{"type": "text", "content": "Hidden"}]},
        ]})
        views_before = self.env["ir.ui.view"].sudo().search_count([])
        html = self.report.render_canvas(definition, order.id)
        self.assertIn('data-rs-path="0"', html)
        self.assertIn(order.name, html)
        self.assertIn("o_rs_cv_invalid", html)          # empty field: placeholder
        self.assertIn("Condition false", html)  # "if" always selectable
        self.assertNotIn("Hidden", html)
        # temporary view and action deleted
        self.assertEqual(self.env["ir.ui.view"].sudo().search_count([]), views_before)
        with self.assertRaises(UserError):
            self.report.render_canvas(definition, 0)

    def test_fonts_label_and_widths_in_pdf_template(self):
        order = self._sale_order()
        definition = json.dumps({"children": [
            {"type": "text", "content": "Title", "font": {"size": 18, "bold": True}},
            {"type": "field", "path": "name", "label": "Order no.", "label_font": {"italic": True}},
            {"type": "table", "source": "order_line", "head_font": {"underline": True},
             "margins": {"left": 4},
             "columns": [{"path": "name", "label": "Description", "width": 75, "locked": True},
                         {"path": "product_uom_qty", "label": "Qty", "width": 25}]},
        ]})
        version = self.report._create_version(definition)
        self.assertIn("font-size: 18pt; font-weight: bold", version.arch)
        self.assertIn("width: 75%", version.arch)
        self.assertIn('<div style="padding: 0mm 0mm 0mm 4mm">', version.arch)
        html = self.report.render_canvas(definition, order.id)
        self.assertIn("Order no.", html)
        self.assertIn(order.name, html)

    def test_layout_blocks_save_and_canvas(self):
        order = self._sale_order()
        definition = json.dumps({"children": [
            {"type": "section", "margins": {"left": 10}, "children": [
                {"type": "columns", "divider": True, "children": [
                    {"type": "column", "margins": {"right": 2}, "children": [{"type": "field", "path": "name"}]},
                    {"type": "column", "children": []},
                ]},
            ]},
            {"type": "separator", "style": "dotted", "thickness": 2},
            {"type": "spacer", "height": 20},
            {"type": "page_break"},
        ]})
        version = self.report._create_version(definition)
        self.assertIn("border-left: 1px solid #333", version.arch)
        self.assertIn("page-break-after: always", version.arch)
        html = self.report.render_canvas(definition, order.id)
        self.assertIn('data-rs-path="0.0.1" data-rs-type="column"', html)
        self.assertIn("Empty column", html)
        self.assertIn("Page break", html)
        self.assertIn(order.name, html)

    def test_text_alignment_child_wins(self):
        order = self._sale_order()
        definition = json.dumps({"children": [
            {"type": "section", "align": "right", "children": [
                {"type": "text", "content": "Centered\nSecond line", "align": "center"},
                {"type": "field", "path": "name"},
                {"type": "field", "path": "name", "label": "N.", "align": "center"},
            ]},
            {"type": "table", "source": "order_line", "align": "center",
             "columns": [{"path": "name", "label": "Description", "align": "left"}]},
        ]})
        version = self.report._create_version(definition)
        self.assertIn('<div class="page" style="text-align: left">', version.arch)
        self.assertIn('<div style="text-align: right">', version.arch)
        self.assertIn('<p style="text-align: center">Centered<br/>Second line</p>', version.arch)
        self.assertIn('<th style="text-align: left">Description</th>', version.arch)
        self.assertIn('<div style="text-align: center"><span><span class="o_rs_label">N.</span>', version.arch)
        self.assertIn("Centered", self.report.render_canvas(definition, order.id))

    def test_print_in_customer_language(self):
        self.env["res.lang"]._activate_lang("it_IT")
        order = self._sale_order()
        order.partner_id.lang = "it_IT"
        children = [{"type": "text", "content": "Hello", "translations": {"it_IT": "Ciao"}},
                    {"type": "field", "path": "name", "label": "Order", "label_translations": {"it_IT": "Order"}}]
        on = {"print_lang": {"enabled": True, "field": "partner_id"}, "children": children}
        html = self.report.with_context(lang="en_US")._render_preview_pdf(json.dumps(on), order.id)
        self.assertIn(b"Ciao", html)
        self.assertIn(b"Order", html)
        self.assertNotIn(b"Hello", html)
        # without the option: language of the user printing
        off = {"children": children}
        html = self.report.with_context(lang="en_US")._render_preview_pdf(json.dumps(off), order.id)
        self.assertIn(b"Hello", html)
        self.assertNotIn(b"Ciao", html)
        # customer without language: language of the user printing
        order.partner_id.lang = False
        html = self.report.with_context(lang="en_US")._render_preview_pdf(json.dumps(on), order.id)
        self.assertIn(b"Hello", html)
        # saved version: two views, the real print uses the translated page
        order.partner_id.lang = "it_IT"
        version = self.report._create_version(json.dumps(on))
        self.assertTrue(version.document_view_id)
        self.assertEqual(version.document_view_id.key, version.view_id.key + "_document")
        html, _fmt = self.env["ir.actions.report"].with_context(lang="en_US")._render_qweb_html(
            self.report.action_id.report_name, [order.id])
        self.assertIn(b"Ciao", html)
        views = version.view_id | version.document_view_id
        self.report.unlink()
        self.assertFalse(views.exists())

    def test_canvas_in_editing_language(self):
        self.env["res.lang"]._activate_lang("it_IT")
        order = self._sale_order()
        definition = json.dumps({"children": [
            {"type": "text", "content": "Hello", "translations": {"it_IT": "Ciao"}}]})
        self.assertIn("Ciao", self.report.render_canvas(definition, order.id, lang="it_IT"))
        self.assertIn("Hello", self.report.with_context(lang="en_US").render_canvas(definition, order.id))
        # inactive language: ignored
        self.assertIn("Hello", self.report.with_context(lang="en_US").render_canvas(definition, order.id, lang="xx_XX"))
        langs = self.report.get_languages()
        self.assertIn("it_IT", [lang["code"] for lang in langs["langs"]])
        self.assertIn(langs["main"], [lang["code"] for lang in langs["langs"]])

    def test_print_lang_field_validated(self):
        bad = {"print_lang": {"enabled": True, "field": "name"}, "children": []}
        with self.assertRaises(UserError):
            self.report._create_version(json.dumps(bad))

    def test_messages_translated_in_user_language(self):
        """Compiler errors and editor placeholders follow the user language."""
        self.env["res.lang"]._activate_lang("it_IT")
        bad = json.dumps({"children": [{"type": "field", "path": "missing_field"}]})
        with self.assertRaises(UserError) as error:
            self.report.with_context(lang="en_US")._create_version(bad)
        self.assertIn("Invalid report definition", str(error.exception))
        self.assertIn("does not exist on model", str(error.exception))
        with self.assertRaises(UserError) as error:
            self.report.with_context(lang="it_IT")._create_version(bad)
        self.assertIn("Definizione del report non valida", str(error.exception))
        self.assertIn("non esiste sul modello", str(error.exception))
        order = self._sale_order()
        definition = json.dumps({"children": [{"type": "page_break"}]})
        html = self.report.with_context(lang="it_IT").render_canvas(definition, order.id)
        self.assertIn("Interruzione di pagina", html)
        html = self.report.with_context(lang="en_US").render_canvas(definition, order.id)
        self.assertIn("Page break", html)
        # Editing the Italian texts with an English interface: placeholders in English.
        html = self.report.with_context(lang="en_US").render_canvas(definition, order.id, lang="it_IT")
        self.assertIn("Page break", html)
        self.assertNotIn("Interruzione di pagina", html)

    def test_section_label_borders_and_classes(self):
        self.env["res.lang"]._activate_lang("it_IT")
        order = self._sale_order()
        definition = json.dumps({"children": [{
            "type": "section",
            "class": "small o_rs_keep_together",
            "title": {"text": "Customer", "translations": {"it_IT": "Cliente"},
                      "background": "#e9ecef"},
            "border": {"sides": ["top", "bottom"], "style": "double", "width": 3},
            "children": [{"type": "field", "path": "name"}],
        }]})
        version = self.report._create_version(definition)
        self.assertIn('class="small o_rs_keep_together"', version.arch)
        self.assertIn("border-top: 3px double #333333", version.arch)
        self.assertIn('class="o_rs_section_title"', version.arch)
        html = self.report.render_canvas(definition, order.id, lang="it_IT")
        self.assertIn("Cliente", html)
        self.assertIn(order.name, html)
        # the report assets define the "do not split" class
        bundle = self.env["ir.qweb"]._get_asset_bundle("web.report_assets_common")
        self.assertIn("/report_studio/static/src/scss/report.scss",
                      [f["url"] for f in bundle.files])

    def test_table_style_saved_and_rendered(self):
        order = self._sale_order()
        product = self.env["product.product"].create({"name": "Styled product"})
        for _i in range(2):
            self.env["sale.order.line"].create({"order_id": order.id, "product_id": product.id})
        definition = json.dumps({"children": [{
            "type": "table", "source": "order_line",
            "style": {"head": {"background": "#000080", "color": "#ffffff"},
                      "rows": {"alt_background": "#eeeeee", "height": 7},
                      "borders": {"preset": "horizontal", "width": 2}},
            "columns": [{"path": "name", "label": "Description", "border_right": True},
                        {"path": "product_uom_qty", "label": "Qty", "background": "#ffff00"}],
        }]})
        version = self.report._create_version(definition)
        self.assertIn("background-color: #000080", version.arch)
        self.assertIn("line_1_index % 2", version.arch)
        html = self.report.render_canvas(definition, order.id)
        # first row base (transparent), second row alternate; the column wins
        self.assertEqual(html.count("background-color: #eeeeee"), 1)
        self.assertEqual(html.count("background-color: transparent"), 1)
        self.assertEqual(html.count("background-color: #ffff00"), 2)
        self.assertIn("border-right: 2px solid #333333", html)

    def test_section_source_and_repeated_sections(self):
        orders = self._sale_order() | self._sale_order()
        orders[1].partner_id.name = "Second customer"
        for layout in ("external", "basic"):
            definition = json.dumps({"layout": layout, "children": [
                {"type": "section", "position": "header", "height": 20, "source": "partner_id",
                 "children": [{"type": "field", "path": "name"},
                              {"type": "field", "path": "name", "use_document": True}]},
                {"type": "text", "content": "Body text"},
                {"type": "section", "position": "footer", "height": 15,
                 "children": [{"type": "text", "content": "Carrier data"}]},
            ]})
            self.report._create_version(definition)
            key = self.report.action_id.report_name
            html, _fmt = self.env["ir.actions.report"]._render_qweb_html(key, orders.ids)
            Report = self.env["ir.actions.report"]
            bodies, _ids, header, footer, specific = Report._prepare_html(html, report_model="sale.order")
            self.assertEqual(len(bodies), 2, layout)
            for body in bodies:
                self.assertIn("Body text", body)
                self.assertNotIn("o_rs_page_header", body)
                self.assertNotIn("Carrier data", body)
            # one header per document, each with its own customer and order number
            self.assertEqual(header.count("o_rs_page_header"), 2)
            self.assertIn("Second customer", header)
            self.assertIn(orders[0].name, header)
            self.assertEqual(footer.count("Carrier data"), 2)
            self.assertEqual(specific.get("data-report-rs-extra-top"), "20")
            self.assertEqual(specific.get("data-report-rs-extra-bottom"), "15")
            paper = self.env.ref("base.paperformat_euro")
            args = Report._build_wkhtmltopdf_args(paper, False, specific_paperformat_args=specific)
            top = float(args[args.index("--margin-top") + 1])
            bottom = float(args[args.index("--margin-bottom") + 1])
            self.assertEqual(top, paper.margin_top + 20)
            self.assertEqual(bottom, paper.margin_bottom + 15)
        # other reports are not touched
        plain = Report._build_wkhtmltopdf_args(paper, False, specific_paperformat_args={})
        self.assertEqual(float(plain[plain.index("--margin-top") + 1]), paper.margin_top)

    def test_grid_saved_and_rendered(self):
        order = self._sale_order()
        cells = [
            {"type": "cell", "row": 0, "col": 0, "colspan": 2, "background": "#eeeeee",
             "children": [{"type": "text", "content": "Order:"}, {"type": "field", "path": "name"}]},
            {"type": "cell", "row": 1, "col": 0, "borders": {"bottom": True}, "children": []},
            {"type": "cell", "row": 1, "col": 1, "children": []},
        ]
        definition = json.dumps({"children": [{
            "type": "grid", "columns": [{"width": 60}, {"width": 40}], "rows": [{}, {"height": 15}],
            "border": {"preset": "outer"}, "children": cells}]})
        version = self.report._create_version(definition)
        self.assertIn('colspan="2"', version.arch)
        html = self.report.render_canvas(definition, order.id)
        self.assertIn(order.name, html)
        self.assertIn('data-rs-type="cell"', html)
        self.assertIn("height: 15mm", html)

    def _export(self, reports, fmt, module="custom_reports"):
        wizard = self.env["rs.report.export"].with_context(
            active_model="rs.report", active_ids=reports.ids).create(
            {"export_format": fmt, "module_name": module})
        self.assertEqual(wizard.report_ids, reports)
        action = wizard.action_export()
        self.assertIn("/web/content/", action["url"])
        return base64.b64decode(wizard.data).decode(), wizard.filename

    def test_export_json_and_import(self):
        definition = {"children": [{"type": "text", "content": "Exported"},
                                   {"type": "field", "path": "name"}]}
        self.report._create_version(json.dumps(definition))
        self.report.write({"print_name": "Print me", "paperformat_id": self.env.ref("base.paperformat_euro").id})
        content, filename = self._export(self.report, "json")
        self.assertEqual(filename, "test_report.report_studio.json")
        data = json.loads(content)
        self.assertEqual(data["format"], "report_studio")
        self.assertEqual(data["reports"][0]["definition"], definition)
        self.assertEqual(data["reports"][0]["print"]["paperformat"], "base.paperformat_euro")
        ids = self.env["rs.report"].import_reports(content)
        imported = self.env["rs.report"].browse(ids)
        self.assertEqual(imported.name, "Test report (imported)")       # name already used
        self.assertEqual(json.loads(imported.current_version_id.definition), definition)
        self.assertEqual(imported.version_count, 1)
        self.assertEqual(imported.print_name, "Print me")
        self.assertEqual(imported.paperformat_id, self.env.ref("base.paperformat_euro"))
        self.assertFalse(imported.in_print_menu)
        for bad in ("not json", json.dumps({"format": "other"}), json.dumps({"format": "report_studio", "reports": []})):
            with self.assertRaises(UserError):
                self.env["rs.report"].import_reports(bad)

    def test_export_xml_loads_as_module_data(self):
        from odoo.tools import convert
        self.env["res.lang"]._activate_lang("it_IT")
        order = self._sale_order()
        order.partner_id.lang = "it_IT"
        definition = {"print_lang": {"enabled": True}, "children": [
            {"type": "text", "content": "Hello", "translations": {"it_IT": "Ciao"}},
            {"type": "field", "path": "name"}]}
        self.report._create_version(json.dumps(definition))
        self.report.write({"print_report_name": "'Order - %s' % object.name"})
        self.report.action_add_print_menu()
        other = self.env["rs.report"].create({"name": "Test report", "model_id": self.model.id})
        content, filename = self._export(self.report | other, "xml", module="rs_export_test")
        self.assertEqual(filename, "reports.xml")
        self.assertIn('<template id="report_test_report_document">', content)
        self.assertIn('t-call="rs_export_test.report_test_report_document"', content)
        self.assertIn('<template id="report_test_report_2">', content)          # unique ids
        self.assertIn('<field name="binding_model_id" ref="sale.model_sale_order"/>', content)
        self.assertIn("\n    <template", content)                                 # indented
        with self.assertRaises(UserError):
            self._export(self.report, "xml", module="Bad Module")
        # the file loads as data of a module and the report prints
        with tempfile.NamedTemporaryFile(suffix=".xml") as xml_file:
            xml_file.write(content.encode())
            xml_file.seek(0)
            convert.convert_xml_import(self.env, "rs_export_test", xml_file, mode="init")
        action = self.env.ref("rs_export_test.action_report_test_report")
        self.assertEqual(action.report_name, "rs_export_test.report_test_report")
        self.assertEqual(action.binding_model_id, self.model)
        html, _fmt = self.env["ir.actions.report"]._render_qweb_html(action.report_name, [order.id])
        self.assertIn(b"Ciao", html)                  # customer language, as in Report Studio
        self.assertIn(order.name.encode(), html)

    def test_report_page_create_and_history(self):
        Report = self.env["rs.report"]
        # from the model, as the report page does
        sale = self.env["ir.model"]._get("sale.order")
        report = Report.create({"name": "From page", "setup_model_id": sale.id})
        self.assertEqual(report.model_name, "sale.order")
        self.assertEqual(report.version_count, 1)
        # from a starting document
        copy = Report.create({"name": "From source", "source_report_id": self.report.id})
        self.assertEqual(copy.model_name, "sale.order")
        with self.assertRaises(UserError):
            Report.create({"name": "Nothing"})
        # model choice: useful models first, then the rest; only usable models
        IrModel = self.env["ir.model"].with_context(rs_report_models=True)
        suggestions = IrModel.name_search("", limit=5)
        self.assertEqual(suggestions[0][0], sale.id)
        self.assertEqual(len(suggestions), 5)
        self.assertFalse(IrModel.search([("model", "=", "rs.report.export")]))  # transient
        self.assertEqual(IrModel.name_search("sale.order")[0][0], sale.id)
        # chatter: creation and versions are logged
        report.action_save_version(json.dumps({"children": []}), "second")
        report.activate_version_by_id(report.version_ids.filtered(lambda v: v.version_no == 1).id)
        bodies = " ".join(report.message_ids.mapped("body"))
        self.assertIn("New version 2 saved", bodies)
        self.assertIn("Version 1 is now the active one", bodies)
        # JSON and QWeb/XML tabs
        report.action_save_version(json.dumps({"children": [{"type": "text", "content": "Tab"}]}), "x")
        self.assertIn('"content": "Tab"', report.definition_json)
        self.assertIn("\n  ", report.definition_json)          # indented
        self.assertIn('t-name="report_studio.rs_report_%s_v3"' % report.id, report.qweb_xml)
        # language settings from the page: a new version
        count = report.version_count
        report.write({"print_lang_enabled": True, "print_lang_field": "partner_id"})
        self.assertEqual(report.version_count, count + 1)
        self.assertEqual(json.loads(report.current_version_id.definition)["print_lang"],
                         {"enabled": True, "field": "partner_id"})
        # editor button
        self.assertEqual(report.action_open_editor()["params"], {"report_id": report.id})

    def test_archived_report_is_read_only(self):
        self.report.action_archive()
        for vals in ({"name": "Changed"}, {"note": "<p>x</p>"}, {"print_name": "x"}):
            with self.assertRaises(UserError):
                self.report.write(vals)
        with self.assertRaises(UserError):
            self.report.action_save_version(json.dumps({"children": []}))
        with self.assertRaises(UserError):
            self.report.save_draft(json.dumps({"children": []}))
        self.report.message_post(body="still possible")       # chatter stays usable
        self.report.action_unarchive()
        self.report.name = "Changed"

    def _template(self, name, model, children):
        Report = self.env["rs.report"]
        return Report.browse(Report.with_context(default_report_kind="template").create_template_from_editor(
            name, model, children))

    def _print(self, report, order):
        html, _fmt = self.env["ir.actions.report"]._render_qweb_html(
            report.action_id.report_name, [order.id])
        return html

    def test_template_referenced_and_live(self):
        order = self._sale_order()
        template = self._template("Letterhead", "sale.order", [
            {"type": "text", "content": "Letterhead one"}, {"type": "field", "path": "name"}])
        self.assertEqual(template.report_kind, "template")
        self.assertFalse(template.action_id)
        self.assertTrue(template.template_view_id)
        offered = {t["id"]: t for t in self.env["rs.report"].get_templates_for_model("sale.order")}
        self.assertTrue(offered[template.id]["same_model"])
        # partner template reached through partner_id
        address = self._template("Address", "res.partner", [{"type": "field", "path": "name"}])
        links = {t["id"]: t for t in self.env["rs.report"].get_templates_for_model("sale.order")}
        self.assertIn("partner_id", [link["name"] for link in links[address.id]["links"]])
        self.report._create_version(json.dumps({"children": [
            {"type": "template", "template_id": template.id},
            {"type": "text", "content": "Body"},
            {"type": "template", "template_id": address.id, "link": "partner_id"}]}))
        html = self._print(self.report, order)
        self.assertIn(b"Letterhead one", html)
        self.assertIn(order.name.encode(), html)
        self.assertIn(order.partner_id.name.encode(), html)
        # a new active version of the template: the report prints it at once,
        # without a new version of the report
        report_versions = self.report.version_count
        template.action_save_version(json.dumps({"children": [
            {"type": "text", "content": "Letterhead two"}]}), "new text")
        html = self._print(self.report, order)
        self.assertIn(b"Letterhead two", html)
        self.assertNotIn(b"Letterhead one", html)
        self.assertEqual(self.report.version_count, report_versions)
        # back to version 1 of the template
        template.activate_version_by_id(template.version_ids.filtered(lambda v: v.version_no == 1).id)
        self.assertIn(b"Letterhead one", self._print(self.report, order))

    def test_template_rules(self):
        template = self._template("Head", "sale.order", [{"type": "text", "content": "Head"}])
        # page level only
        with self.assertRaises(UserError):
            self.report._create_version(json.dumps({"children": [{"type": "section", "children": [
                {"type": "template", "template_id": template.id}]}]}))
        # wrong model without link, link to another model
        address = self._template("Addr", "res.partner", [{"type": "text", "content": "A"}])
        with self.assertRaises(UserError):
            self.report._create_version(json.dumps({"children": [
                {"type": "template", "template_id": address.id}]}))
        with self.assertRaises(UserError):
            self.report._create_version(json.dumps({"children": [
                {"type": "template", "template_id": template.id, "link": "partner_id"}]}))
        # no templates inside templates or blocks; no print action
        with self.assertRaises(UserError):
            template.action_save_version(json.dumps({"children": [
                {"type": "template", "template_id": address.id, "link": "partner_id"}]}))
        with self.assertRaises(UserError):
            template.action_add_print_menu()
        # "Save as Template" leaves template references out
        saved = self._template("Saved", "sale.order", [
            {"type": "template", "template_id": template.id}, {"type": "text", "content": "x"}])
        self.assertEqual(json.loads(saved.current_version_id.definition)["children"],
                         [{"type": "text", "content": "x"}])
        # inactive: not offered, the reports keep printing it; used: cannot be deleted
        self.report._create_version(json.dumps({"children": [
            {"type": "template", "template_id": template.id}]}))
        template.enabled = False
        self.assertNotIn(template.id, [t["id"] for t in self.env["rs.report"].get_templates_for_model("sale.order")])
        self.assertIn(b"Head", self._print(self.report, self._sale_order()))
        with self.assertRaises(UserError):
            template.unlink()
        view = saved.template_view_id
        saved.unlink()
        self.assertFalse(view.exists())
        # deleted together with the reports using it: allowed
        (template | self.report).unlink()
        self.assertFalse(template.exists())

    def test_template_export(self):
        from odoo.tools import convert
        order = self._sale_order()
        template = self._template("Letter Head", "sale.order", [{"type": "text", "content": "From template"}])
        self.report._create_version(json.dumps({"children": [
            {"type": "template", "template_id": template.id}]}))
        content, _name = self._export(self.report, "xml", module="rs_tpl_test")
        self.assertIn('<template id="template_letter_head">', content)
        self.assertIn('t-call="rs_tpl_test.template_letter_head"', content)
        self.assertNotIn("rs_template_", content)
        with tempfile.NamedTemporaryFile(suffix=".xml") as xml_file:
            xml_file.write(content.encode())
            xml_file.seek(0)
            convert.convert_xml_import(self.env, "rs_tpl_test", xml_file, mode="init")
        html, _fmt = self.env["ir.actions.report"]._render_qweb_html(
            "rs_tpl_test.report_test_report", [order.id])
        self.assertIn(b"From template", html)
        # JSON: the template travels with the report and is matched on import
        data = self.report._export_json_data()
        self.assertEqual([t["name"] for t in data["templates"]], ["Letter Head"])
        imported = self.env["rs.report"].browse(self.env["rs.report"].import_reports(json.dumps(data)))
        ref = json.loads(imported.current_version_id.definition)["children"][0]
        self.assertEqual(ref["template_id"], template.id)          # same name and model: reused
        template.name = "Renamed"
        imported = self.env["rs.report"].browse(self.env["rs.report"].import_reports(json.dumps(data)))
        ref = json.loads(imported.current_version_id.definition)["children"][0]
        new_template = self.env["rs.report"].browse(ref["template_id"])
        self.assertEqual((new_template.name, new_template.report_kind), ("Letter Head", "template"))

    def _layout(self, header_text="RS HEADER", footer_text="RS FOOTER"):
        Report = self.env["rs.report"].with_context(default_report_kind="layout")
        layout = Report.create({"name": "Studio Layout"})
        definition = layout._default_layout_definition()
        zones = {c.get("zone"): c for c in definition["children"]}
        zones["header"]["children"].append({"type": "text", "content": header_text})
        zones["header"]["children"].append(
            {"type": "shape", "shape": "wave", "height": 20, "color": "primary", "opacity": 0.5})
        zones["footer"]["children"].append({"type": "text", "content": footer_text})
        zones["footer"]["children"].append({"type": "columns", "children": [
            {"type": "column", "children": []}, {"type": "column", "children": []}]})
        layout.action_save_version(json.dumps(definition), "markers")
        return layout

    def test_document_layout_lifecycle(self):
        layout = self._layout()
        self.assertEqual((layout.report_kind, layout.model_name), ("layout", "res.company"))
        self.assertFalse(layout.action_id)
        self.assertEqual(layout.template_view_id.key, "report_studio.rs_layout_%s" % layout.id)
        self.assertEqual(layout.report_layout_id.view_id, layout.template_view_id)
        self.assertIn("RS HEADER", layout.template_view_id.arch_db)
        self.assertIn('<t t-out="0"/>', layout.template_view_id.arch_db)
        self.assertIn("logo", [f["name"] for f in self.env["rs.report"].get_layout_fields()])
        # chosen by the company: every document printed with the external layout uses it
        company = self.env.company
        company.write({"external_report_layout_id": layout.template_view_id.id, "primary_color": "#123456"})
        self.assertEqual(layout._layout_companies(), company)
        order = self._sale_order()
        self.report._create_version(json.dumps({"children": [{"type": "text", "content": "Body text"}]}))
        html = self._print(self.report, order)
        for marker in (b"RS HEADER", b"RS FOOTER", b"Body text", b'fill="#123456"'):
            self.assertIn(marker, html)
        # a new version of the layout applies at once
        definition = json.loads(layout.current_version_id.definition)
        definition["children"][0]["children"].append({"type": "text", "content": "RS HEADER TWO"})
        layout.action_save_version(json.dumps(definition), "two")
        self.assertIn(b"RS HEADER TWO", self._print(self.report, order))
        # preview of Configure Document Layout (rendered on the wizard)
        wizard = self.env["base.document.layout"].create({"report_layout_id": layout.report_layout_id.id})
        self.assertIn("RS HEADER TWO", str(wizard.preview))
        # in use: cannot be deactivated, archived or deleted
        for action in (lambda: layout.write({"enabled": False}), layout.action_archive, layout.unlink):
            with self.assertRaises(UserError):
                action()
        company.external_report_layout_id = self.env.ref("web.external_layout_standard")
        report_layout = layout.report_layout_id
        layout.enabled = False
        self.assertFalse(report_layout.exists())
        layout.enabled = True
        self.assertTrue(layout.report_layout_id)
        view = layout.template_view_id
        layout.unlink()
        self.assertFalse(view.exists())

    def test_document_layout_xml_export(self):
        from odoo.tools import convert
        layout = self._layout(header_text="XML HEADER", footer_text="XML FOOTER")
        content, filename = self._export(layout, "xml", module="rs_layout_test")
        self.assertEqual(filename, "studio_layout.xml")
        self.assertIn('<template id="layout_studio_layout">', content)
        self.assertIn('<record id="report_layout_studio_layout" model="report.layout">', content)
        self.assertIn('<field name="view_id" ref="layout_studio_layout"/>', content)
        self.assertNotIn("ir.actions.report", content)
        self.assertIn('<tr style="border: 0">', content)      # no phantom borders without Report Studio
        with tempfile.NamedTemporaryFile(suffix=".xml") as xml_file:
            xml_file.write(content.encode())
            xml_file.seek(0)
            convert.convert_xml_import(self.env, "rs_layout_test", xml_file, mode="init")
        record = self.env.ref("rs_layout_test.report_layout_studio_layout")
        self.assertEqual(record.view_id.key, "rs_layout_test.layout_studio_layout")
        # chosen by the company, without Report Studio's own layout
        self.env.company.external_report_layout_id = record.view_id
        self.report._create_version(json.dumps({"children": [{"type": "text", "content": "Body"}]}))
        html = self._print(self.report, self._sale_order())
        self.assertIn(b"XML HEADER", html)
        self.assertIn(b"XML FOOTER", html)

    def test_configure_document_layout_for_report_studio_admin(self):
        layout = self._layout()
        manager = new_test_user(self.env, login="rs_layout_manager",
                                groups="base.group_user,report_studio.group_rs_manager")
        self.assertFalse(manager.has_group("base.group_erp_manager"))
        Wizard = self.env["base.document.layout"].with_user(manager)
        wizard = Wizard.create({"report_layout_id": layout.report_layout_id.id,
                                "external_report_layout_id": layout.template_view_id.id})
        self.assertIn("RS HEADER", str(wizard.preview))
        self.assertEqual(wizard.sudo().create_uid, manager)
        # what the web client does: read with the many2one fields (ir.ui.view)
        data = wizard.web_read({"external_report_layout_id": {"fields": {"display_name": {}}},
                                "report_layout_id": {"fields": {"display_name": {}}}})
        self.assertEqual(data[0]["report_layout_id"]["id"], layout.report_layout_id.id)
        Wizard.onchange({}, [], {"external_report_layout_id": {"fields": {"display_name": {}}},
                                  "preview": {}})
        # another user's wizard is not reachable
        other = self.env["base.document.layout"].create({})
        with self.assertRaises(AccessError):
            other.with_user(manager).web_read({"preview": {}})
        wizard.write({"primary_color": "#112233", "report_footer": "<p>From Report Studio</p>"})
        wizard.rs_document_layout_save()
        company = self.env.company
        self.assertEqual(company.external_report_layout_id, layout.template_view_id)
        self.assertEqual(company.primary_color, "#112233")
        # only the wizard fields, only the companies of the user, not directly
        with self.assertRaises(AccessError):
            Wizard.create({"company_id": self.env["res.company"].create({"name": "Other"}).id})
        with self.assertRaises(AccessError):
            company.with_user(manager).write({"name": "Hacked"})
        # the layout page button is available to the Report Studio administrator
        self.assertEqual(layout.with_user(manager).action_configure_document_layout()["res_model"],
                         "base.document.layout")
        # an editor cannot use the wizard
        editor = new_test_user(self.env, login="rs_layout_editor",
                               groups="base.group_user,report_studio.group_rs_editor")
        with self.assertRaises(AccessError):
            self.env["base.document.layout"].with_user(editor).create({})
        company.external_report_layout_id = self.env.ref("web.external_layout_standard")

    def test_company_colors_in_reports(self):
        self.env.company.primary_color = "#abcdef"
        self.report._create_version(json.dumps({"children": [
            {"type": "section", "border": {"sides": ["top"], "style": "solid", "width": 2, "color": "primary"},
             "children": [{"type": "text", "content": "Colored"}]}]}))
        html = self._print(self.report, self._sale_order())
        self.assertIn(b"#abcdef", html)

    def _sale_order(self):
        partner = self.env["res.partner"].create({"name": "Preview customer"})
        return self.env["sale.order"].create({"partner_id": partner.id})

    def test_preview_renders_definition(self):
        order = self._sale_order()
        definition = {"children": [{"type": "text", "content": "Preview text"},
                                   {"type": "field", "path": "name"}]}
        # In test mode Odoo returns the report HTML instead of the PDF.
        html = self.report._render_preview_pdf(json.dumps(definition), order.id)
        self.assertIn(b"Preview text", html)
        self.assertIn(order.name.encode(), html)

    def test_preview_respects_record_access(self):
        """The preview must not read the data in sudo."""
        order = self._sale_order()
        viewer = new_test_user(
            self.env, login="rs_viewer_no_sales",
            groups="base.group_user,report_studio.group_rs_viewer",
        )
        definition = {"children": [{"type": "field", "path": "name"}]}
        with self.assertRaises(AccessError):
            self.report.with_user(viewer)._render_preview_pdf(json.dumps(definition), order.id)

    def test_model_name_is_stored(self):
        self.assertEqual(self.report.model_name, "sale.order")

    def test_rename_updates_print_action(self):
        self.report.name = "New name"
        self.assertEqual(self.report.action_id.name, "New name")

    def test_unlink_removes_views_and_action(self):
        self.report._create_version(json.dumps({"children": []}))
        views = self.report.version_ids.view_id
        action = self.report.action_id
        self.assertEqual(len(views), 2)
        self.report.unlink()
        self.assertFalse(views.exists())
        self.assertFalse(action.exists())

    def test_version_of_other_report_is_rejected(self):
        other = self.env["rs.report"].create({"name": "Other", "model_id": self.model.id})
        with self.assertRaises(UserError):
            self.report.restore_version_by_id(other.current_version_id.id)
        with self.assertRaises(UserError):
            self.report.copy_version_by_id(other.current_version_id.id)
        with self.assertRaises(UserError):
            self.report.restore_version_by_id(999999999)

    def test_create_from_studio_report(self):
        definition = {"layout": "basic", "children": [{"type": "text", "content": "Source"}]}
        self.report._create_version(json.dumps(definition))
        new_id = self.env["rs.report"].create_from_source("Copy", "report:%s" % self.report.id)
        copy = self.env["rs.report"].browse(new_id)
        self.assertEqual(copy.model_name, "sale.order")
        self.assertEqual(copy.report_mode, "blocks")
        self.assertEqual(json.loads(copy.current_version_id.definition), definition)

    def test_create_from_odoo_document(self):
        action = self.env.ref("sale.action_report_saleorder")
        new_id = self.env["rs.report"].create_from_source("Order", "action:%s" % action.id)
        copy = self.env["rs.report"].browse(new_id)
        self.assertEqual(copy.report_mode, "qweb")
        self.assertEqual(copy.model_name, "sale.order")
        self.assertIn(copy.action_id.report_name, copy.current_version_id.arch)

    def test_create_from_invalid_source(self):
        for key in ("", "report:abc", "altro:1", "report:999999999"):
            with self.assertRaises(UserError):
                self.env["rs.report"].create_from_source("X", key)

    def test_layout_is_kept_in_compiled_template(self):
        version = self.report._create_version(json.dumps({"layout": "basic", "children": []}))
        self.assertIn("web.basic_layout", version.arch)
