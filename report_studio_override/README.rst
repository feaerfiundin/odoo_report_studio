===========================
Report Studio Substitutions
===========================

..
   !!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!
   !! This file is generated from the readme/ fragments !!
   !! with the structure of oca-gen-addon-readme.      !!
   !! Changes here may be overwritten: edit readme/.    !!
   !!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!

.. |badge1| image:: https://img.shields.io/badge/maturity-Beta-yellow.png
    :target: https://odoo-community.org/page/development-status
    :alt: Beta
.. |badge2| image:: https://img.shields.io/badge/licence-AGPL--3-blue.png
    :target: http://www.gnu.org/licenses/agpl-3.0-standalone.html
    :alt: License: AGPL-3
.. |badge3| image:: https://img.shields.io/badge/github-feaerfiundin%2Fodoo__report__studio-lightgray.png?logo=github
    :target: https://github.com/feaerfiundin/odoo_report_studio/tree/18.0/report_studio_override
    :alt: feaerfiundin/odoo_report_studio

|badge1| |badge2| |badge3|

Prints a Report Studio report in place of a standard Odoo report (e.g. the
invoice, the quotation, the delivery slip), without changing the records of
the other modules.

The substitution is made when the PDF is rendered, so it applies to every way
of printing the standard report, in every module:

- the **Print** buttons of the documents and the entry in their Print menu;
- the **email templates** that attach the report (e.g. *Send by Email* of
  quotations and purchase orders);
- **Send & Print** of the invoices (the invoice keeps the accounting
  features: company of the invoice, electronic invoice embedded in the PDF);
- the customer portal.

Each substitution belongs to one company. The file name stays the one of the
standard report. The standard report stays in the Print menu as
"*Name* (Odoo)" in the companies where it is substituted. An update of the
other modules keeps the substitutions; archiving a substitution or
uninstalling the module prints the standard report again.

**Table of contents**

.. contents::
   :local:

Usage
=====

Open **Report Studio → Substitutions** (Report Studio administrators) and
press **New**:

1. **Standard Report**: the Odoo report to replace (e.g. *Invoices*). Only
   PDF reports are offered, not the Report Studio reports.
2. **Report Studio Report**: a report of the same document (e.g. a report on
   *Journal Entry* for the invoice). A disabled or archived Report Studio
   report is not used: the standard report is printed, and the substitution
   shows a warning.
3. **Company**: the substitution applies to the documents of this company
   (multi company: one substitution per report and company).

The **Where It Is Used** tab lists the Print menu entry and the email
templates that attach the standard report, and the "*Name* (Odoo)" entry that
still prints it.

Archive a substitution (switch in the list, or **Actions → Archive**) to go
back to the standard report.

Known issues / Roadmap
======================

- A document already printed and stored keeps its PDF: e.g. a confirmed
  invoice that has been sent or printed prints the stored PDF, made with the
  report used at that time. Only the new documents get the Report Studio
  report.
- The substitution is chosen per company. A choice per customer (like the
  invoice template of the contact) may follow.
- The standard report is found by its technical name (report_name): two
  print actions with the same technical name are substituted together.

Bug Tracker
===========

Bugs are tracked on `GitHub Issues <https://github.com/feaerfiundin/odoo_report_studio/issues>`_.
In case of trouble, please check there if your issue has already been reported.

Credits
=======

Authors
-------

- feaerfiundin

Contributors
------------

- feaerfiundin

Maintainers
-----------

This module is maintained by feaerfiundin.

This module is part of the `feaerfiundin/odoo_report_studio <https://github.com/feaerfiundin/odoo_report_studio/tree/18.0/report_studio_override>`_ project on GitHub.

You are welcome to contribute.
