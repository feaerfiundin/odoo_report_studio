=============
Report Studio
=============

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
    :target: https://github.com/feaerfiundin/odoo_report_studio/tree/18.0/report_studio
    :alt: feaerfiundin/odoo_report_studio

|badge1| |badge2| |badge3|

Visual designer for QWeb/PDF reports, built with blocks and with a
permanent version history.

Reports are designed in an editor with three panels: the toolbox on the
left, the page in the center (rendered with the data of a real record, in
the company document layout) and the properties of the selected block on
the right.

Available blocks:

- **Content**: Text, Field (with an optional label), Table (a one2many or
  many2many field, with column widths in percent) and Grid (a free table:
  rows and columns of cells that hold any block, merged cells, borders by
  scheme or per cell, row heights and cell backgrounds, e.g. to draw boxes
  to fill in by hand).
- **Layout**: Section, Columns (2 to 4, with an optional vertical line),
  Condition, Separator, Spacer and Page Break.

Every block can set its font (size, bold, italic, underline), text
alignment and inner margins where it makes sense. Inside a grid cell or a
section, a block can also be placed at the top, middle or bottom (e.g. a
caption at the top of a box and the value at the bottom), when the
container has a height; cells, columns and sections align their content
vertically too. Sections can have a label
bar and borders, a width in percent or mm with left/center/right position, a
fixed height with the content aligned top/middle/bottom, and a source (a
many2one field, e.g. the customer) whose fields the blocks inside use (each
block can still use the document fields). A section can be repeated at the
top or at the bottom of every page of the PDF (e.g. the shipping data of a
delivery note): it joins the company header/footer and the page margins grow
by its height; tables have a style popup with header, row (also
alternate) and column backgrounds, border schemes, column borders and row
heights. Fields are chosen like in Odoo many2one fields: a few suggestions
and "Search More..." with a searchable list, relations included. Free Python expressions
are never accepted: conditions only compare validated field paths with
scalar values.

Saving creates a new version (the printed one) or only a draft of the work
in progress. The Versions popup shows every version with its editable
comment: a version can be made the active one again, restored as a new
version, copied into a new report or deleted (never the active one).

Reusable blocks: any block (e.g. a section with the data of a contact) can
be saved with "Save as Block" and inserted in other reports from the
"Custom Content" group of the toolbox. A block saved on a linked model
(e.g. res.partner) adapts to each document through the linking field
(customer, delivery address...); the insertion is an independent copy. Native Odoo documents can be copied
into an editable free QWeb report (Administrators only).

Texts, field labels and table headers can be translated, and a report can
be printed in the language of the customer, like the native Odoo documents.

**Table of contents**

.. contents::
   :local:

Configuration
=============

Give users a Report Studio role from the **Report Studio** tab of the user
form (Settings → Users):

- **User**: prints the reports, no access to the designer.
- **Viewer**: sees the designer, the history and the preview, read only.
- **Editor**: creates reports, saves and restores versions, manages the
  Print menu entries.
- **Administrator**: also edits free QWeb and changes the Report Studio roles
  of the other users.

Languages: activate them in Settings → Languages. The editor offers every
active language; the main one is the default language of contacts.

Usage
=====

1. Open **Report Studio → Saved Layouts** and press **New**.
2. Enter the name, choose the model (e.g. ``sale.order``) or a starting
   document, and press **Open Visual Editor**.
3. Add blocks from the toolbox: click (the block goes inside the selected
   Section, Column or Condition, or after the selected block) or drag it to
   the right spot of the page. Click a block in the page to edit its
   properties; the bar above the selected block moves it (arrows or drag
   handle) and deletes it.
4. Press **Preview** for the PDF, **Save** to create a new version or to
   save only a draft; **Versions** lists, comments, activates, restores,
   copies and deletes the versions. **Save as Block** saves the selected
   block as a reusable block (menu **Report Studio → Reusable Blocks** to
   rename or delete them).
5. To translate the texts, choose a language in the language menu of the
   top bar and write the texts in that language; empty texts are printed in
   the main language. Click an empty spot of the page and enable **Print in
   the customer language** to print in the language of the contact.

Reports are **Active** (in use, they can be in the Print menu) or inactive
(suspended, still listed): switch it from the list or the editor. Archive /
Unarchive them from the **Actions** menu of the list: an archived report is
inactive, hidden, shown only with the **Archived** filter, and cannot be
activated until it is unarchived.

Report page: a click on a report in Saved Layouts opens its page. On top
the **Editor** button opens the visual editor; in the middle the settings
(name, model or starting document for a new report, Active, Print menu,
printing and language settings); below the tabs **Notes**, **Versions**
(activate, restore, copy, delete, comments), **JSON** (definition of the
active version) and **QWeb / XML** (generated templates). On the right the
chatter keeps the history of the report (creation, versions, drafts,
changes) and allows messages, notes, activities, attachments and followers.
An archived report shows the red **Archived** ribbon and cannot be changed;
its editor opens read only.

Reusable blocks (menu **Reusable Blocks**): created with **New** (name and
model, then **Editor**) or with **Save as Block** in the editor. They have
the same page as the reports, without the print settings: versions, notes,
JSON, QWeb / XML, chatter, **Active** switch and archive. The editor offers
the active blocks in the **Custom Content** group and inserts a copy of their
active version: later changes of a block do not touch the reports.

Templates (menu **Templates**): page level content (e.g. a letterhead or
the general conditions), created with **New** or with **Save as Template**
in the editor of a report. They have the same page as the blocks (versions,
notes, JSON, QWeb / XML, chatter, Active switch, archive). The **Template**
button of the editor inserts an active template in the page, on the
document or on a linked record (e.g. the customer): it is not copied, the
report shows it locked and always prints its active version. A template is
changed only from its own page; a template used by a report cannot be
deleted (archive it).

Document layouts (menu **Structures > Document Layouts**): new structures for
**Configure Document Layout** of Odoo, valid for every printed document of
a company. A layout has fixed zones (header and footer repeated on every
page, before and after the document) around the document content (customer
address, title, document), filled with the blocks of the editor. The field
selector shows first the **Document Layout** fields (logo, tagline, company
details, address, footer...). Colors can be the **primary / secondary
color of the company** (P / S buttons), everywhere in the reports too. The
**Shape** block draws a wave, bubbles, a diagonal or straight band, or an
imported SVG image (cleaned of scripts and external links), with company
colors, opacity, size and "behind the next content". The **Page Number**
block prints "Page 1 / 3". While active, a layout is offered in Configure
Document Layout (button on its page), with Odoo's own preview; a layout
chosen by a company cannot be deactivated, archived or deleted. The menu
**Structures > Configure Document Layout** of Report Studio opens the same wizard of the
General Settings, also for the Report Studio administrators who are not
Odoo administrators: they can change only the fields of the wizard, for
their own companies.

Export: select reports in Saved Layouts (or Reports) and use **Actions →
Export Report**. The popup offers **QWeb XML**, a data file for an Odoo
module (QWeb templates and print action, working without Report Studio
except for sections repeated on every page and the "Do not split across
pages" style), or **JSON**, to import into Report Studio in this or another
database with the **Import** button next to **New**. A document layout
exported as XML gives its QWeb template and the record that offers it in
Configure Document Layout; the file is compiled again from the active
versions, so it works without Report Studio. Imported reports start
at version 1, out of the Print menu.

To print from the business documents (e.g. from the customer invoice), open
**Report Studio → Reports**, open the report and press **Add to Print
Menu**. The report is then listed in the Print menu of its model. Paper
format, printed file name and attachment are set on the same page.

To print a Report Studio report in place of a standard Odoo report (Print
buttons, email templates, Send & Print of the invoices), install the module
**report_studio_override** (menu **Report Studio → Substitutions**).

Known issues / Roadmap
======================

- **Document backgrounds from images**: import a PNG (or JPEG) and convert
  it to SVG (vectorization: color reduction and contour tracing), to use it
  as the background of a document layout or in a Shape block. The colors
  of the traced image can be replaced by the primary / secondary color of
  the company, and the result is cleaned like the imported SVG images.
- **Test Print and Help** buttons of the editor, still shown as
  "coming soon".
- **Semantic blocks**: ready made company header, addresses (invoicing,
  delivery), totals with taxes, payment terms.
- **Invoice template per customer**: the standard reports (invoice,
  quotation...) are replaced per company by the module
  report_studio_override; a choice per customer (template set on the
  contact) may follow.
- **Drawing of shapes** in the editor (rectangles, circles, lines, waves
  with control points), besides the ready made shapes and the imported SVG.
- **Background image of Configure Document Layout** ("Custom" background)
  chosen and previewed from Report Studio.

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

This module is part of the `feaerfiundin/odoo_report_studio <https://github.com/feaerfiundin/odoo_report_studio/tree/18.0/report_studio>`_ project on GitHub.

You are welcome to contribute.
