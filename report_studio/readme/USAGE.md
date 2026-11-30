1. Open **Report Studio → Saved Layouts** and press **New**.
2. Enter the name, choose the model (e.g. `sale.order`) or a starting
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
