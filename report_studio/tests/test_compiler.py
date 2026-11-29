# Copyright 2026 feaerfiundin
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
"""Tests of the pure compiler, runnable without Odoo:

    python3 report_studio/tests/test_compiler.py
"""

import importlib.util
import os
import unittest

_HERE = os.path.dirname(os.path.abspath(__file__))
_SPEC = importlib.util.spec_from_file_location(
    "rs_compiler", os.path.join(_HERE, "..", "lib", "compiler.py")
)
compiler = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(compiler)

FIELDS = {
    "sale.order": {
        "name": ("char", None),
        "amount_total": ("monetary", None),
        "partner_id": ("many2one", "res.partner"),
        "order_line": ("one2many", "sale.order.line"),
    },
    "sale.order.line": {
        "name": ("text", None),
        "product_uom_qty": ("float", None),
    },
    "res.partner": {"name": ("char", None)},
    "res.company": {
        "logo": ("binary", None),
        "report_header": ("html", None),
        "report_footer": ("html", None),
        "partner_id": ("many2one", "res.partner"),
        "vat": ("char", None),
    },
}


def resolver(model, path):
    current = model
    ftype = comodel = None
    parts = path.split(".")
    for index, part in enumerate(parts):
        field = FIELDS.get(current, {}).get(part)
        if field is None:
            return None
        ftype, comodel = field
        if index < len(parts) - 1:
            if comodel is None:
                return None
            current = comodel
    return ftype, comodel


KEY = "report_studio.test_v1"


def compile_(children, layout=None):
    definition = {"children": children}
    if layout:
        definition["layout"] = layout
    return compiler.compile_definition(
        definition, "sale.order", "report_studio.test_v1", resolver=resolver
    )


class TestCompiler(unittest.TestCase):
    def test_template_wrapper(self):
        xml = compile_([])
        self.assertIn('t-name="report_studio.test_v1"', xml)
        self.assertIn('t-call="web.html_container"', xml)
        self.assertIn('t-foreach="docs" t-as="o"', xml)
        self.assertIn("web.external_layout", xml)  # default layout: the Odoo one

    def test_external_layout(self):
        self.assertIn("web.external_layout", compile_([], layout="external"))

    def test_text_is_escaped(self):
        xml = compile_([{"type": "text", "content": "<b>A & B</b>"}])
        self.assertIn("&lt;b&gt;A &amp; B&lt;/b&gt;", xml)
        self.assertNotIn("<b>A", xml)

    def test_field_uses_t_field(self):
        xml = compile_([{"type": "field", "path": "partner_id.name"}])
        self.assertIn('<span t-field="o.partner_id.name"/>', xml)

    def test_table_loops_over_x2many(self):
        xml = compile_([{
            "type": "table",
            "source": "order_line",
            "columns": [{"path": "name", "label": "Description"},
                        {"path": "product_uom_qty", "label": "Qty"}],
        }])
        self.assertIn('t-foreach="o.order_line"', xml)
        self.assertIn('t-field="line_1.name"', xml)
        self.assertIn("<th>Description</th>", xml)

    def test_if_block_with_literal(self):
        xml = compile_([{
            "type": "if", "path": "amount_total", "op": ">", "value": 0,
            "children": [{"type": "text", "content": "Positive total"}],
        }])
        self.assertIn('t-if="o.amount_total &gt; 0"', xml)

    def test_if_string_literal_is_repr_quoted(self):
        xml = compile_([{
            "type": "if", "path": "name", "op": "==", "value": "x'y",
            "children": [],
        }])
        self.assertIn("t-if=", xml)

    def test_empty_css_class_means_no_class(self):
        for empty in ("", "   "):
            xml = compile_([
                {"type": "text", "content": "x", "class": empty},
                {"type": "section", "class": empty, "children": []},
            ])
            self.assertIn("<p>x</p>", xml)
            self.assertNotIn('class=""', xml)

    def test_invalid_css_class_rejected(self):
        with self.assertRaises(compiler.CompileError):
            compile_([{"type": "text", "content": "x", "class": '" onload="alert(1)'}])

    def test_invalid_path_rejected(self):
        with self.assertRaises(compiler.CompileError):
            compile_([{"type": "field", "path": "__import__"}])
        with self.assertRaises(compiler.CompileError):
            compile_([{"type": "field", "path": "name; os.system"}])

    def test_unknown_field_rejected(self):
        with self.assertRaises(compiler.CompileError):
            compile_([{"type": "field", "path": "missing_field"}])

    def test_table_on_many2one_rejected(self):
        with self.assertRaises(compiler.CompileError):
            compile_([{"type": "table", "source": "partner_id",
                       "columns": [{"path": "name"}]}])

    def test_bad_operator_rejected(self):
        with self.assertRaises(compiler.CompileError):
            compile_([{"type": "if", "path": "amount_total", "op": "and",
                       "value": 1, "children": []}])

    def test_unsupported_value_rejected(self):
        with self.assertRaises(compiler.CompileError):
            compile_([{"type": "if", "path": "amount_total", "op": "==",
                       "value": {"x": 1}, "children": []}])

    def test_unknown_block_rejected(self):
        with self.assertRaises(compiler.CompileError):
            compile_([{"type": "script"}])

    def test_bad_layout_and_key_rejected(self):
        with self.assertRaises(compiler.CompileError):
            compile_([], layout="magic")
        with self.assertRaises(compiler.CompileError):
            compiler.compile_definition({"children": []}, "sale.order", "Bad Key!")

    def test_json_string_input(self):
        xml = compiler.compile_definition(
            '{"children": [{"type": "text", "content": "ok"}]}',
            "sale.order", "report_studio.test_v2",
        )
        self.assertIn("<p>ok</p>", xml)

    def test_depth_limit(self):
        block = {"type": "text", "content": "x"}
        for _ in range(12):
            block = {"type": "section", "children": [block]}
        with self.assertRaises(compiler.CompileError):
            compile_([block])

    def test_qweb_mode_rekeys_template(self):
        arch = '<t t-name="sale.report_saleorder"><t t-call="web.html_container"/></t>'
        xml = compiler.compile_definition(
            {"mode": "qweb", "arch": arch}, "sale.order", "report_studio.test_q1",
        )
        self.assertIn('t-name="report_studio.test_q1"', xml)
        self.assertNotIn("sale.report_saleorder", xml)

    def test_qweb_mode_wraps_fragment(self):
        xml = compiler.compile_definition(
            {"mode": "qweb", "arch": "<div>x</div>"}, "sale.order", "report_studio.test_q2",
        )
        self.assertIn('<t t-name="report_studio.test_q2"><div>x</div></t>', xml)

    def test_qweb_empty_rejected(self):
        with self.assertRaises(compiler.CompileError):
            compiler.compile_definition({"mode": "qweb", "arch": " "}, "sale.order", "report_studio.test_q3")


    # ----- visual view of the editor (annotate=True) -----

    def _annotated(self, children):
        return compiler.compile_definition(
            {"children": children}, "sale.order", KEY, resolver=resolver, annotate=True
        )

    def test_annotate_marks_blocks_with_tree_path(self):
        arch = self._annotated([
            {"type": "text", "content": "Hello"},
            {"type": "section", "children": [{"type": "field", "path": "name"}]},
        ])
        self.assertIn('data-rs-path="0" data-rs-type="text"', arch)
        self.assertIn('data-rs-path="1" data-rs-type="section"', arch)
        self.assertIn('<span class="o_rs_cv_block o_rs_cv_field" data-rs-path="1.0"', arch)
        etree_ok(arch)

    def test_annotate_invalid_block_is_placeholder(self):
        arch = self._annotated([
            {"type": "field", "path": ""},
            {"type": "field", "path": "field_<missing>"},
            {"type": "text", "content": "ok"},
        ])
        self.assertIn('o_rs_cv_invalid', arch)
        self.assertNotIn("<missing>", arch)  # escaped message
        self.assertIn('data-rs-path="2" data-rs-type="text"', arch)
        etree_ok(arch)

    def test_annotate_condition_always_visible(self):
        arch = self._annotated([{"type": "if", "path": "amount_total", "op": ">", "value": 0,
                                 "children": [{"type": "text", "content": "x"}]}])
        self.assertIn('data-rs-path="0.0"', arch)
        self.assertIn('t-else=""', arch)
        self.assertIn("If amount_total &gt; 0", arch)
        etree_ok(arch)

    def test_saved_templates_are_not_annotated(self):
        arch = compiler.compile_definition(
            {"children": [{"type": "text", "content": "Hello"}]}, "sale.order", KEY, resolver=resolver
        )
        self.assertNotIn("data-rs-path", arch)
        with self.assertRaises(compiler.CompileError):
            compiler.compile_definition(
                {"children": [{"type": "field", "path": ""}]}, "sale.order", KEY, resolver=resolver
            )


    # ----- font, field label, column widths -----

    def test_text_font(self):
        xml = compile_([{"type": "text", "content": "Hello",
                         "font": {"size": 14, "bold": True, "italic": True, "underline": True}}])
        self.assertIn('<p style="font-size: 14pt; font-weight: bold; font-style: italic; '
                      'text-decoration: underline">Hello</p>', xml)

    def test_empty_font_adds_no_style(self):
        xml = compile_([{"type": "text", "content": "Hello", "font": {"size": None, "bold": False}}])
        self.assertIn("<p>Hello</p>", xml)

    def test_invalid_font_rejected(self):
        for font in ({"size": 200}, {"size": "12"}, {"bold": "yes"}, {"color": "red"}, "bold"):
            with self.assertRaises(compiler.CompileError, msg=font):
                compile_([{"type": "text", "content": "x", "font": font}])

    def test_field_label_and_fonts(self):
        xml = compile_([{"type": "field", "path": "name", "label": "Delivery <no>:",
                         "label_font": {"bold": True}, "font": {"size": 10}}])
        self.assertIn('<span class="o_rs_label" style="font-weight: bold">Delivery &lt;no&gt;:</span>&#160;'
                      '<span t-field="o.name" style="font-size: 10pt"/>', xml)

    def test_field_without_label_unchanged(self):
        xml = compile_([{"type": "field", "path": "name", "label": "  "}])
        self.assertIn('<span t-field="o.name"/>', xml)
        self.assertNotIn("o_rs_label", xml)

    def test_table_fonts_and_widths(self):
        xml = compile_([{
            "type": "table", "source": "order_line",
            "head_font": {"bold": True}, "body_font": {"size": 9},
            "columns": [{"path": "name", "label": "Description", "width": 70, "locked": True},
                        {"path": "product_uom_qty", "label": "Qty", "width": 30}],
        }])
        self.assertIn('<table class="table table-sm" style="table-layout: fixed; width: 100%">', xml)
        self.assertIn('<th style="width: 70%; font-weight: bold">Description</th>', xml)
        self.assertIn('<td style="font-size: 9pt"><span t-field="line_1.product_uom_qty"/></td>', xml)

    def test_table_without_widths_unchanged(self):
        xml = compile_([{"type": "table", "source": "order_line",
                         "columns": [{"path": "name", "label": "Description"}]}])
        self.assertIn('<table class="table table-sm">', xml)
        self.assertIn("<th>Description</th>", xml)

    def test_invalid_width_rejected(self):
        for width in (0, 120, "50", True):
            with self.assertRaises(compiler.CompileError, msg=width):
                compile_([{"type": "table", "source": "order_line",
                           "columns": [{"path": "name", "width": width}]}])


    # ----- separator, spacer, page break, columns, margins -----

    def _cols(self, n, **extra):
        return dict({"type": "columns", "children": [
            {"type": "column", "children": [{"type": "text", "content": "C%d" % i}]} for i in range(n)
        ]}, **extra)

    def test_separator_spacer_page_break(self):
        xml = compile_([
            {"type": "separator", "style": "dashed", "thickness": 2},
            {"type": "spacer", "height": 15},
            {"type": "page_break"},
        ])
        self.assertIn("border-top: 2px dashed #333", xml)
        self.assertIn('<div style="height: 15mm"></div>', xml)
        self.assertIn("page-break-after: always", xml)
        self.assertNotIn("Page break", xml)  # label only in the editor

    def test_separator_and_spacer_validation(self):
        for block in ({"type": "separator", "style": "double"}, {"type": "separator", "thickness": 9},
                      {"type": "spacer", "height": 0}, {"type": "spacer", "height": "10"}):
            with self.assertRaises(compiler.CompileError, msg=block):
                compile_([block])

    def test_columns_table_with_divider_and_margins(self):
        block = self._cols(3, divider=True, margins={"top": 5})
        block["children"][1]["margins"] = {"left": 3, "right": 3}
        xml = compile_([block])
        self.assertIn('<div style="padding: 5mm 0mm 0mm 0mm">', xml)
        self.assertEqual(xml.count("<td "), 3)
        self.assertIn("width: 33.33%; vertical-align: top; padding: 0mm 3mm 0mm 3mm; border-left: 1px solid #333", xml)
        self.assertNotIn("width: 33.33%; vertical-align: top; border-left", xml.split("<td")[1])  # first column without line
        self.assertIn("C2", xml)

    def test_columns_count_and_content_validated(self):
        for block in (self._cols(1), self._cols(5), self._cols(2, divider="yes"),
                      {"type": "columns", "children": [{"type": "text", "content": "x"}] * 2},
                      {"type": "column", "children": []}):
            with self.assertRaises(compiler.CompileError, msg=block):
                compile_([block])

    def test_section_margins(self):
        xml = compile_([{"type": "section", "margins": {"left": 10, "top": 0}, "children": []}])
        self.assertIn('<div style="padding: 0mm 0mm 0mm 10mm">', xml)
        self.assertIn("<div>", compile_([{"type": "section", "margins": {"left": 0}, "children": []}]))
        for margins in ({"left": -1}, {"left": 500}, {"middle": 1}, "5"):
            with self.assertRaises(compiler.CompileError, msg=margins):
                compile_([{"type": "section", "margins": margins, "children": []}])

    def test_annotate_columns_are_selectable(self):
        arch = self._annotated([{"type": "section", "children": [self._cols(2)]}])
        self.assertIn('data-rs-path="0.0" data-rs-type="columns"', arch)
        self.assertIn('class="o_rs_cv_block o_rs_cv_column" data-rs-path="0.0.1" data-rs-type="column"', arch)
        self.assertIn('data-rs-path="0.0.1.0" data-rs-type="text"', arch)
        etree_ok(arch)

    def test_annotate_page_break_label(self):
        arch = self._annotated([{"type": "page_break"}])
        self.assertIn("Page break", arch)


    # ----- text alignment -----

    def test_document_is_left_aligned(self):
        self.assertIn('<div class="page" style="text-align: left">', compile_([]))

    def test_align_on_text_section_columns(self):
        cols = self._cols(2, align="right")
        cols["children"][0]["align"] = "justify"
        xml = compile_([{"type": "section", "align": "left", "children": [
            {"type": "text", "content": "Title", "align": "center", "font": {"bold": True}},
            {"type": "text", "content": "Normal"},
            cols,
        ]}])
        self.assertIn('<div style="text-align: left">', xml)
        self.assertIn('<p style="text-align: center; font-weight: bold">Title</p>', xml)
        self.assertIn("<p>Normal</p>", xml)  # inherited from the section
        self.assertIn('<div style="text-align: right">', xml)
        self.assertIn("vertical-align: top; text-align: justify", xml)

    def test_table_and_column_align(self):
        xml = compile_([{"type": "table", "source": "order_line", "align": "center", "columns": [
            {"path": "name", "label": "Description", "align": "left"},
            {"path": "product_uom_qty", "label": "Qty"},
        ]}])
        self.assertIn('<table class="table table-sm" style="text-align: center">', xml)
        self.assertIn('<th style="text-align: left">Description</th>', xml)
        self.assertIn('<td style="text-align: left"><span t-field="line_1.name"/></td>', xml)
        self.assertIn('<th style="text-align: center">Qty</th>', xml)  # as the table

    def test_text_line_breaks(self):
        xml = compile_([{"type": "text", "content": "Line 1\nLine <2>\r\nLine 3"}])
        self.assertIn("<p>Line 1<br/>Line &lt;2&gt;<br/>Line 3</p>", xml)
        self.assertIn("<p>One line</p>", compile_([{"type": "text", "content": "One line"}]))

    def test_table_margins(self):
        table = {"type": "table", "source": "order_line", "columns": [{"path": "name"}]}
        self.assertNotIn("padding", compile_([dict(table, margins={"top": 0})]))
        xml = compile_([dict(table, margins={"top": 2, "left": 5})])
        self.assertIn('<div style="padding: 2mm 0mm 0mm 5mm">\n<table class="table table-sm">', xml)
        with self.assertRaises(compiler.CompileError):
            compile_([dict(table, margins={"top": 500})])

    # ----- section label and borders -----

    def test_section_without_label_and_borders_unchanged(self):
        xml = compile_([{"type": "section", "margins": {"left": 10}, "title": {"text": " "},
                         "border": {"sides": []}, "children": []}])
        self.assertIn('<div style="padding: 0mm 0mm 0mm 10mm">\n</div>', xml)

    def test_section_label_bar(self):
        xml = compile_([{"type": "section", "margins": {"left": 5}, "align": "right", "children": [
            {"type": "text", "content": "x"}],
            "title": {"text": "Customer", "translations": {"it_IT": "Cliente"},
                      "background": "#E9ECEF", "color": "#000000",
                      "font": {"bold": True}, "align": "center"}}])
        self.assertIn('<div style="text-align: right">\n<div class="o_rs_section_title" '
                      'style="background-color: #E9ECEF; color: #000000; padding: 1mm 2mm; '
                      'text-align: center; font-weight: bold">'
                      "<t t-if=\"rs_lang == 'it_IT'\">Cliente</t><t t-else=\"\">Customer</t></div>\n"
                      '<div style="padding: 0mm 0mm 0mm 5mm">\n<p>x</p>\n</div>\n</div>', xml)

    def test_section_borders(self):
        xml = compile_([{"type": "section", "children": [],
                         "border": {"sides": ["top", "bottom"], "style": "double", "width": 3}}])
        self.assertIn('<div style="border-top: 3px double #333333; border-bottom: 3px double #333333">', xml)
        xml = compile_([{"type": "section", "children": [],
                         "border": {"sides": ["left", "top", "right", "bottom"], "color": "#ff0000"}}])
        self.assertIn("border-top: 1px solid #ff0000; border-right: 1px solid #ff0000; "
                      "border-bottom: 1px solid #ff0000; border-left: 1px solid #ff0000", xml)

    def test_section_label_and_borders_validated(self):
        for extra in ({"title": {"text": "x", "background": "red"}},
                      {"title": {"text": "x", "color": "#12345"}},
                      {"title": "x"},
                      {"border": {"sides": ["middle"]}},
                      {"border": {"sides": ["top"], "style": "groove"}},
                      {"border": {"sides": ["top"], "width": 9}},
                      {"border": {"sides": ["top"], "color": "#zzzzzz"}}):
            with self.assertRaises(compiler.CompileError, msg=extra):
                compile_([dict({"type": "section", "children": []}, **extra)])

    def test_section_label_selectable_in_editor(self):
        arch = self._annotated([{"type": "section", "children": [],
                                 "title": {"text": "Customer"}, "border": {"sides": ["top"]}}])
        self.assertIn('data-rs-path="0" data-rs-type="section"', arch)
        self.assertIn('<div class="o_rs_section_title" style="padding: 1mm 2mm">Customer</div>', arch)
        etree_ok(arch)

    # ----- section: source, size, position in the page -----

    def test_section_source_and_use_document(self):
        xml = compile_([{"type": "section", "source": "partner_id", "children": [
            {"type": "field", "path": "name"},
            {"type": "field", "path": "amount_total", "use_document": True}]}])
        self.assertIn('<t t-set="section_1" t-value="o.partner_id"/>', xml)
        self.assertIn('<span t-field="section_1.name"/>', xml)
        self.assertIn('<span t-field="o.amount_total"/>', xml)
        # the fields inside are checked on the source model
        with self.assertRaises(compiler.CompileError):
            compile_([{"type": "section", "source": "partner_id",
                       "children": [{"type": "field", "path": "amount_total"}]}])
        for source in ("order_line", "name", "missing"):
            with self.assertRaises(compiler.CompileError, msg=source):
                compile_([{"type": "section", "source": source, "children": []}])
        with self.assertRaises(compiler.CompileError):
            compile_([{"type": "field", "path": "name", "use_document": "yes"}])

    def test_section_width_and_position(self):
        xml = compile_([{"type": "section", "width": {"mode": "percent", "value": 50},
                         "halign": "right", "children": []}])
        self.assertIn('<div style="width: 50%; box-sizing: border-box; margin-left: auto">', xml)
        xml = compile_([{"type": "section", "width": {"mode": "mm", "value": 80},
                         "halign": "center", "children": []}])
        self.assertIn("width: 80mm; box-sizing: border-box; margin-left: auto; margin-right: auto", xml)
        self.assertNotIn("width:", compile_([{"type": "section", "width": {"mode": "full"}, "children": []}]))
        for width in ({"mode": "percent", "value": 150}, {"mode": "cm", "value": 3}, {"mode": "mm"}):
            with self.assertRaises(compiler.CompileError, msg=width):
                compile_([{"type": "section", "width": width, "children": []}])

    def test_section_height_and_vertical_alignment(self):
        xml = compile_([{"type": "section", "height": 40, "valign": "middle", "margins": {"left": 2},
                         "title": {"text": "Shipping"}, "children": [{"type": "text", "content": "x"}]}])
        self.assertIn('<div style="display: table; width: 100%; height: 40mm; border-collapse: collapse">', xml)
        self.assertIn('<div style="display: table-cell; vertical-align: middle; padding: 0mm 0mm 0mm 2mm">', xml)
        self.assertIn('<div class="o_rs_section_title"', xml)
        etree_ok(xml)

    def test_section_repeated_on_every_page(self):
        xml = compile_([{"type": "section", "position": "footer", "height": 30, "class": "small",
                         "children": [{"type": "field", "path": "name"}]}])
        self.assertIn('class="small o_rs_page_footer"', xml)
        self.assertIn('data-rs-height="30"', xml)
        with self.assertRaises(compiler.CompileError):
            compile_([{"type": "section", "position": "header", "children": []}])  # no height
        with self.assertRaises(compiler.CompileError):
            compile_([{"type": "section", "position": "aside", "height": 10, "children": []}])
        arch = self._annotated([{"type": "section", "position": "header", "height": 25, "children": []}])
        self.assertIn('<div class="o_rs_cv_repeat">Repeated at the top of every page (25 mm)</div>', arch)

    # ----- grid -----

    def _grid(self, rows=2, cols=3, **extra):
        cells = [{"type": "cell", "row": r, "col": c, "children": []}
                 for r in range(rows) for c in range(cols)]
        return dict({"type": "grid", "columns": [{"width": round(100 / cols)} for _c in range(cols)],
                     "rows": [{} for _r in range(rows)], "border": {"preset": "all"},
                     "children": cells}, **extra)

    def test_grid_cells_with_blocks_and_merge(self):
        grid = self._grid(rows=2, cols=3)
        # first row: a cell over two columns, then one cell; second row: three cells
        grid["children"] = [
            {"type": "cell", "row": 0, "col": 0, "colspan": 2,
             "children": [{"type": "text", "content": "Date:"}, {"type": "field", "path": "name"}]},
            {"type": "cell", "row": 0, "col": 2, "background": "#eeeeee", "valign": "middle",
             "children": []},
        ] + [{"type": "cell", "row": 1, "col": c, "children": []} for c in range(3)]
        grid["rows"][1] = {"height": 12}
        xml = compile_([grid])
        self.assertIn('<table class="o_rs_grid" style="width: 100%; table-layout: fixed; border-collapse: collapse; border: 0">', xml)
        self.assertIn('<colgroup><col style="width: 33%"/><col style="width: 33%"/><col style="width: 33%"/></colgroup>', xml)
        self.assertIn('<td colspan="2" style="border: 0; border-top: 1px solid #333333;', xml)
        self.assertIn('<span t-field="o.name"/>', xml)
        self.assertIn("background-color: #eeeeee", xml)
        self.assertIn('<tr style="border: 0; height: 12mm">', xml)
        self.assertEqual(xml.count("<td"), 5)
        etree_ok(xml)

    def test_grid_borders_scheme_and_own_sides(self):
        grid = self._grid(rows=2, cols=2, border={"preset": "outer", "width": 2})
        grid["children"][3]["borders"] = {"bottom": True, "top": False}
        xml = compile_([grid])
        line = "2px solid #333333"
        tds = xml.split("<td")[1:]
        self.assertIn("border-top: %s; border-left: %s" % (line, line), tds[0])       # top left: outer sides
        self.assertNotIn("border-right", tds[0])
        self.assertIn("border-bottom: %s; vertical-align" % line, tds[3])             # own sides: only bottom
        self.assertNotIn("border-right", tds[3])

    def test_grid_validated(self):
        overlap = self._grid(rows=1, cols=2)
        overlap["children"][0]["colspan"] = 2
        hole = self._grid(rows=1, cols=2)
        hole["children"].pop()
        outside = self._grid(rows=1, cols=2)
        outside["children"][1]["col"] = 5
        for grid in (overlap, hole, outside, self._grid(cols=13), dict(self._grid(), rows=[]),
                     dict(self._grid(), border={"preset": "zigzag"})):
            with self.assertRaises(compiler.CompileError):
                compile_([grid])
        with self.assertRaises(compiler.CompileError):
            compile_([{"type": "cell", "row": 0, "col": 0, "children": []}])

    def test_grid_cells_selectable_in_editor(self):
        arch = self._annotated([self._grid(rows=1, cols=2)])
        self.assertIn('class="o_rs_cv_block o_rs_cv_cell" data-rs-path="0.1" data-rs-type="cell"', arch)
        self.assertIn("Empty cell", arch)
        etree_ok(arch)

    # ----- vertical position of the blocks -----

    def test_vpos_in_grid_cell_with_row_heights(self):
        grid = self._grid(rows=1, cols=1)
        grid["rows"] = [{"height": 20}]
        grid["children"][0]["margins"] = {"top": 1, "bottom": 1}
        grid["children"][0]["children"] = [
            {"type": "text", "content": "Carrier", "vpos": "top"},
            {"type": "field", "path": "name", "vpos": "bottom"},
            {"type": "text", "content": "Middle"},
        ]
        grid["children"][0]["valign"] = "middle"
        xml = compile_([grid])
        self.assertIn('<div class="o_rs_slots" style="position: relative; height: 18mm">', xml)
        top, rest = xml.split('class="o_rs_slot_middle"')
        self.assertIn("Carrier", top)
        middle, bottom = rest.split('class="o_rs_slot_bottom"')
        self.assertIn("Middle", middle)          # no own position: the cell valign
        self.assertIn('t-field="o.name"', bottom)
        etree_ok(xml)
        # rows without height: the blocks stay one under the other
        grid["rows"] = [{}]
        self.assertNotIn("o_rs_slots", compile_([grid]))

    def test_vpos_in_section_with_height(self):
        xml = compile_([{"type": "section", "height": 30, "title": {"text": "Box"}, "children": [
            {"type": "text", "content": "Caption"},
            {"type": "text", "content": "Value", "vpos": "bottom"}]}])
        self.assertIn("position: relative; height: 30mm; box-sizing: border-box", xml)
        self.assertIn('class="o_rs_slot_bottom"', xml)
        self.assertLess(xml.index("Caption"), xml.index("o_rs_slot_bottom"))
        with self.assertRaises(compiler.CompileError):
            compile_([{"type": "text", "content": "x", "vpos": "baseline"}])

    def test_column_vertical_alignment(self):
        cols = self._cols(2)
        cols["children"][1]["valign"] = "bottom"
        xml = compile_([cols])
        self.assertIn("vertical-align: top", xml.split("<td")[1])
        self.assertIn("vertical-align: bottom", xml.split("<td")[2])

    # ----- table style -----

    def _table(self, **extra):
        return dict({"type": "table", "source": "order_line", "columns": [
            {"path": "name", "label": "Description"},
            {"path": "product_uom_qty", "label": "Qty"}]}, **extra)

    def test_table_header_and_rows_style(self):
        xml = compile_([self._table(style={
            "head": {"background": "#000080", "color": "#ffffff", "height": 8},
            "rows": {"background": "#ffffff", "height": 6, "valign": "middle"}})])
        self.assertIn('<th style="background-color: #000080; color: #ffffff; height: 8mm">Description</th>', xml)
        self.assertIn('<td style="height: 6mm; vertical-align: middle; background-color: #ffffff">'
                      '<span t-field="line_1.name"/></td>', xml)

    def test_table_alternate_rows_and_column_wins(self):
        table = self._table(style={"rows": {"alt_background": "#eeeeee"}})
        table["columns"][1]["background"] = "#ffff00"
        xml = compile_([table])
        # alternate rows: dynamic style on the first column
        self.assertIn('<td t-attf-style="background-color: {{ \'#eeeeee\' if line_1_index % 2 '
                      'else \'transparent\' }}"><span t-field="line_1.name"/></td>', xml)
        # the column background wins
        self.assertIn('<td style="background-color: #ffff00"><span t-field="line_1.product_uom_qty"/></td>', xml)
        etree_ok(xml)

    def test_table_border_presets(self):
        line = "1px solid #333333"
        cases = {
            "all": ('<th style="border: %s">' % line, '<td style="border: %s">' % line),
            "horizontal": ('<th style="border: 0; border-top: %s; border-bottom: %s">' % (line, line), None),
            "vertical": ('<th style="border: 0; border-left: %s; border-right: %s">' % (line, line), None),
            "header": ('<th style="border: 0; border-bottom: %s">' % line, '<td style="border: 0">'),
            "none": ('<th style="border: 0">', '<td style="border: 0">'),
        }
        for preset, (head, cell) in cases.items():
            xml = compile_([self._table(style={"borders": {"preset": preset}})])
            self.assertIn(head, xml, preset)
            if cell:
                self.assertIn(cell, xml, preset)
            self.assertIn("border-collapse: collapse", xml)
        xml = compile_([self._table(style={"borders": {"preset": "outer", "style": "double",
                                                       "width": 3, "color": "#ff0000"}})])
        self.assertIn('<table class="table table-sm" style="border-collapse: collapse; '
                      'border: 3px double #ff0000">', xml)

    def test_table_column_borders(self):
        table = self._table(style={"borders": {"width": 2}})
        table["columns"][0]["border_right"] = True
        xml = compile_([table])
        self.assertIn('<th style="border-right: 2px solid #333333">Description</th>', xml)
        self.assertIn('<td style="border-right: 2px solid #333333">', xml)
        self.assertIn('style="border-collapse: collapse"', xml)

    def test_table_style_validated(self):
        for style in ({"head": {"background": "blue"}}, {"rows": {"valign": "baseline"}},
                      {"rows": {"height": 500}}, {"head": {"height": -1}}, {"borders": {"preset": "diagonal"}},
                      {"borders": {"style": "groove"}}, {"other": 1}, "x"):
            with self.assertRaises(compiler.CompileError, msg=style):
                compile_([self._table(style=style)])
        table = self._table()
        table["columns"][0]["border_left"] = "yes"
        with self.assertRaises(compiler.CompileError):
            compile_([table])

    # ----- languages -----

    def test_translations_choose_text_by_lang(self):
        xml = compile_([
            {"type": "text", "content": "Hello\nWorld", "translations": {"it_IT": "Ciao\nMondo", "fr_FR": ""}},
            {"type": "field", "path": "name", "label": "Order", "label_translations": {"it_IT": "Ordine"}},
            {"type": "table", "source": "order_line", "columns": [
                {"path": "name", "label": "Qty", "label_translations": {"de_DE": "Menge", "it_IT": "Qty"}}]},
        ])
        self.assertIn('<t t-set="rs_lang" t-value="lang"/>', xml)
        self.assertIn("<p><t t-if=\"rs_lang == 'it_IT'\">Ciao<br/>Mondo</t>"
                      "<t t-else=\"\">Hello<br/>World</t></p>", xml)
        self.assertNotIn("fr_FR", xml)  # empty translation: base text
        self.assertIn("<t t-if=\"rs_lang == 'it_IT'\">Ordine</t><t t-else=\"\">Order</t>", xml)
        self.assertIn("<t t-if=\"rs_lang == 'de_DE'\">Menge</t><t t-elif=\"rs_lang == 'it_IT'\">Qty</t>"
                      "<t t-else=\"\">Qty</t>", xml)

    def test_translations_validated(self):
        for block in ({"type": "text", "content": "x", "translations": {"it' or 1": "y"}},
                      {"type": "text", "content": "x", "translations": {"it_IT": 3}},
                      {"type": "text", "content": "x", "translations": ["it_IT"]},
                      {"type": "field", "path": "name", "label": "x", "label_translations": {"it_IT": "y" * 500}}):
            with self.assertRaises(compiler.CompileError, msg=block):
                compile_([block])
        with self.assertRaises(compiler.CompileError):
            compiler.compile_definition({"base_lang": "x'y", "children": []}, "sale.order", KEY, resolver=resolver)

    def test_print_lang_uses_document_template(self):
        definition = {"print_lang": {"enabled": True, "field": "partner_id"},
                      "children": [{"type": "field", "path": "name"}]}
        templates = compiler.compile_templates(definition, "sale.order", KEY, resolver=resolver)
        self.assertEqual([k for k, _a in templates], [KEY, KEY + "_document"])
        main, document = templates[0][1], templates[1][1]
        self.assertIn('<t t-set="rs_lang" t-value="o.partner_id.lang or lang"/>', main)
        self.assertIn('<t t-call="%s_document" t-lang="rs_lang"/>' % KEY, main)
        self.assertIn('<t t-name="%s_document">' % KEY, document)
        self.assertIn('<span t-field="o.name"/>', document)
        self.assertNotIn("t-field", main)
        # disabled, or editor view: a single template
        off = dict(definition, print_lang={"enabled": False})
        self.assertEqual(len(compiler.compile_templates(off, "sale.order", KEY, resolver=resolver)), 1)
        self.assertEqual(len(compiler.compile_templates(definition, "sale.order", KEY,
                                                        resolver=resolver, annotate=True)), 1)

    def test_print_lang_field_must_be_partner(self):
        for field in ("name", "order_line", "missing", "partner_id.name"):
            with self.assertRaises(compiler.CompileError, msg=field):
                compiler.compile_templates({"print_lang": {"enabled": True, "field": field}, "children": []},
                                           "sale.order", KEY, resolver=resolver)

    def test_field_align(self):
        # Without alignment the field stays inline, as before.
        self.assertIn('<span t-field="o.name"/>', compile_([{"type": "field", "path": "name"}]))
        xml = compile_([
            {"type": "field", "path": "name", "align": "right"},
            {"type": "field", "path": "name", "label": "Order no.", "align": "center"},
        ])
        self.assertIn('<div style="text-align: right"><span t-field="o.name"/></div>', xml)
        self.assertIn('<div style="text-align: center"><span><span class="o_rs_label">Order no.</span>', xml)
        with self.assertRaises(compiler.CompileError):
            compile_([{"type": "field", "path": "name", "align": "middle"}])
        canvas = self._annotated([{"type": "field", "path": "name", "align": "right"},
                               {"type": "field", "path": "name"}])
        self.assertIn('<div class="o_rs_cv_block o_rs_cv_field" data-rs-path="0"', canvas)
        self.assertIn('<span class="o_rs_cv_block o_rs_cv_field" data-rs-path="1"', canvas)

    # ----- translation of messages -----

    def test_messages_are_marked_and_translatable(self):
        italian = {
            "Invalid field path: %r": "Percorso di campo non valido: %r",
            "Empty column": "Colonna vuota",
            "%(what)s is not valid: %(value)r (%(low)g to %(high)g)":
                "%(what)s non valido: %(value)r (da %(low)g a %(high)g)",
            "Spacer height (mm)": "Altezza dello spaziatore (mm)",
        }
        gettext = lambda text: italian.get(text, text)  # noqa: E731
        with self.assertRaises(compiler.CompileError) as error:
            compile_([{"type": "field", "path": "a b"}])
        self.assertEqual(str(error.exception), "Invalid field path: 'a b'")
        self.assertEqual(error.exception.translate(gettext), "Percorso di campo non valido: 'a b'")
        with self.assertRaises(compiler.CompileError) as error:
            compile_([{"type": "spacer", "height": 0}])
        self.assertEqual(error.exception.translate(gettext),
                         "Altezza dello spaziatore (mm) non valido: 0 (da 1 a 200)")
        arch = compiler.compile_definition(
            {"children": [self._cols(2)]}, "sale.order", KEY, resolver=resolver, annotate=True,
            gettext=gettext)
        self.assertNotIn("Colonna vuota", arch)  # columns are not empty
        arch = compiler.compile_definition(
            {"children": [{"type": "columns", "children": [{"type": "column", "children": []}] * 2}]},
            "sale.order", KEY, resolver=resolver, annotate=True, gettext=gettext)
        self.assertIn("Colonna vuota", arch)

    def test_invalid_align_rejected(self):
        for block in ({"type": "text", "content": "x", "align": "middle"},
                      {"type": "section", "align": 1, "children": []},
                      {"type": "table", "source": "order_line",
                       "columns": [{"path": "name", "align": "top"}]}):
            with self.assertRaises(compiler.CompileError, msg=block):
                compile_([block])


def etree_ok(arch):
    """The annotated template is well formed XML."""
    import xml.dom.minidom
    xml.dom.minidom.parseString(arch)


class TemplateRefTest(unittest.TestCase):
    TEMPLATES = {
        7: {"key": "report_studio.rs_template_7", "model": "sale.order", "name": "Letterhead"},
        8: {"key": "report_studio.rs_template_8", "model": "res.partner", "name": "Address"},
    }

    def compile_(self, children, annotate=False, templates=TEMPLATES.get):
        return compiler.compile_definition(
            {"children": children}, "sale.order", KEY, resolver=resolver,
            annotate=annotate, templates=templates,
        )

    def test_same_model_and_link(self):
        xml = self.compile_([{"type": "template", "template_id": 7}])
        self.assertIn('<t t-call="report_studio.rs_template_7"><t t-set="o" t-value="o"/></t>', xml)
        xml = self.compile_([{"type": "template", "template_id": 8, "link": "partner_id"}])
        self.assertIn('<t t-if="o.partner_id">', xml)
        self.assertIn('t-call="report_studio.rs_template_8"><t t-set="o" t-value="o.partner_id"/>', xml)
        etree_ok(xml)

    def test_errors(self):
        bad = [
            [{"type": "template", "template_id": 9}],                      # unknown
            [{"type": "template", "template_id": "7"}],                    # not an id
            [{"type": "template", "template_id": 8}],                      # other model
            [{"type": "template", "template_id": 8, "link": "order_line"}],  # not many2one
            [{"type": "section", "children": [{"type": "template", "template_id": 7}]}],  # not page level
        ]
        for children in bad:
            with self.assertRaises(compiler.CompileError, msg=children):
                self.compile_(children)
        with self.assertRaises(compiler.CompileError):           # no templates inside a template
            self.compile_([{"type": "template", "template_id": 7}], templates=None)

    def test_annotated_label_and_fragment(self):
        xml = self.compile_([{"type": "template", "template_id": 7}], annotate=True)
        self.assertIn('data-rs-type="template"', xml)
        self.assertIn("Template: Letterhead", xml)
        fragment = compiler.compile_fragment(
            {"children": [{"type": "field", "path": "name"}]}, "sale.order",
            "report_studio.rs_template_7", resolver=resolver,
        )
        self.assertTrue(fragment.startswith('<t t-name="report_studio.rs_template_7">'))
        self.assertIn('t-field="o.name"', fragment)
        self.assertNotIn("external_layout", fragment)
        with self.assertRaises(compiler.CompileError):
            compiler.compile_fragment({"mode": "qweb", "arch": "<t/>"}, "sale.order",
                                      "report_studio.rs_template_7")


LAYOUT = {"children": [
    {"type": "zone", "zone": "header", "children": [{"type": "field", "path": "logo", "height": 12}]},
    {"type": "zone", "zone": "before", "children": []},
    {"type": "doc_content"},
    {"type": "zone", "zone": "after", "children": []},
    {"type": "zone", "zone": "footer", "children": [
        {"type": "field", "path": "report_footer"}, {"type": "page_number", "label": "Page"}]},
]}


class LayoutTest(unittest.TestCase):
    def test_layout_structure(self):
        xml = compiler.compile_layout(LAYOUT, "report_studio.rs_layout_1", resolver=resolver)
        etree_ok(xml)
        for part in ('t-name="report_studio.rs_layout_1"', '<t t-set="rs_company" t-value="company"/>',
                     't-attf-class="header o_company_#{company.id}_layout"', '<t t-out="0"/>',
                     '<t t-call="web.address_layout"/>', 'class="page"/> / <span class="topage"/>',
                     "image_data_uri(company.logo)", "max-height: 12mm",
                     "<t t-if=\"'logo' in company._fields\">"):
            self.assertIn(part, xml)
        self.assertLess(xml.index("header o_company"), xml.index("<t t-out=\"0\"/>"))
        self.assertLess(xml.index("<t t-out=\"0\"/>"), xml.index("footer o_company"))
        main = compiler.compile_layout_templates(LAYOUT, "report_studio.rs_report_1_v1",
                                                 resolver=resolver, annotate=True)
        self.assertEqual([key for key, _arch in main],
                         ["report_studio.rs_report_1_v1", "report_studio.rs_report_1_v1_layout"])
        self.assertIn('data-rs-type="zone"', main[1][1])
        self.assertIn('<span>1</span> / <span>1</span>', main[1][1])

    def test_layout_rules(self):
        bad = [
            {"children": [{"type": "text", "content": "x"}] + LAYOUT["children"]},   # block at root
            {"children": LAYOUT["children"][:2]},                                    # no document content
            {"children": LAYOUT["children"] + [{"type": "doc_content"}]},            # twice
            {"children": [{"type": "zone", "zone": "side", "children": []}, {"type": "doc_content"}]},
        ]
        for definition in bad:
            with self.assertRaises(compiler.CompileError, msg=definition):
                compiler.compile_layout(definition, "report_studio.rs_layout_1", resolver=resolver)
        with self.assertRaises(compiler.CompileError):    # zones only in layouts
            compile_([{"type": "zone", "zone": "header", "children": []}])
        with self.assertRaises(compiler.CompileError):
            compile_([{"type": "doc_content"}])

    def test_company_colors_and_address(self):
        xml = compile_([{"type": "section", "border": {"sides": ["top"], "color": "primary"},
                         "children": [{"type": "text", "content": "x"}]}])
        self.assertIn("{{rs_company.primary_color or '#000000'}}", xml)
        self.assertIn("t-attf-style=", xml)
        self.assertNotIn("__RS_", xml)
        self.assertIn('t-set="rs_company"', xml)
        xml = compiler.compile_definition(
            {"children": [{"type": "field", "path": "partner_id", "address": True}]},
            "res.company", KEY, resolver=resolver)
        self.assertIn("'widget': 'contact'", xml)
        with self.assertRaises(compiler.CompileError):
            compile_([{"type": "section", "border": {"sides": ["top"], "color": "tertiary"}, "children": []}])


class ShapeTest(unittest.TestCase):
    def test_parametric_shapes(self):
        for shape in ("wave", "bubbles", "diagonal", "band"):
            xml = compile_([{"type": "shape", "shape": shape, "height": 30, "color": "secondary",
                             "color2": "#ff0000", "opacity": 0.5, "flip": True, "mirror": True}])
            etree_ok(xml)
            self.assertIn("preserveAspectRatio=\"none\"", xml)
            self.assertIn("t-attf-fill=\"{{rs_company.secondary_color or '#000000'}}\"", xml)
            self.assertIn("height: 30mm", xml)
        xml = compile_([{"type": "shape", "shape": "wave", "behind": True}])
        self.assertIn("z-index: -1", xml)
        for bad in ({"shape": "star"}, {"height": 0}, {"opacity": 2}, {"flip": "yes"}, {"align": "top"}):
            with self.assertRaises(compiler.CompileError, msg=bad):
                compile_([dict({"type": "shape", "shape": "wave"}, **bad)])

    def test_svg_is_cleaned(self):
        svg = ('<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
               'width="200" height="100" onload="alert(1)">'
               '<script>alert(1)</script><foreignObject><div>x</div></foreignObject>'
               '<a href="https://evil"><rect width="1" height="1"/></a>'
               '<image xlink:href="https://evil/img.png"/>'
               '<rect width="10" height="10" fill="#123456" style="fill: #654321; stroke: none"/>'
               '<circle r="5" fill="none" onclick="x()"/></svg>')
        xml = compile_([{"type": "shape", "shape": "svg", "svg": svg, "recolor": True, "color": "primary"}])
        etree_ok(xml)
        for gone in ("onload", "script", "foreignObject", "evil", "onclick", "#123456", "#654321"):
            self.assertNotIn(gone, xml)
        self.assertIn('viewBox="0 0 200 100"', xml)
        self.assertIn('fill="none"', xml)
        self.assertIn("stroke: none", xml)
        self.assertIn("{{rs_company.primary_color or '#000000'}}", xml)
        for bad in ("", "<html/>", "<svg", '<!DOCTYPE svg [<!ENTITY a "b">]><svg/>',
                    '<svg xmlns="http://www.w3.org/2000/svg"><g t-esc="1"/></svg>'):
            if bad.startswith("<svg xmlns") :
                xml = compile_([{"type": "shape", "shape": "svg", "svg": bad}])
                self.assertNotIn("t-esc", xml)
                continue
            with self.assertRaises(compiler.CompileError, msg=bad):
                compile_([{"type": "shape", "shape": "svg", "svg": bad}])


class LayoutTablesTest(unittest.TestCase):
    def test_layout_tables_are_marked(self):
        # report.scss removes the phantom borders of wkhtmltopdf on these tables
        xml = compile_([{"type": "columns", "children": [
            {"type": "column", "children": []}, {"type": "column", "children": []}]}])
        self.assertIn('<table class="o_rs_columns"', xml)
        # borders removed inline too: an exported module has no Report Studio CSS
        self.assertIn('<tbody style="border: 0"><tr style="border: 0">', xml)
        self.assertIn('<td style="border: 0; width: 50%', xml)


if __name__ == "__main__":
    unittest.main()
