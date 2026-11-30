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
