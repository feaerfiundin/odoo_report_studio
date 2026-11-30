# Copyright 2026 feaerfiundin
# License AGPL-3.0 or later (https://www.gnu.org/licenses/agpl).
import base64
import json

from odoo.exceptions import AccessError, ValidationError
from odoo.tests import TransactionCase, new_test_user, tagged

from ..hooks import uninstall_hook
from ..models.rs_report_override import BASE_FLAG


@tagged("post_install", "-at_install")
class TestOverride(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.partner_model = cls.env["ir.model"]._get("res.partner")
        key = "report_studio_override.test_standard"
        cls.env["ir.ui.view"].create({
            "name": key,
            "key": key,
            "type": "qweb",
            "arch": """<t t-name="%s"><t t-call="web.html_container">
                <t t-foreach="docs" t-as="o"><p>STANDARD <t t-esc="o.name"/></p></t>
            </t></t>""" % key,
        })
        cls.original = cls.env["ir.actions.report"].create({
            "name": "Test Standard",
            "model": "res.partner",
            "report_name": key,
            "report_type": "qweb-pdf",
            "binding_model_id": cls.partner_model.id,
        })
        cls.rs_report = cls.env["rs.report"].create({
            "name": "Studio Partner",
            "model_id": cls.partner_model.id,
        })
        cls.rs_report._create_version(json.dumps({"children": [
            {"type": "text", "content": "RS SUBSTITUTE"},
            {"type": "field", "path": "name"},
        ]}))
        cls.partner = cls.env["res.partner"].create({"name": "Override Partner"})
        cls.company2 = cls.env["res.company"].create({"name": "RS Override Co 2"})

    def _override(self, **vals):
        return self.env["rs.report.override"].create({
            "original_report_id": self.original.id,
            "rs_report_id": self.rs_report.id,
            **vals,
        })

    def _html(self, ref=None, records=None, env=None):
        env = env or self.env
        html, _fmt = env["ir.actions.report"]._render_qweb_html(
            ref or self.original.report_name, (records or self.partner).ids)
        return html

    def _bindings(self, env=None):
        env = env or self.env
        return [a["id"] for a in env["ir.actions.actions"].get_bindings(
            "res.partner").get("report", [])]

    def test_substitution_and_base_entry(self):
        self.assertIn(b"STANDARD", self._html())
        override = self._override()
        html = self._html()
        self.assertIn(b"RS SUBSTITUTE", html)
        self.assertIn(b"Override Partner", html)
        self.assertNotIn(b"STANDARD", html)
        # the same through the record, the id and the PDF path (HTML in tests)
        self.assertIn(b"RS SUBSTITUTE", self._html(ref=self.original))
        pdf, _fmt = self.env["ir.actions.report"]._render_qweb_pdf(
            self.original.id, self.partner.ids)
        self.assertIn(b"RS SUBSTITUTE", pdf)
        # "(Odoo)" entry: same report, flag in its context, in the Print menu
        base = override.base_report_id
        self.assertTrue(base)
        self.assertEqual(base.name, "Test Standard (Odoo)")
        self.assertEqual(base.report_name, self.original.report_name)
        self.assertTrue(base[BASE_FLAG])
        self.assertEqual(base.read()[0]["context"], {BASE_FLAG: True})
        self.assertNotIn("context", self.original.read()[0])
        self.assertFalse(base.attachment)
        self.assertIn(base.id, self._bindings())
        self.assertIn(self.original.id, self._bindings())
        flagged = self.env(context=dict(self.env.context, **{BASE_FLAG: True}))
        self.assertIn(b"STANDARD", self._html(env=flagged))
        # by report_name Odoo still finds the standard report, not the copy
        self.assertEqual(
            self.env["ir.actions.report"]._get_report(self.original.report_name),
            self.original)
        self.assertTrue(override.in_print_menu)
        self.assertEqual(override.display_name, "Test Standard → Studio Partner")
        # archived: standard report again, the copy goes away
        override.action_archive()
        self.assertFalse(base.exists())
        self.assertIn(b"STANDARD", self._html())
        override.action_unarchive()
        self.assertTrue(override.base_report_id)
        self.assertIn(b"RS SUBSTITUTE", self._html())
        override.unlink()
        self.assertFalse(self.env["rs.report.override"]._base_report(self.original))

    def test_company(self):
        override = self._override(company_id=self.company2.id)
        # current company: no substitution, no "(Odoo)" entry in its Print menu
        self.assertIn(b"STANDARD", self._html())
        self.assertNotIn(override.base_report_id.id, self._bindings())
        # documents of company 2
        partner2 = self.env["res.partner"].create({
            "name": "Co2 Partner", "company_id": self.company2.id})
        self.assertIn(b"RS SUBSTITUTE", self._html(records=partner2))
        # current company 2: substitution and "(Odoo)" entry
        env2 = self.env(context=dict(self.env.context, allowed_company_ids=[
            self.company2.id, self.env.company.id]))
        self.assertIn(b"RS SUBSTITUTE", self._html(env=env2))
        self.assertIn(override.base_report_id.id, self._bindings(env=env2))
        # one substitution per report and company
        with self.assertRaises(ValidationError):
            self._override(company_id=self.company2.id)
        self._override()  # the current company is another one

    def test_disabled_report_prints_standard(self):
        override = self._override()
        self.assertFalse(override.warning)
        self.rs_report.enabled = False
        override.invalidate_recordset(["warning"])
        self.assertTrue(override.warning)
        self.assertIn(b"STANDARD", self._html())
        self.rs_report.enabled = True
        self.rs_report.action_archive()
        self.assertIn(b"STANDARD", self._html())

    def test_checks(self):
        other = self.env["rs.report"].create({
            "name": "Studio Users",
            "model_id": self.env["ir.model"]._get("res.users").id,
        })
        with self.assertRaises(ValidationError):
            self._override(rs_report_id=other.id)
        with self.assertRaises(ValidationError):
            self._override(original_report_id=self.rs_report.action_id.id)
        self.assertTrue(self.rs_report.action_id.rs_managed)
        self.assertFalse(self.original.rs_managed)
        found = self.env["ir.actions.report"].search([("rs_managed", "=", True)])
        self.assertIn(self.rs_report.action_id, found)
        self.assertNotIn(self.original, found)

    def test_mail_template_attachment(self):
        template = self.env["mail.template"].create({
            "name": "Override mail",
            "model_id": self.partner_model.id,
            "subject": "Doc",
            "report_template_ids": [(6, 0, self.original.ids)],
        })
        override = self._override()
        self.assertEqual(override.mail_template_ids, template)
        values = template._generate_template(self.partner.ids, ["report_template_ids"])
        attachments = values[self.partner.id]["attachments"]
        self.assertEqual(len(attachments), 1)
        self.assertIn(b"RS SUBSTITUTE", base64.b64decode(attachments[0][1]))

    def test_invoice_flag(self):
        if "is_invoice_report" not in self.env["ir.actions.report"]._fields:
            self.skipTest("account is not installed")
        invoices = self.env.ref("account.account_invoices")
        rs_invoice = self.env["rs.report"].create({
            "name": "Studio Invoice",
            "model_id": self.env["ir.model"]._get("account.move").id,
        })
        override = self.env["rs.report.override"].create({
            "original_report_id": invoices.id,
            "rs_report_id": rs_invoice.id,
        })
        self.assertTrue(rs_invoice.action_id.is_invoice_report)
        # the "(Odoo)" copy is not offered by Send & Print
        self.assertFalse(override.base_report_id.is_invoice_report)
        Report = self.env["ir.actions.report"]
        self.assertEqual(
            Report._get_report(invoices.report_name), invoices)
        self.assertTrue(Report._is_invoice_report(invoices.report_name))

    def test_access(self):
        editor = new_test_user(self.env, login="rs_override_editor",
                               groups="base.group_user,report_studio.group_rs_editor")
        manager = new_test_user(self.env, login="rs_override_manager",
                                groups="base.group_user,report_studio.group_rs_manager")
        with self.assertRaises(AccessError):
            self.env["rs.report.override"].with_user(editor).search([])
        override = self.env["rs.report.override"].with_user(manager).create({
            "original_report_id": self.original.id,
            "rs_report_id": self.rs_report.id,
        })
        self.assertTrue(override.base_report_id)
        self.assertTrue(override.with_user(manager).read(["mail_template_ids", "warning"]))
        # a plain user prints the substitute
        user = new_test_user(self.env, login="rs_override_user", groups="base.group_user")
        self.assertIn(b"RS SUBSTITUTE", self._html(env=self.env(user=user)))

    def test_deleted_reports_remove_the_entry(self):
        override = self._override()
        base = override.base_report_id
        self.rs_report.unlink()
        self.assertFalse(override.exists())
        self.assertFalse(base.exists())
        rs_report = self.env["rs.report"].create({
            "name": "Studio Partner 2", "model_id": self.partner_model.id})
        override = self._override(rs_report_id=rs_report.id)
        base = override.base_report_id
        self.original.unlink()
        self.assertFalse(override.exists())
        self.assertFalse(base.exists())

    def test_uninstall_hook(self):
        override = self._override()
        base = override.base_report_id
        uninstall_hook(self.env)
        self.assertFalse(base.exists())
        self.assertTrue(self.original.exists())
