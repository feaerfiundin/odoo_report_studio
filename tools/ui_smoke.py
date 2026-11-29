"""Smoke test dell'interfaccia di Report Studio con Playwright (Chromium headless).

Non fa parte del modulo Odoo: serve per provare l'editor in un browser vero
dalla VM di test, senza interfaccia grafica. Ogni passo registra esito,
notifiche/dialog Odoo e screenshot; alla fine elenca errori JS e risposte HTTP
>= 400 e scrive report.json nella cartella di output.

Esecuzione con l'immagine locale rs-playwright (vedi tools/README.md):

    docker run --rm --network stack --user "$(id -u):$(id -g)" -e HOME=/tmp \
      -v "$PWD/tools:/tools:ro" -v /percorso/output:/out \
      rs-playwright:local python3 /tools/ui_smoke.py --base http://stack-odoo:8069

Codice di uscita: 0 se tutti i passi riescono e non ci sono errori JS, 1 altrimenti.
I report creati dal test restano nel database (database di prova).
"""
import argparse
import json
import sys
import time

from playwright.sync_api import sync_playwright

ap = argparse.ArgumentParser()
ap.add_argument("--base", default="http://stack-odoo:8069")
ap.add_argument("--db", default="report_studio")
ap.add_argument("--login", default="admin")
ap.add_argument("--password", default="admin")
ap.add_argument("--out", default="/out")
ap.add_argument("--model", default="sale.order")
args = ap.parse_args()

STAMP = time.strftime("%H%M%S")
SKIPPED = "saltato: nessun documento Odoo per questo ruolo"
archived = {}
events = []
steps = []
step_no = 0



STRUCTURE_MENUS = {
    "Strutture documento": "report_studio.menu_report_studio_layouts_document",
    "Configura struttura documento": "report_studio.menu_report_studio_configure_layout",
}


def open_structures_menu(page, item):
    """Voce del menu Strutture (sottomenu a discesa della barra in alto); per
    identificativo del menu, così non dipende dalla lingua dell'utente."""
    page.locator(".o_main_navbar [data-menu-xmlid='report_studio.menu_report_studio_structures']").first.click()
    page.locator(f".o-dropdown--menu [data-menu-xmlid='{STRUCTURE_MENUS[item]}']").first.click()

def log_event(kind, text):
    events.append({"step": step_no, "kind": kind, "text": text[:2000]})


def ui_messages(page):
    out = []
    for sel in (".o_notification", ".o_error_dialog", ".o_dialog .modal-body"):
        for el in page.locator(sel).all():
            try:
                text = el.inner_text(timeout=500).strip()
            except Exception:
                continue
            if text:
                out.append(f"{sel}: {' '.join(text.split())[:400]}")
    return out


def close_notifications(page):
    for btn in page.locator(".o_notification .o_notification_close").all():
        try:
            btn.click(timeout=500)
        except Exception:
            pass


def step(page, name, fn):
    global step_no
    step_no += 1
    t0 = time.time()
    res = {"n": step_no, "name": name, "ok": True}
    try:
        info = fn()
        if info:
            res["info"] = info
    except Exception as exc:
        res["ok"] = False
        res["error"] = f"{type(exc).__name__}: {str(exc).splitlines()[0][:400]}"
    page.wait_for_timeout(400)
    res["ui"] = ui_messages(page)
    res["shot"] = f"{args.out}/{step_no:02d}_{name}.png"
    page.screenshot(path=res["shot"])
    res["sec"] = round(time.time() - t0, 1)
    steps.append(res)
    mark = "OK " if res["ok"] else "ERR"
    print(f"[{mark}] {step_no:02d} {name} ({res['sec']}s) {res.get('info', '')} {res.get('error', '')}", flush=True)
    for msg in res["ui"]:
        print(f"       ui> {msg}", flush=True)
    # Un dialog d'errore aperto bloccherebbe i passi successivi.
    for btn in page.locator(".o_error_dialog .btn-primary, .o_dialog .btn-close").all():
        try:
            btn.click(timeout=500)
        except Exception:
            pass
    close_notifications(page)
    return res["ok"]


def expect(cond, message):
    if not cond:
        raise AssertionError(message)


with sync_playwright() as p:
    browser = p.chromium.launch()
    ctx = browser.new_context(viewport={"width": 1600, "height": 1000}, locale="it-IT")
    page = ctx.new_page()
    page.set_default_timeout(15000)
    page.on("console", lambda m: m.type == "error" and log_event("console.error", m.text))
    page.on("pageerror", lambda e: log_event("pageerror", str(e)))
    page.on("response", lambda r: r.status >= 400 and log_event("http", f"{r.status} {r.request.method} {r.url}"))

    app = ".o_rs_app"
    topbar = ".o_rs_topbar"
    lst = ".o_list_view"
    row = f"{lst} .o_data_row"

    def wait_list_reload(action):
        with page.expect_response(lambda r: "rs.report/search_read" in r.url):
            action()
        page.wait_for_timeout(300)

    def back_to_form():
        """Dall'editor torna alla scheda del report (pulsante Indietro), confermando l'eventuale dialog."""
        page.locator(f"{topbar} .o_rs_back").click()
        page.wait_for_timeout(500)
        modal = page.locator(".o_dialog")
        if modal.count():
            modal.locator("button.btn-primary").click()
        page.wait_for_selector(".o_form_view", timeout=20000)
        page.wait_for_timeout(500)

    def go_list():
        """Torna a Saved Layouts dall'editor o dalla scheda del report."""
        if page.locator(topbar).count():
            back_to_form()
        if page.locator(".o_form_view").count():
            page.locator(".o_breadcrumb a", has_text="Saved Layouts").first.click()
        page.wait_for_selector(row)
        page.wait_for_timeout(1000)

    def form_select(field, text, value_prefix=""):
        """Sceglie in un campo selezione della scheda l'opzione che contiene text."""
        select = page.locator(f".o_form_view .o_field_widget[name={field}] select")
        options = select.locator(f"option[value*='{value_prefix}']" if value_prefix else "option", has_text=text)
        if not options.count():
            return None
        option = options.first
        select.select_option(option.get_attribute("value"))
        page.wait_for_timeout(300)
        return option.inner_text()

    def form_many2one(field, text):
        """Campo many2one della scheda: scrive e sceglie il primo suggerimento."""
        box = page.locator(f".o_form_view .o_field_widget[name={field}] input")
        if not box.count():
            return None
        for attempt in range(2):
            box.fill("")
            box.fill(text)
            try:
                page.wait_for_selector(".o-autocomplete--dropdown-menu .o-autocomplete--dropdown-item a", timeout=10000)
                break
            except Exception:
                if attempt:
                    return None
        item = page.locator(".o-autocomplete--dropdown-menu .o-autocomplete--dropdown-item a", has_text=text).first
        if not item.count():
            return None
        label = item.inner_text()
        item.click()
        page.wait_for_timeout(300)
        return label

    def open_editor():
        """Pulsante Editor della scheda (salva prima la scheda nuova)."""
        page.click(".o_form_view .o_rs_open_editor")
        page.wait_for_selector(topbar, timeout=20000)

    def list_names():
        return [t.strip() for t in page.locator(f"{row} td[name=name]").all_inner_texts()]

    def click_new():
        page.click(".o_control_panel .o_list_button_add")
        page.wait_for_selector(".o_form_view .o_field_widget[name=setup_model_id]")

    def notification_text():
        page.wait_for_selector(".o_notification", timeout=15000)
        return " | ".join(page.locator(".o_notification").all_inner_texts())

    canvas = page.frame_locator(".o_rs_canvas_frame")
    block_labels = {"section": "Sezione", "text": "Testo", "field": "Campo", "table": "Tabella", "if": "Condizione",
                    "columns": "Colonne", "separator": "Separatore", "spacer": "Spaziatore",
                    "page_break": "Interruzione di pagina", "grid": "Griglia", "cell": "Cella",
                    "shape": "Forma", "page_number": "Numero di pagina"}

    def wait_canvas():
        """Aspetta che la pagina centrale sia ridisegnata dopo le ultime modifiche."""
        page.wait_for_timeout(700)  # pausa dell'editor prima di ridisegnare
        page.wait_for_selector(".o_rs_canvas_loading", state="detached", timeout=30000)
        page.wait_for_timeout(300)

    def count_in_canvas(btype):
        try:
            return canvas.locator(f"[data-rs-type={btype}]").count()
        except Exception:
            return 0

    def add_block(btype):
        before = count_in_canvas(btype)
        page.click(f".o_rs_toolbox button[data-type={btype}]")
        # Il nuovo blocco è selezionato: pannello Proprietà del tipo giusto.
        page.wait_for_selector(f".o_rs_props_title:text-is('{block_labels[btype]}')")
        # Il titolo del pannello può essere già quello giusto (blocco dello stesso
        # tipo selezionato prima): si aspetta che il nuovo blocco sia nella pagina.
        for _attempt in range(40):
            if count_in_canvas(btype) > before:
                break
            page.wait_for_timeout(250)
        page.wait_for_timeout(200)

    def set_field(locator, value):
        """Scelta del campo (autocompletamento in stile Odoo): scrive e conferma con Tab."""
        if isinstance(locator, str):
            locator = page.locator(locator)
        inp = locator.locator("input.o-autocomplete--input")
        inp.fill(value)
        inp.press("Tab")
        page.wait_for_timeout(150)

    def delete_selected():
        """Cestino nella barra del blocco selezionato (pagina centrale)."""
        wait_canvas()
        canvas.locator(".o_rs_cv_toolbar .o_rs_cv_delete").click()
        page.wait_for_timeout(200)

    def drag_in_canvas(target_css, mode, toolbox_type=None, has_text=None):
        """Trascinamento simulato (eventi HTML5): dalla maniglia della barra, o da un
        pulsante della colonna Blocchi, fino a prima/dopo/dentro un blocco della pagina."""
        if toolbox_type:
            page.locator(f".o_rs_toolbox button[data-type={toolbox_type}]").evaluate(
                "el => el.dispatchEvent(new DragEvent('dragstart', {bubbles: true, dataTransfer: new DataTransfer()}))")
        else:
            canvas.locator(".o_rs_cv_toolbar .o_rs_cv_grip").evaluate(
                "el => el.dispatchEvent(new DragEvent('dragstart', {bubbles: true, dataTransfer: new DataTransfer()}))")
        target = canvas.locator(target_css, has_text=has_text) if has_text else canvas.locator(target_css)
        target.first.evaluate("""(el, mode) => {
            const r = el.getBoundingClientRect();
            const y = mode === 'before' ? r.top + 1 : mode === 'after' ? r.bottom - 1 : r.top + r.height / 2;
            const opts = {bubbles: true, cancelable: true, clientX: r.left + 5, clientY: y,
                          dataTransfer: new DataTransfer()};
            el.dispatchEvent(new DragEvent('dragover', opts));
            el.dispatchEvent(new DragEvent('drop', opts));
        }""", mode)
        wait_canvas()

    def set_number(selector, value, attempts=3):
        """Scrive un numero e conferma con Tab; riprova se un ridisegno del pannello
        avvenuto nello stesso istante lo ha perso (succede solo a velocità da script)."""
        for _attempt in range(attempts):
            box = page.locator(selector)
            box.fill(str(value))
            box.press("Tab")
            page.wait_for_timeout(250)
            if page.locator(selector).input_value() == str(value):
                return
        raise AssertionError(f"valore {value} non registrato in {selector}")

    def select_parent():
        """Pulsante "Seleziona il contenitore" della barra del blocco selezionato."""
        wait_canvas()
        canvas.locator(".o_rs_cv_toolbar .o_rs_cv_parent").click()

    def canvas_types():
        """Tipi dei blocchi nella pagina centrale, in ordine."""
        wait_canvas()
        return canvas.locator("[data-rs-path]").evaluate_all("els => els.map(e => e.dataset.rsType)")

    # ---------------------------------------------------------------- passi

    def login():
        page.goto(f"{args.base}/web/login?db={args.db}")
        page.fill("input[name=login]", args.login)
        page.fill("input[name=password]", args.password)
        page.click("button[type=submit]")
        page.wait_for_selector(".o_main_navbar", timeout=30000)

    def open_from_menu():
        page.click(".o_navbar_apps_menu button")
        page.locator(".o_app", has_text="Report Studio").first.click()
        page.wait_for_selector(lst, timeout=30000)
        brand = page.locator(".o_menu_brand").inner_text().strip()
        expect(brand == "Report Studio", f"titolo della barra: {brand!r}")
        return f"barra: {brand}, report in elenco: {page.locator(row).count()}"

    def list_layout():
        """Nuovo a sinistra del titolo, barra di ricerca senza filtri, colonna Attivo dopo Ultima modifica."""
        facets = page.locator(".o_searchview .o_facet_values").all_inner_texts()
        expect(not facets, f"filtri preimpostati all'apertura: {facets!r}")
        new_box = page.locator(".o_control_panel .o_list_button_add").bounding_box()
        title_box = page.locator(".o_control_panel .o_breadcrumb").bounding_box()
        expect(new_box["x"] < title_box["x"], "Nuovo non è a sinistra di Saved Layouts")
        expect(page.locator(".o_control_panel .o_searchview").count() == 1, "barra di ricerca assente")
        headers = [h.strip() for h in page.locator(f"{lst} thead th").all_inner_texts() if h.strip()]
        expect("Attivo" in headers and headers.index("Attivo") == headers.index("Ultima modifica") + 1,
               f"intestazioni: {headers}")
        return f"colonne: {headers}"

    def sort_by_name():
        page.locator(f"{lst} thead th[data-name=name]").click()
        page.wait_for_timeout(800)
        names = list_names()
        expect(names == sorted(names, key=str.casefold) or names == sorted(names, key=str.lower),
               f"non ordinato: {names[:5]}")
        page.locator(f"{lst} thead th[data-name=name]").click()
        page.wait_for_timeout(800)
        desc = list_names()
        expect(desc[0] == names[-1] or desc != names, "secondo clic non inverte l'ordine")
        return f"primo: {names[0]!r}, dopo il secondo clic: {desc[0]!r}"

    def search_by_name():
        page.fill(".o_searchview_input", f"Copia {STAMP}")
        page.keyboard.press("Enter")
        page.wait_for_timeout(1000)
        names = list_names()
        expect(names == [f"Copia {STAMP}"], f"ricerca: {names}")
        page.locator(".o_searchview .o_facet_remove").last.click()
        page.wait_for_timeout(1000)
        return "trovato solo il report cercato"

    def new_blank_report():
        click_new()
        page.fill(".o_form_view .o_field_widget[name=name] input", f"Smoke {STAMP}")
        # Modello: 4 suggerimenti + "Cerca ancora..." con il popup di ricerca.
        box = page.locator(".o_form_view .o_field_widget[name=setup_model_id] input")
        box.click()
        items = ".o-autocomplete--dropdown-menu .o-autocomplete--dropdown-item"
        page.wait_for_function(
            "[...document.querySelectorAll('.o-autocomplete--dropdown-item')].some(e => /Cerca/.test(e.textContent))",
            timeout=15000,
        )
        suggested = [t.strip() for t in page.locator(items).all_inner_texts()]
        expect(len(suggested) == 5 and "Cerca" in suggested[-1], f"suggerimenti: {suggested}")
        page.locator(items, has_text="Cerca").click()
        dialog = page.locator(".o_dialog")
        dialog.locator(".o_searchview_input").fill(args.model)
        dialog.locator(".o_searchview_input").press("Enter")
        page.wait_for_timeout(800)
        dialog.locator(".o_data_row", has_text=args.model).first.locator("td.o_data_cell").first.click()
        page.wait_for_selector(".o_dialog", state="detached")
        chosen = box.input_value()
        expect(chosen, "modello non scelto dal popup")
        open_editor()
        recs = page.locator(f"{topbar} select option").count()
        expect(recs > 0, "nessun record per l'anteprima")
        return f"suggeriti {suggested[:4]}; dal popup: {chosen}; record per l'anteprima: {recs}"

    def build_blocks():
        add_block("section")
        add_block("text")                      # dentro la sezione selezionata
        page.fill(".o_rs_props textarea", "Riga 1\nRiga 2")
        select_parent()                        # torna alla sezione
        page.wait_for_selector(".o_rs_props_title:text-is('Sezione')")
        add_block("field")                     # nella sezione
        set_field(".o_rs_props .o_rs_path_field", "name")
        add_block("table")                     # accanto al campo
        set_field(".o_rs_props .o_rs_path_source", "order_line")
        set_field(page.locator(".o_rs_props .o_rs_column").nth(0).locator(".o_rs_path_column"), "name")
        page.fill(".o_rs_props input[placeholder=etichetta] >> nth=0", "Descrizione")
        add_block("if")
        set_field(".o_rs_props .o_rs_path_if", "amount_total")
        page.select_option(".o_rs_props select", ">")
        page.fill(".o_rs_props label:has-text('Valore') + input", "0")
        add_block("text")
        page.fill(".o_rs_props textarea", "Totale positivo")
        types = canvas_types()
        expect(types == ["section", "text", "field", "table", "if", "text"], f"blocchi nella pagina: {types}")
        # La pagina mostra i dati reali e il testo appena digitato.
        expect(canvas.locator(".page").locator("text=Totale positivo").count() == 1, "testo non aggiornato nella pagina")
        expect(canvas.locator("th:has-text('Descrizione')").count() == 1, "tabella senza intestazione")
        # L'ultimo blocco aggiunto è evidenziato come selezionato.
        selected = canvas.locator(".o_rs_cv_selected")
        expect(selected.count() == 1, "nessun blocco evidenziato come selezionato")
        outline = selected.evaluate("el => getComputedStyle(el).outlineWidth + ' ' + getComputedStyle(el).outlineStyle")
        expect(outline == "2px solid", f"stile di selezione assente (contorno: {outline})")
        # Clic su un blocco della pagina: lo seleziona e mostra le sue proprietà.
        canvas.locator("[data-rs-type=table]").click()
        page.wait_for_selector(".o_rs_props_title:text-is('Tabella')")
        return f"pagina: {types}"

    def width_logic():
        """Funzioni di column_widths.js, eseguite nel browser dal caricatore di Odoo."""
        res = page.evaluate("""() => {
            const m = odoo.loader.modules.get("@report_studio/js/column_widths");
            const cols = (ws, locked = []) => ws.map((w, i) => ({ width: w, locked: locked.includes(i) }));
            const ws = (cs) => cs.map((c) => c.width);
            const out = {};
            let c = cols([0, 0, 0]); m.ensureWidths(c); out.ensure3 = ws(c);
            m.setWidth(c, c[0], 50); out.set50 = ws(c);
            c[1].locked = true; m.setWidth(c, c[0], 60); out.lockedSet60 = ws(c);
            m.setWidth(c, c[0], 99); out.clamp = ws(c);
            c = cols([100]); m.addColumn(c, {}); out.add2 = ws(c);
            m.addColumn(c, {}); out.add3 = ws(c);
            c = cols([70, 30]); m.addColumn(c, {}); out.addKeepsRatio = ws(c);
            c = cols([50, 25, 25]); m.removeColumn(c, c[2]); out.remove = ws(c);
            c = cols([50, 25, 25], [0]); m.setWidth(c, c[2], 10); out.lockedFirst = ws(c);
            return out;
        }""")
        expect(res["ensure3"] == [34, 33, 33], res)
        expect(res["set50"] == [50, 25, 25], res)
        expect(res["lockedSet60"] == [60, 25, 15], res)
        expect(res["clamp"] == [74, 25, 1], res)
        expect(res["add2"] == [50, 50] and res["add3"] == [34, 33, 33], res)
        expect(res["addKeepsRatio"] == [47, 20, 33], res)
        expect(res["remove"] == [66, 34], res)
        expect(res["lockedFirst"] == [50, 40, 10], res)
        return json.dumps(res)

    def fonts_and_label():
        # Testo: 14 pt grassetto.
        canvas.locator("[data-rs-type=text]", has_text="Totale positivo").click()
        page.wait_for_selector(".o_rs_props_title:text-is('Testo')")
        font = ".o_rs_props .o_rs_font[data-font='Carattere']"
        page.select_option(f"{font} select", "14")
        page.click(f"{font} button[data-style=bold]")
        # Campo: etichetta in corsivo, valore sottolineato.
        canvas.locator("[data-rs-type=field]").first.click()
        page.wait_for_selector(".o_rs_props_title:text-is('Campo')")
        page.fill(".o_rs_props .o_rs_field_label", "Ordine n.")
        page.click(".o_rs_props .o_rs_font[data-font='Carattere etichetta'] button[data-style=italic]")
        page.click(".o_rs_props .o_rs_font[data-font='Carattere valore'] button[data-style=underline]")
        # Tabella: intestazione grassetto, righe 9 pt.
        canvas.locator("[data-rs-type=table]").click()
        page.wait_for_selector(".o_rs_props_title:text-is('Tabella')")
        page.click(".o_rs_props .o_rs_font[data-font='Carattere intestazione'] button[data-style=bold]")
        page.select_option(".o_rs_props .o_rs_font[data-font='Carattere righe'] select", "9")
        wait_canvas()
        style = lambda loc: loc.first.get_attribute("style") or ""
        text_style = style(canvas.locator("p", has_text="Totale positivo"))
        expect("font-size: 14pt" in text_style and "bold" in text_style, f"testo: {text_style!r}")
        label = canvas.locator(".o_rs_label", has_text="Ordine n.")
        expect(label.count() == 1 and "italic" in style(label), f"etichetta: {style(label)!r}")
        value_style = style(canvas.locator("[data-rs-type=field] span[style*=underline]"))
        expect("underline" in value_style, "valore del campo non sottolineato")
        expect("bold" in style(canvas.locator("th")), f"intestazione: {style(canvas.locator('th'))!r}")
        expect("9pt" in style(canvas.locator("[data-rs-type=table] tbody td")), "righe della tabella senza 9 pt")
        # Il pulsante attivo resta evidenziato nel pannello.
        expect(page.locator(".o_rs_props .o_rs_font[data-font='Carattere intestazione'] button[data-style=bold].active").count() == 1,
               "pulsante grassetto non evidenziato")
        return "testo 14pt grassetto, etichetta corsivo, valore sottolineato, tabella grassetto/9pt"

    def column_widths():
        page.click(".o_rs_props button:has-text('+ colonna')")
        page.click(".o_rs_props button:has-text('+ colonna')")
        paths = ["name", "product_uom_qty", "price_unit"]
        for i, path in enumerate(paths):
            set_field(page.locator(".o_rs_props .o_rs_column").nth(i).locator(".o_rs_path_column"), path)
        widths = lambda: [int(v) for v in page.locator(".o_rs_props .o_rs_width_input").evaluate_all("els => els.map(e => e.value)")]
        expect(widths() == [34, 33, 33], f"dopo 3 colonne: {widths()}")
        first = page.locator(".o_rs_props .o_rs_width_input").nth(0)
        first.fill("50")
        first.press("Tab")
        page.wait_for_timeout(300)  # ridisegno del pannello
        expect(widths() == [50, 25, 25], f"dopo 50%: {widths()}")
        page.locator(".o_rs_props .o_rs_width_lock").nth(1).check()
        page.wait_for_timeout(300)
        expect(page.locator(".o_rs_props .o_rs_width_input").nth(1).is_disabled(), "colonna bloccata modificabile")
        first.fill("60")
        first.press("Tab")
        page.wait_for_timeout(300)  # ridisegno del pannello
        expect(widths() == [60, 25, 15], f"con la seconda bloccata: {widths()}")
        total = page.locator(".o_rs_props .o_rs_width_total").inner_text()
        expect("100%" in total, total)
        wait_canvas()
        th = canvas.locator("[data-rs-type=table] th").evaluate_all("els => els.map(e => e.style.width)")
        expect(th == ["60%", "25%", "15%"], f"larghezze nella pagina: {th}")
        # Ogni colonna su una sola riga: tutti i controlli alla stessa altezza.
        tops = page.locator(".o_rs_props .o_rs_column").first.evaluate(
            "row => [...row.children].map(c => Math.round(c.getBoundingClientRect().top + c.offsetHeight / 2))")
        expect(max(tops) - min(tops) <= 4, f"controlli della colonna su più righe: {tops}")
        # Margini della tabella.
        set_number(".o_rs_props .o_rs_margins input[data-side=left]", 6)
        wait_canvas()
        pad = canvas.locator("[data-rs-type=table] > div").first.get_attribute("style") or ""
        expect("6mm" in pad, f"margine della tabella: {pad!r}")
        # Pannello proprietà con scorrimento verticale.
        scroll = page.locator(".o_rs_props").evaluate(
            "el => [getComputedStyle(el).overflowY, el.scrollHeight > el.clientHeight, el.clientHeight <= window.innerHeight]")
        expect(scroll[0] == "auto" and scroll[2], f"scorrimento proprietà: {scroll}")
        if scroll[1]:
            page.locator(".o_rs_props").evaluate("el => el.scrollTop = el.scrollHeight")
            expect(page.locator(".o_rs_props").evaluate("el => el.scrollTop") > 0, "il pannello non scorre")
        return f"34/33/33 -> 50/25/25 -> blocco 2a -> 60/25/15; pagina {th}; riga unica; margine {pad}; scorre {scroll[1]}"

    def move_columns():
        """Avviso "scegli prima la sorgente" e spostamento delle colonne con ▲▼."""
        heads = lambda: [t.strip() for t in canvas.locator("[data-rs-type=table] th").all_inner_texts()]
        th_widths = lambda: canvas.locator("[data-rs-type=table] th").evaluate_all("els => els.map(e => e.style.width)")
        before = heads()
        # La prima colonna scende di una posizione: porta con sé larghezza ed etichetta.
        page.locator(".o_rs_props .o_rs_column").nth(0).locator(".o_rs_col_down").click()
        wait_canvas()
        page.wait_for_timeout(600)
        after = heads()
        expect(after[:2] == [before[1], before[0]] and after[2:] == before[2:], f"ordine: {before} -> {after}")
        expect(th_widths() == ["25%", "60%", "15%"], f"larghezze dopo lo spostamento: {th_widths()}")
        expect(page.locator(".o_rs_props .o_rs_column").nth(0).locator(".o_rs_col_up").is_disabled(),
               "▲ attivo sulla prima colonna")
        expect(page.locator(".o_rs_props .o_rs_column").nth(2).locator(".o_rs_col_down").is_disabled(),
               "▼ attivo sull'ultima colonna")
        page.locator(".o_rs_props .o_rs_column").nth(1).locator(".o_rs_col_up").click()  # rimette a posto
        wait_canvas()
        page.wait_for_timeout(600)
        expect(heads() == before, f"ripristino dell'ordine: {heads()}")
        # Tabella nuova senza sorgente: la colonna chiede prima la sorgente.
        tables = count_in_canvas("table")
        try:
            add_block("table")
            page.wait_for_selector(".o_rs_props .o_rs_source_first", timeout=10000)
            hint = page.locator(".o_rs_props .o_rs_source_first").count()
            placeholder = page.locator(".o_rs_props .o_rs_path_column input").first.get_attribute("placeholder")
            expect(hint == 1 and "sorgente" in (placeholder or ""), f"avviso: {hint}, segnaposto {placeholder!r}")
            set_field(".o_rs_props .o_rs_path_source", "order_line")
            page.wait_for_selector(".o_rs_props .o_rs_source_first", state="detached")
            placeholder2 = page.locator(".o_rs_props .o_rs_path_column input").first.get_attribute("placeholder")
        finally:
            # La tabella di prova non deve restare nella pagina dei passi successivi.
            wait_canvas()
            if count_in_canvas("table") > tables:
                canvas.locator("[data-rs-type=table]").last.click()
                page.wait_for_timeout(300)
                delete_selected()
                wait_canvas()
        return f"{before} -> {after} -> ripristinato; segnaposto {placeholder!r} -> {placeholder2!r}"

    def layout_blocks():
        # Nessuna selezione: clic su una zona della pagina fuori dai blocchi.
        canvas.locator("body").click(position={"x": 3, "y": 3})
        page.wait_for_selector(".o_rs_props :text('Seleziona un blocco')")
        add_block("columns")
        page.select_option(".o_rs_props .o_rs_columns_count", "3")
        page.check(".o_rs_props .o_rs_columns_divider")
        set_number(".o_rs_props .o_rs_margins input[data-side=top]", 5)
        wait_canvas()
        cols = canvas.locator("td[data-rs-type=column]")
        expect(cols.count() == 3, f"colonne nella pagina: {cols.count()}")
        # Testo nella terza colonna, con margine sinistro della colonna.
        cols.nth(2).click()
        page.wait_for_selector(".o_rs_props_title:text-is('Colonna')")
        wait_canvas()
        expect(not canvas.locator(".o_rs_cv_toolbar .o_rs_cv_delete").is_visible(), "una colonna si può eliminare")
        set_number(".o_rs_props .o_rs_margins input[data-side=left]", 4)
        add_block("text")
        page.fill(".o_rs_props textarea", "In colonna")
        # Da 3 a 2 colonne: il testo passa nell'ultima colonna rimasta.
        select_parent()
        page.wait_for_selector(".o_rs_props_title:text-is('Colonna')")
        select_parent()
        page.wait_for_selector(".o_rs_props_title:text-is('Colonne')")
        page.select_option(".o_rs_props .o_rs_columns_count", "2")
        # Dopo il blocco Colonne: separatore, spaziatore, interruzione di pagina.
        add_block("separator")
        page.select_option(".o_rs_props .o_rs_separator_style", "dashed")
        page.select_option(".o_rs_props .o_rs_separator_thickness", "3")
        add_block("spacer")
        set_number(".o_rs_props .o_rs_spacer_height", 15)
        add_block("page_break")
        types = canvas_types()
        tail = types[types.index("columns"):]
        expect(tail == ["columns", "column", "column", "text", "separator", "spacer", "page_break"], f"pagina: {tail}")
        cols = canvas.locator("td[data-rs-type=column]")
        expect(cols.nth(1).locator("text=In colonna").count() == 1, "il testo non è passato nell'ultima colonna")
        expect("border-left: 1px solid" in (cols.nth(1).get_attribute("style") or ""), "riga verticale assente")
        expect("padding: 5mm" in (canvas.locator("[data-rs-type=columns] > div").first.get_attribute("style") or ""),
               "margine del blocco Colonne assente")
        sep = canvas.locator("[data-rs-type=separator] > div").first.get_attribute("style") or ""
        expect("3px dashed" in sep, f"separatore: {sep!r}")
        spacer = canvas.locator("[data-rs-type=spacer] > div").first.get_attribute("style") or ""
        expect("15mm" in spacer, f"spaziatore: {spacer!r}")
        expect(canvas.locator(".page").locator("text=Interruzione di pagina").count() == 1, "interruzione di pagina non visibile")
        return f"pagina: {tail}"

    def alignment():
        """Sezione a destra, testo centrato: il figlio vince, il resto segue la sezione."""
        # Allineamento del blocco (non quello dell'etichetta della sezione).
        align = lambda target: page.click(f".o_rs_props > .o_rs_align button[data-align={target}]")
        computed = lambda loc: loc.first.evaluate("el => getComputedStyle(el).textAlign")
        canvas.locator("[data-rs-type=text]", has_text="Riga 1").click()
        page.wait_for_selector(".o_rs_props_title:text-is('Testo')")
        align("center")
        select_parent()
        page.wait_for_selector(".o_rs_props_title:text-is('Sezione')")
        align("right")
        page.wait_for_selector(".o_rs_props .o_rs_align button.active[data-align=right]", timeout=3000)
        # Tabella centrata, prima colonna a sinistra.
        canvas.locator("[data-rs-type=table]").click()
        page.wait_for_selector(".o_rs_props_title:text-is('Tabella')")
        align("center")
        # Colonne non impostate: simbolo della tabella (centro), attenuato.
        try:
            page.wait_for_selector(".o_rs_props .o_rs_column >> nth=1 >> .o_rs_col_align.o_rs_inherited i.fa-align-center",
                                   timeout=3000)
        except Exception:
            raise AssertionError("colonna senza simbolo della tabella")
        page.locator(".o_rs_props .o_rs_col_align").nth(0).click()
        page.locator(".o_rs_col_align_menu [data-align=left]").click()
        page.wait_for_selector(".o_rs_props .o_rs_col_align[data-align=left] i.fa-align-left", timeout=3000)
        # Prima colonna del blocco Colonne giustificata.
        canvas.locator("td[data-rs-type=column]").first.click()
        page.wait_for_selector(".o_rs_props_title:text-is('Colonna')")
        align("justify")
        wait_canvas()
        text = computed(canvas.locator("p", has_text="Riga 1"))
        field = computed(canvas.locator("[data-rs-type=field]").locator("xpath=.."))
        head = canvas.locator("[data-rs-type=table] th").evaluate_all("els => els.map(e => getComputedStyle(e).textAlign)")
        column = computed(canvas.locator("td[data-rs-type=column]"))
        outside = computed(canvas.locator("[data-rs-type=columns]"))
        expect(text == "center", f"testo: {text}")
        breaks = canvas.locator("p", has_text="Riga 1").locator("br").count()
        expect(breaks == 1, f"a capo del testo non riportato nella pagina: {breaks} <br>")
        expect(field == "right", f"campo nella sezione: {field}")
        expect(head[0] == "left" and set(head[1:]) == {"center"}, f"intestazioni: {head}")
        expect(column == "justify", f"colonna: {column}")
        expect(outside in ("left", "start"), f"fuori dalla sezione: {outside}")
        # Secondo clic sul pulsante attivo: torna a "come il contenitore".
        align("justify")
        page.wait_for_selector(".o_rs_props .o_rs_align :text('come il contenitore')", timeout=3000)
        # Campo con allineamento proprio: vince sulla sezione a destra.
        canvas.locator("[data-rs-type=field]").first.click()
        page.wait_for_selector(".o_rs_props_title:text-is('Campo')")
        align("center")
        wait_canvas()
        own = computed(canvas.locator("div[data-rs-type=field] > div"))
        expect(own == "center", f"campo con allineamento proprio: {own}")
        return f"testo {text}, campo {field} -> {own}, intestazioni {head}, colonna {column}, resto {outside}"

    def save_dialog(comment, new_version=True):
        """Popup del pulsante Salva: nuova versione o bozza, con commento."""
        page.click(f"{topbar} .o_rs_btn_save")
        page.wait_for_selector(".o_rs_save_dialog")
        switch = page.locator(".o_rs_save_dialog .o_rs_save_new_version")
        if switch.is_checked() != new_version:
            switch.click()
        page.fill(".o_rs_save_dialog .o_rs_save_comment", comment)
        page.click(".o_rs_save_confirm")

    def save_version():
        save_dialog("smoke")
        text = notification_text()
        expect("Versione salvata" in text, text)
        page.wait_for_selector(".o_rs_save_dialog", state="detached")
        return text

    def draft():
        """Salvataggio della sola bozza: riaprendo l'editor si riparte da lì; si può scartare."""
        add_block("spacer")
        save_dialog("bozza di prova", new_version=False)
        text = notification_text()
        expect("Bozza salvata" in text, text)
        page.wait_for_selector(f"{topbar} .o_rs_draft_badge")
        spacers = lambda: canvas.locator("[data-rs-type=spacer]").count()
        with_draft = canvas_types().count("spacer")
        # Si torna alla scheda del report e si riapre l'editor, come farebbe l'utente.
        back_to_form()
        open_editor()
        page.wait_for_selector(".o_rs_canvas_frame", timeout=30000)
        wait_canvas()
        expect(page.locator(f"{topbar} .o_rs_draft_badge").count() == 1, "bozza non segnalata alla riapertura")
        expect(spacers() == with_draft, f"la bozza non è stata riaperta: {spacers()} spaziatori")
        # Il commento della bozza resta pronto nel popup Salva.
        page.click(f"{topbar} .o_rs_btn_save")
        page.wait_for_selector(".o_rs_save_dialog")
        prefilled = page.locator(".o_rs_save_dialog .o_rs_save_comment").input_value()
        page.click(".modal-footer button:has-text('Abbandona')")
        page.wait_for_selector(".o_rs_save_dialog", state="detached")
        expect(prefilled == "bozza di prova", f"commento della bozza: {prefilled!r}")
        # Scarta la bozza dal popup Versioni: si torna alla versione attiva.
        page.click(f"{topbar} .o_rs_btn_versions")
        page.wait_for_selector(".o_rs_versions_dialog .o_rs_discard_draft")
        # Con una bozza, attivare una versione chiede conferma (qui si annulla).
        page.locator(".o_rs_versions_dialog .o_rs_version_activate").first.click()
        page.wait_for_selector(".modal-footer button:has-text('Scarta la bozza e continua')")
        page.click(".modal-footer button:has-text('Annulla')")
        page.wait_for_selector(".modal-footer button:has-text('Scarta la bozza e continua')", state="detached")
        page.click(".o_rs_versions_dialog .o_rs_discard_draft")
        page.wait_for_selector(".o_rs_versions_dialog .o_rs_discard_draft", state="detached")
        page.click(".modal-footer button:has-text('Chiudi')")
        page.wait_for_selector(".o_rs_versions_dialog", state="detached")
        wait_canvas()
        expect(page.locator(f"{topbar} .o_rs_draft_badge").count() == 0, "bozza ancora segnalata")
        expect(spacers() == with_draft - 1, f"bozza non scartata: {spacers()} spaziatori")
        return f"bozza salvata, ritrovata riaprendo il report ({with_draft} spaziatori), commento ripreso, scartata"

    def preview_pdf():
        with page.expect_response(lambda r: "/report_studio/preview" in r.url, timeout=90000) as info:
            page.click(f"{topbar} .o_rs_btn_preview")
        resp = info.value
        ctype = resp.headers.get("content-type", "")
        expect(resp.status == 200 and "pdf" in ctype, f"HTTP {resp.status} {ctype}")
        page.wait_for_selector(".o_dialog .o_rs_preview_frame")
        page.click(".o_dialog button:has-text('Chiudi')")
        page.wait_for_selector(".o_dialog", state="detached")
        return f"popup, HTTP {resp.status} {ctype}"

    def invalid_save_shows_server_message():
        add_block("field")
        set_field(".o_rs_props .o_rs_path_field", "campo_che_non_esiste")
        save_dialog("non valida")
        text = notification_text()
        expect("campo_che_non_esiste" in text, f"messaggio generico: {text}")
        # Il popup resta aperto dopo l'errore: lo si chiude e si corregge.
        page.click(".modal-footer button:has-text('Abbandona')")
        page.wait_for_selector(".o_rs_save_dialog", state="detached")
        delete_selected()
        return text

    def open_versions():
        page.click(f"{topbar} .o_rs_btn_versions")
        page.wait_for_selector(".o_rs_versions_dialog .o_rs_version_row")
        return page.locator(".o_rs_versions_dialog .o_rs_version_row")

    def close_versions():
        page.click(".modal-footer button:has-text('Chiudi')")
        page.wait_for_selector(".o_rs_versions_dialog", state="detached")

    def version_row(no):
        return page.locator(f".o_rs_versions_dialog .o_rs_version_row[data-version='{no}']")

    def restore(no):
        """Ripristina la versione no come nuova versione (popup Versioni)."""
        rows = open_versions()
        before = rows.count()
        version_row(no).locator(".o_rs_version_restore").click()
        page.wait_for_function(
            "document.querySelectorAll('.o_rs_versions_dialog .o_rs_version_row').length > %d" % before,
            timeout=15000)
        close_versions()
        return before

    def restore_versions():
        before = restore(1)                    # v1: report vuoto
        empty = canvas_types()
        expect(empty == [], f"dopo il ripristino della v1: {empty}")
        restore(2)                             # v2: i blocchi salvati
        labels = canvas_types()
        expect(len(labels) >= 6, f"dopo il ripristino della v2: {labels}")
        return f"versioni: {before} -> {before + 2}, blocchi ripristinati: {len(labels)}"

    def versions_dialog():
        """Popup Versioni: commenti modificabili, versione attiva spostabile, cancellazione."""
        rows = open_versions()
        count = rows.count()
        newest = int(rows.first.get_attribute("data-version"))
        # Commento della v1 modificato e riletto alla riapertura.
        comment = version_row(1).locator(".o_rs_version_comment")
        comment.fill("prima versione (vuota)")
        comment.press("Tab")
        page.wait_for_timeout(500)
        close_versions()
        open_versions()
        expect(version_row(1).locator(".o_rs_version_comment").input_value() == "prima versione (vuota)",
               "commento non salvato")
        # La versione attiva non si cancella; la v1 diventa attiva senza copie.
        expect(version_row(newest).locator(".o_rs_version_delete").is_disabled(), "versione attiva cancellabile")
        version_row(1).locator(".o_rs_version_activate").click()
        page.wait_for_selector(".o_rs_versions_dialog .o_rs_version_row[data-version='1'] .badge")
        expect(rows.count() == count, "attivare una versione ne ha creata una nuova")
        page.wait_for_timeout(800)
        expect(canvas_types() == [], "la pagina non mostra la versione attivata (v1, vuota)")
        # Torna attiva l'ultima, poi si cancella la penultima.
        version_row(newest).locator(".o_rs_version_activate").click()
        page.wait_for_selector(f".o_rs_versions_dialog .o_rs_version_row[data-version='{newest}'] .badge")
        version_row(newest - 1).locator(".o_rs_version_delete").click()
        page.click(".modal-footer button.btn-primary:has-text('Elimina la versione')")
        page.wait_for_function(
            "document.querySelectorAll('.o_rs_versions_dialog .o_rs_version_row').length < %d" % count,
            timeout=15000)
        remaining = rows.count()
        close_versions()
        wait_canvas()
        expect(len(canvas_types()) >= 6, "la pagina non è tornata all'ultima versione")
        return f"commento salvato, v1 attivata e poi v{newest}, cancellata v{newest - 1}: {count} -> {remaining}"

    def copy_version():
        open_versions()
        row = page.locator(".o_rs_versions_dialog .o_rs_version_row").first
        row.locator(".o_rs_version_copy_name").fill(f"Copia {STAMP}")
        row.locator(".o_rs_version_copy").click()
        page.wait_for_function(
            f"document.querySelector('.o_rs_topbar') && "
            f"document.querySelector('.o_rs_topbar').textContent.includes('Copia {STAMP}')",
            timeout=15000,
        )
        return "aperta la copia"

    def custom_blocks():
        """Blocchi riutilizzabili: salva come blocco, gruppo Contenuto custom, collegamento scelto."""
        expect(page.locator(".o_rs_toolbox .o_rs_group_label", has_text="Contenuto custom").count() == 0,
               "gruppo Contenuto custom presente senza blocchi")
        # Blocco su res.partner creato dal server: si collega al documento con un campo many2one.
        rpc("rs.report", "create_block_from_editor", [f"Partner {STAMP}", "res.partner", {
            "type": "section", "title": {"text": "Destinatario"},
            "children": [{"type": "field", "path": "name"}, {"type": "field", "path": "city"}]}])
        # Salva come blocco: la sezione con "Riga 1".
        canvas.locator("[data-rs-type=text]", has_text="Riga 1").click()
        select_parent()
        page.wait_for_selector(".o_rs_props_title:text-is('Sezione')")
        page.click(f"{topbar} .o_rs_btn_save_block")
        page.wait_for_selector(".o_rs_save_block_dialog")
        page.fill(".o_rs_save_block_dialog .o_rs_block_name", f"Sezione {STAMP}")
        page.click(".o_rs_block_save")
        text = notification_text()
        expect("Blocco salvato" in text, text)
        group = page.locator(".o_rs_toolbox .o_rs_group_label", has_text="Contenuto custom")
        expect(group.count() == 1, "gruppo Contenuto custom assente")
        tools = page.locator(".o_rs_toolbox .o_rs_tool[data-type=custom]").all_inner_texts()
        expect(any(f"Sezione {STAMP}" in t for t in tools) and any(f"Partner {STAMP}" in t for t in tools),
               f"blocchi custom: {tools}")
        # Il gruppo sta tra Contenuto e Impaginazione.
        labels = page.locator(".o_rs_toolbox .o_rs_group_label").all_inner_texts()
        expect([l.strip().lower() for l in labels] == ["contenuto", "contenuto custom", "impaginazione"],
               f"gruppi: {labels}")
        # Inserimento del blocco partner: più collegamenti -> si sceglie quello di consegna.
        canvas.locator("body").click(position={"x": 3, "y": 3})
        page.locator(".o_rs_toolbox .o_rs_tool[data-type=custom]", has_text=f"Partner {STAMP}").click()
        page.wait_for_selector(".o_rs_link_dialog")
        page.click(".o_rs_link_dialog .o_rs_link_choice[data-name=partner_shipping_id]")
        page.wait_for_selector(".o_rs_props_title:text-is('Sezione')")
        # La sezione del contatto entra con il collegamento scelto come sorgente.
        source = page.locator(".o_rs_props .o_rs_path_section input").input_value()
        expect(source == "partner_shipping_id", f"sorgente con collegamento: {source!r}")
        wait_canvas()
        inserted = canvas.locator("[data-rs-type=section]", has_text="Destinatario").last
        inserted.locator("[data-rs-type=field]").first.click()
        page.wait_for_selector(".o_rs_props_title:text-is('Campo')")
        path = page.locator(".o_rs_props .o_rs_path_field input").input_value()
        expect(path == "name", f"campo relativo alla sorgente: {path!r}")
        select_parent()
        delete_selected()
        wait_canvas()
        # Inserimento del blocco dello stesso modello: nessuna domanda, copia della sezione.
        before = canvas.locator("[data-rs-type=section]").count()
        page.locator(".o_rs_toolbox .o_rs_tool[data-type=custom]", has_text=f"Sezione {STAMP}").click()
        page.wait_for_timeout(300)
        expect(page.locator(".o_rs_link_dialog").count() == 0, "domanda di collegamento per lo stesso modello")
        wait_canvas()
        expect(canvas.locator("[data-rs-type=section]").count() > before, "blocco custom non inserito")
        delete_selected()
        return f"gruppo {labels}, sorgente partner_shipping_id, copia della sezione"

    def back_to_list():
        go_list()
        names = list_names()
        expect(f"Copia {STAMP}" in names and f"Smoke {STAMP}" in names, f"elenco: {names}")
        return f"report in elenco: {len(names)}"

    def report_page():
        """Scheda del report: pulsante Editor, schede Note/Versioni/JSON/QWeb, cronologia."""
        page.locator(f"{row} td[name=name]", has_text=f"Smoke {STAMP}").first.click()
        page.wait_for_selector(".o_form_view .o_rs_open_editor")
        tabs = [t.strip() for t in page.locator(".o_form_view .o_notebook .nav-link").all_inner_texts()]
        expect(tabs == ["Note", "Versioni", "JSON", "QWeb / XML"], f"schede: {tabs}")
        expect(page.locator(".o_form_view .ribbon").count() == 0, "nastro Archiviato su un report attivo")
        # Cronologia: creazione e versioni.
        page.wait_for_selector(".o-mail-Chatter .o-mail-Message")
        chatter = " ".join(page.locator(".o-mail-Chatter .o-mail-Message").all_inner_texts())
        expect("Nuova versione" in chatter, f"cronologia: {chatter[:300]!r}")
        # Nota sul documento, salvata.
        page.locator(".o_form_view .o_notebook .nav-link", has_text="Note").click()
        page.locator(".o_form_view .o_field_widget[name=note] .odoo-editor-editable").click()
        page.keyboard.type("Nota di prova")
        page.click(".o_form_button_save")
        page.wait_for_timeout(800)
        # Versioni: elenco nella scheda.
        page.locator(".o_form_view .o_notebook .nav-link", has_text="Versioni").click()
        versions = page.locator(".o_form_view .o_field_widget[name=version_ids] .o_data_row").count()
        expect(versions >= 3, f"versioni nella scheda: {versions}")
        # JSON e QWeb / XML formattati.
        page.locator(".o_form_view .o_notebook .nav-link", has_text="JSON").click()
        page.wait_for_selector(".o_form_view .o_field_widget[name=definition_json] .ace_content")
        json_text = page.locator(".o_form_view .o_field_widget[name=definition_json] .ace_content").inner_text()
        page.locator(".o_form_view .o_notebook .nav-link", has_text="QWeb").click()
        page.wait_for_selector(".o_form_view .o_field_widget[name=qweb_xml] .ace_content")
        xml_text = page.locator(".o_form_view .o_field_widget[name=qweb_xml] .ace_content").inner_text()
        expect('"children"' in json_text and "t-name" in xml_text, f"JSON/QWeb: {json_text[:80]!r} {xml_text[:80]!r}")
        # Editor dalla scheda e ritorno.
        open_editor()
        back_to_form()
        page.locator(".o_breadcrumb a", has_text="Saved Layouts").first.click()
        page.wait_for_selector(row)
        page.wait_for_timeout(800)
        return f"schede {tabs}, {versions} versioni, cronologia ok, nota salvata"

    def blocks_page():
        """Blocchi riutilizzabili: scheda come i report (senza stampa), Nuovo, Editor, disattivazione."""
        page.locator(".o_main_navbar a, .o_main_navbar button", has_text="Blocchi riutilizzabili").first.click()
        page.wait_for_selector(f"{row}:has-text('Sezione {STAMP}')")
        names = list_names()
        expect(f"Partner {STAMP}" in names and not any(n.startswith("Smoke ") for n in names),
               f"elenco blocchi: {names}")
        # Scheda del blocco: niente stampa e lingua, schede tutte.
        page.locator(f"{row} td[name=name]", has_text=f"Sezione {STAMP}").first.click()
        page.wait_for_selector(".o_form_view .o_rs_open_editor")
        groups = page.locator(".o_form_view .o_inner_group").all_inner_texts()
        expect(not any("STAMPA" in g.upper() or "LINGUA" in g.upper() for g in groups), f"gruppi: {groups}")
        expect(page.locator(".o_form_view .o_rs_add_print_menu").count() == 0, "menu Stampa su un blocco")
        tabs = [t.strip() for t in page.locator(".o_form_view .o_notebook .nav-link").all_inner_texts()]
        expect(tabs == ["Note", "Versioni", "JSON", "QWeb / XML"], f"schede: {tabs}")
        # Editor del blocco: nuova versione salvata.
        open_editor()
        wait_canvas()
        expect(canvas_types().count("section") >= 1, f"contenuto del blocco: {canvas_types()}")
        back_to_form()
        page.locator(".o_breadcrumb a", has_text="Blocchi riutilizzabili").first.click()
        page.wait_for_selector(row)
        page.wait_for_timeout(800)
        # Nuovo blocco dalla lista.
        page.click(".o_control_panel .o_list_button_add")
        page.wait_for_selector(".o_form_view .o_field_widget[name=setup_model_id]")
        page.fill(".o_form_view .o_field_widget[name=name] input", f"Nuovo blocco {STAMP}")
        expect(form_many2one("setup_model_id", "Contatto"), "modello del blocco non scelto")
        open_editor()
        add_block("text")
        save_dialog(new_version=True, comment="primo contenuto")
        back_to_form()
        versions = page.locator(".o_form_view .o_notebook .nav-link", has_text="Versioni")
        versions.click()
        count = page.locator(".o_form_view .o_field_widget[name=version_ids] .o_data_row").count()
        expect(count == 2, f"versioni del nuovo blocco: {count}")
        page.locator(".o_breadcrumb a", has_text="Blocchi riutilizzabili").first.click()
        page.wait_for_selector(row)
        page.wait_for_timeout(800)
        # Disattivato: non è più proposto nell'editor dei report.
        toggle = page.locator(row, has_text=f"Partner {STAMP}").first.locator("td[name=enabled] .o_boolean_toggle input")
        toggle.click()
        page.wait_for_timeout(1200)
        page.locator(".o_main_navbar a, .o_main_navbar button", has_text="Saved Layouts").first.click()
        page.wait_for_selector(row)
        page.wait_for_timeout(800)
        open_from_list(f"Smoke {STAMP}")
        wait_canvas()
        tools = page.locator(".o_rs_toolbox .o_rs_tool[data-type=custom]").all_inner_texts()
        expect(any(f"Sezione {STAMP}" in t for t in tools) and not any(f"Partner {STAMP}" in t for t in tools),
               f"blocchi proposti: {tools}")
        go_list()
        return f"blocchi in elenco, scheda senza stampa, nuovo blocco con {count} versioni, disattivato non proposto"

    def templates_flow():
        """Template: salva come template, inserisci dal pulsante, bloccato nel report, modificato dal menu Template."""
        open_from_list(f"Smoke {STAMP}")
        wait_canvas()
        page.click(f"{topbar} .o_rs_btn_save_template")
        page.fill(".o_rs_save_template_dialog .o_rs_template_name", f"Tpl {STAMP}")
        page.click(".o_rs_template_save")
        text = notification_text()
        expect("Template salvato" in text, text)
        # Inserimento dal pulsante Template (mai dalla colonna Blocchi).
        tools = page.locator(".o_rs_toolbox .o_rs_tool").all_inner_texts()
        expect(not any(f"Tpl {STAMP}" in t for t in tools), "template nella colonna Blocchi")
        before = canvas_types().count("template")
        page.click(f"{topbar} .o_rs_btn_template")
        page.locator(".o_rs_template_dialog .o_rs_template_choice", has_text=f"Tpl {STAMP}").click()
        page.wait_for_selector(".o_rs_template_props")
        wait_canvas()
        ref = canvas.locator("[data-rs-type=template]").last
        page.wait_for_function(
            "() => document.querySelector('.o_rs_canvas_frame').contentDocument"
            ".querySelectorAll('[data-rs-type=template]').length > %d" % before, timeout=15000)
        expect(ref.locator("[data-rs-path]").count() == 0, "blocchi del template selezionabili nel report")
        expect(page.locator(f"{topbar} .o_rs_btn_save_block").is_disabled(), "Salva come blocco attivo su un template")
        path = ref.get_attribute("data-rs-path")
        expect("." not in path, f"template non a livello pagina: {path}")
        save_dialog(comment="con template", new_version=True)
        # Modifica dal menu Template: nuova versione con un testo nuovo.
        go_list()
        page.locator(".o_main_navbar a, .o_main_navbar button", has_text="Template").first.click()
        page.wait_for_selector(f"{row}:has-text('Tpl {STAMP}')")
        page.locator(f"{row} td[name=name]", has_text=f"Tpl {STAMP}").first.click()
        page.wait_for_selector(".o_form_view .o_rs_open_editor")
        expect(page.locator(".o_form_view .o_rs_add_print_menu").count() == 0, "menu Stampa su un template")
        open_editor()
        wait_canvas()
        expect(page.locator(f"{topbar} .o_rs_btn_template").count() == 0, "pulsante Template nell'editor di un template")
        canvas.locator("body").click(position={"x": 3, "y": 3})
        add_block("text")
        page.fill(".o_rs_props textarea", f"Aggiornato {STAMP}")
        save_dialog(comment="testo nuovo", new_version=True)
        back_to_form()
        page.locator(".o_breadcrumb a", has_text="Template").first.click()
        page.wait_for_selector(row)
        page.wait_for_timeout(800)
        # Il report mostra subito la nuova versione del template, senza modifiche.
        page.locator(".o_main_navbar a, .o_main_navbar button", has_text="Saved Layouts").first.click()
        page.wait_for_selector(row)
        page.wait_for_timeout(800)
        open_from_list(f"Smoke {STAMP}")
        wait_canvas()
        live = canvas.locator("[data-rs-type=template]", has_text=f"Aggiornato {STAMP}").count()
        expect(live >= 1, "il report non mostra la nuova versione del template")
        go_list()
        return f"template salvato, inserito a livello pagina ({path}), bloccato, aggiornato dal menu Template"

    def layout_flow():
        """Struttura documento: zone, campi del gruppo Struttura documento, forma con colore azienda, Configura struttura."""
        open_structures_menu(page, "Strutture documento")
        page.wait_for_selector(".o_control_panel .o_list_button_add")
        page.click(".o_control_panel .o_list_button_add")
        page.wait_for_selector(".o_form_view .o_field_widget[name=name] input")
        expect(page.locator(".o_form_view .o_field_widget[name=setup_model_id]").count() == 0,
               "scelta del modello in una struttura")
        page.fill(".o_form_view .o_field_widget[name=name] input", f"Struttura {STAMP}")
        open_editor()
        wait_canvas()
        types = canvas_types()
        expect(types.count("zone") == 4 and types.count("doc_content") == 1, f"zone: {types}")
        # Campo: il gruppo "Struttura documento" compare per primo.
        canvas.locator("[data-rs-type=zone]").first.click()
        add_block("field")
        box = page.locator(".o_rs_props .o_rs_path_field input")
        box.click()
        page.wait_for_selector(".o_rs_fs_group")
        groups = [t.strip() for t in page.locator(".o_rs_fs_group").all_inner_texts()]
        featured = page.locator(".o_rs_fs_featured").all_inner_texts()
        expect(groups and groups[0] == "Struttura documento" and any("(logo)" in f for f in featured),
               f"gruppi {groups}, campi {featured[:4]}")
        page.locator(".o_rs_fs_featured", has_text="(vat)").click()
        # Forma: onda con il colore primario dell'azienda.
        canvas.locator("[data-rs-type=zone]").first.click()
        add_block("shape")
        page.wait_for_selector(".o_rs_props .o_rs_shape_type")
        expect(page.locator(".o_rs_props .o_rs_color_primary.btn-primary").count() == 1, "colore primario non scelto")
        wait_canvas()
        expect(canvas.locator("[data-rs-type=shape] svg path").count() >= 1, "onda non disegnata")
        save_dialog(comment="struttura di prova", new_version=True)
        back_to_form()
        expect(page.locator(".o_form_view .o_rs_configure_layout").count() == 1, "pulsante Configura struttura assente")
        page.click(".o_form_view .o_rs_configure_layout")
        page.wait_for_selector(".modal .o_field_widget[name=report_layout_id]")
        names = page.locator(".modal .o_field_widget[name=report_layout_id]").inner_text()
        expect(f"Struttura {STAMP}" in names, f"strutture proposte: {names!r}")
        page.locator(".modal .o_selection_badge", has_text=f"Struttura {STAMP}").click()
        page.wait_for_selector(f".modal .o_selection_badge.active:has-text('Struttura {STAMP}')")
        page.wait_for_timeout(1500)
        page.locator(".modal .btn-close").first.click()
        page.wait_for_timeout(800)
        page.locator(".o_main_navbar a, .o_main_navbar button", has_text="Saved Layouts").first.click()
        page.wait_for_selector(row)
        page.wait_for_timeout(800)
        return f"zone {types.count('zone')}, gruppo {groups[0]!r}, onda col primario, proposta in Configura struttura"

    def export_import():
        """Azioni > Esporta report: popup col formato (XML / JSON); il JSON si reimporta con Importa."""
        import os
        import tempfile
        def export(fmt):
            # Dopo un download Odoo ricarica l'elenco: si riseleziona la riga ogni volta.
            select_row(f"Smoke {STAMP}")
            page.locator(".o_control_panel .o_cp_action_menus button").first.click()
            page.locator(".o-dropdown--menu .o-dropdown-item, .o-dropdown--menu .dropdown-item",
                         has_text="Esporta report").first.click()
            page.wait_for_selector(".modal .o_rs_export_confirm")
            page.locator(f".modal .o_field_widget[name=export_format] input[data-value={fmt}]").check()
            with page.expect_download(timeout=30000) as info:
                page.click(".modal .o_rs_export_confirm")
            download = info.value
            path = download.path()
            with open(path, encoding="utf-8") as fh:
                content = fh.read()
            if page.locator(".modal").count():
                page.keyboard.press("Escape")
            return download.suggested_filename, content

        xml_name, xml = export("xml")
        expect(xml_name.endswith(".xml") and "<odoo>" in xml and "<template id=\"report_smoke_" in xml
               and 'model="ir.actions.report"' in xml and "custom_reports.report_smoke_" in xml,
               f"XML esportato ({xml_name}): {xml[:200]!r}")
        json_name, content = export("json")
        data = json.loads(content)
        expect(json_name.endswith(".report_studio.json") and data["format"] == "report_studio"
               and data["reports"][0]["name"] == f"Smoke {STAMP}", f"JSON esportato: {json_name}")
        box = page.locator(row, has_text=f"Smoke {STAMP}").first.locator(".o_list_record_selector input")
        if box.is_checked():
            box.uncheck()
        # Importa: si crea un nuovo report col nome "(importato)".
        path = os.path.join(tempfile.mkdtemp(), json_name)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(content)
        page.set_input_files(".o_rs_import_input", path)
        text = notification_text()
        expect("Report importati: 1" in text, text)
        page.wait_for_timeout(800)
        imported = f"Smoke {STAMP} (importato)"
        expect(imported in list_names(), f"report importato non in elenco: {list_names()[:5]}")
        return f"{xml_name} ({len(xml)} caratteri), {json_name}; importato {imported!r}"

    def new_from_studio_report():
        click_new()
        page.fill(".o_form_view .o_field_widget[name=name] input", f"Da studio {STAMP}")
        expect(form_many2one("source_report_id", f"Smoke {STAMP}"), "report Studio non proposto come partenza")
        open_editor()
        page.wait_for_function(
            f"document.querySelector('.o_rs_topbar') && "
            f"document.querySelector('.o_rs_topbar').textContent.includes('Da studio {STAMP}')",
            timeout=20000,
        )
        labels = canvas_types()
        expect(len(labels) >= 6, f"blocchi copiati: {labels}")
        return f"blocchi copiati: {len(labels)}"

    def new_from_odoo_document():
        go_list()
        click_new()
        page.fill(".o_form_view .o_field_widget[name=name] input", f"Da Odoo {STAMP}")
        label = form_many2one("source_action_id", "Fattura PROFORMA") or form_many2one("source_action_id", "Ordine")
        if not label:
            # Solo chi può modificare il QWeb libero vede i documenti Odoo.
            page.click(".o_form_button_cancel")
            return SKIPPED
        open_editor()
        page.wait_for_selector(f"{topbar} .badge:has-text('QWeb libero')", timeout=20000)
        expect("t-name" in page.locator("textarea.font-monospace").input_value(), "template QWeb vuoto")
        return f"copiato: {label}"

    def preview_qweb():
        return preview_pdf()

    def open_from_list(name):
        page.locator(f"{row} td[name=name]", has_text=name).first.click()
        page.wait_for_selector(".o_form_view")
        open_editor()

    def toggle_cell(name):
        return page.locator(row, has_text=name).first.locator("td[name=enabled] input")

    def select_row(name):
        """Seleziona la riga; riprova se un ricaricamento dell'elenco l'ha deselezionata."""
        for _attempt in range(3):
            page.wait_for_timeout(500)
            page.locator(row, has_text=name).first.locator(".o_list_record_selector input").check()
            try:
                page.wait_for_selector(".o_control_panel .o_cp_action_menus button:has-text('Azioni')", timeout=3000)
                return
            except Exception:
                continue
        raise AssertionError(f"riga {name!r} non selezionabile")

    def list_action(name, label):
        """Seleziona la riga e usa il menu Azioni dell'elenco (Archivia / Annulla archiviazione)."""
        select_row(name)
        page.locator(".o_control_panel .o_cp_action_menus button").first.click()
        page.locator(".o-dropdown--menu .o-dropdown-item, .o-dropdown--menu .dropdown-item", has_text=label).first.click()
        page.wait_for_timeout(400)
        confirm = page.locator(".modal-footer button.btn-primary")
        if confirm.count():
            confirm.first.click()
        page.wait_for_timeout(1000)

    def choose_filter(label):
        page.click(".o_searchview_dropdown_toggler")
        page.locator(".o_filter_menu .o-dropdown-item", has_text=label).first.click()
        page.keyboard.press("Escape")
        page.wait_for_timeout(1000)

    def archive():
        """Attivo/non attivo dall'editor; poi archiviazione dal menu Azioni dell'elenco."""
        toggle = page.locator(f"{topbar} #o_rs_active")
        expect(toggle.is_checked(), "il report aperto risulta già non attivo")
        toggle.click()
        text = notification_text()
        expect("Report disattivato" in text, text)
        go_list()
        # Non attivo: resta in elenco (nessun filtro), con Attivo spento.
        expect(archived["name"] in list_names(), "il report non attivo è sparito dall'elenco")
        expect(not toggle_cell(archived["name"]).is_checked(), "Attivo ancora acceso")
        toggle_cell(archived["name"]).click()                 # di nuovo attivo dall'elenco
        page.wait_for_timeout(1000)
        expect(toggle_cell(archived["name"]).is_checked(), "riattivazione dall'elenco non riuscita")
        # Archiviazione: sparisce dall'elenco senza filtri.
        list_action(archived["name"], "Archivia")
        expect(archived["name"] not in list_names(), "archiviato ancora visibile senza filtri")
        return "disattivato dall'editor, riattivato dall'elenco, archiviato dal menu Azioni"

    def filter_archived():
        """Archiviati: compare solo con quel filtro, senza Attivo e non riattivabile."""
        choose_filter("Non attivi")
        expect(archived["name"] not in list_names(), "archiviato visibile con il filtro Non attivi")
        page.locator(".o_searchview .o_facet_remove").last.click()
        page.wait_for_timeout(800)
        choose_filter("Archiviati")
        names = list_names()
        expect(archived["name"] in names, f"filtro Archiviati: {names}")
        cell = toggle_cell(archived["name"])
        expect(not cell.is_checked() and cell.is_disabled(), "un archiviato è attivo o riattivabile")
        # Scheda di un archiviato: nastro rosso e nessuna modifica possibile.
        page.locator(f"{row} td[name=name]", has_text=archived["name"]).first.click()
        page.wait_for_selector(".o_form_view .ribbon")
        ribbon = page.locator(".o_form_view .ribbon").inner_text().strip()
        editable = page.locator(".o_form_view .o_field_widget[name=name] input").count()
        expect("ARCHIVIATO" in ribbon.upper() and editable == 0, f"nastro {ribbon!r}, nome modificabile: {editable}")
        page.locator(".o_breadcrumb a", has_text="Saved Layouts").first.click()
        page.wait_for_selector(row)
        page.wait_for_timeout(800)
        return f"archiviati: {len(names)}; non attivo e interruttore bloccato; scheda con nastro {ribbon!r}"

    def reactivate_toggle():
        """Annulla archiviazione: torna in elenco, non attivo; poi lo si riattiva."""
        list_action(archived["name"], "Annulla archiviazione")
        page.locator(".o_searchview .o_facet_remove").last.click()
        page.wait_for_timeout(1000)
        expect(archived["name"] in list_names(), "ripristinato ma non in elenco")
        cell = toggle_cell(archived["name"])
        expect(not cell.is_checked() and not cell.is_disabled(), "dopo il ripristino: atteso non attivo e riattivabile")
        cell.click()
        page.wait_for_timeout(1000)
        expect(toggle_cell(archived["name"]).is_checked(), "toggle Attivo non riattiva")
        return "ripristinato dall'archivio (non attivo), poi riattivato"

    def rpc(model, method, rpc_args, kwargs=None):
        res = page.evaluate("""async (p) => (await (await fetch('/web/dataset/call_kw', {method: 'POST',
            headers: {'Content-Type': 'application/json'}, body: JSON.stringify(p)})).json())""",
            {"jsonrpc": "2.0", "params": {"model": model, "method": method, "args": rpc_args,
                                          "kwargs": kwargs or {}}})
        if "error" in res:
            raise RuntimeError(res["error"].get("data", {}).get("message", res["error"]))
        return res["result"]

    # Per la prova delle traduzioni servono due lingue attive: se l'italiano non
    # è attivo lo attiva (senza caricare le traduzioni di Odoo) e alla fine lo
    # disattiva. La prova traduce in una lingua diversa dalla principale.
    lang_state = {"activated": []}

    def ensure_second_lang():
        ids = rpc("res.lang", "search", [[["code", "=", "it_IT"]]], {"context": {"active_test": False}})
        active = rpc("res.lang", "read", [ids, ["active"]])[0]["active"]
        if not active:
            rpc("res.lang", "write", [ids, {"active": True}])
            lang_state["activated"] = ids
        return "italiano attivato per la prova" if not active else "italiano già attivo"

    def field_suggestions():
        """Campo in stile Odoo: 4 suggerimenti + "Cerca ancora...", popup con ricerca e relazioni."""
        canvas.locator("[data-rs-type=field]").first.click()
        page.wait_for_selector(".o_rs_props_title:text-is('Campo')")
        inp = page.locator(".o_rs_props .o_rs_path_field input.o-autocomplete--input")
        inp.fill("")
        inp.type("p", delay=30)
        page.wait_for_selector(".o-autocomplete--dropdown-menu li")
        items = page.locator(".o-autocomplete--dropdown-menu li").all_inner_texts()
        expect(len(items) == 5 and "Cerca ancora" in items[-1], f"suggerimenti: {items}")
        page.locator(".o-autocomplete--dropdown-menu li", has_text="Cerca ancora").click()
        page.wait_for_selector(".o_rs_field_search")
        rows = page.locator(".o_rs_field_search .o_rs_field_row").count()
        page.fill(".o_rs_field_search_input", "cliente")
        page.wait_for_timeout(300)
        filtered = page.locator(".o_rs_field_search .o_rs_field_row").count()
        expect(0 < filtered < rows, f"ricerca: {rows} -> {filtered}")
        # Dentro la relazione partner_id, poi il campo "name".
        page.locator(".o_rs_field_search .o_rs_field_row[data-name=partner_id] .o_rs_field_open").click()
        page.wait_for_selector(".o_rs_field_search .o_rs_field_path li:nth-child(2)")
        page.fill(".o_rs_field_search_input", "")
        page.locator(".o_rs_field_search .o_rs_field_row[data-name=name]").click()
        page.wait_for_selector(".o_rs_field_search", state="detached")
        value = inp.input_value()
        expect(value == "partner_id.name", f"percorso scelto: {value!r}")
        # Nessuna creazione: niente "Crea" nel menu.
        inp.fill("zzz_nessuno")
        page.wait_for_timeout(500)
        texts = " ".join(page.locator(".o-autocomplete--dropdown-menu li").all_inner_texts())
        expect("Crea" not in texts and "Create" not in texts, f"opzione di creazione: {texts}")
        inp.fill("name")
        inp.press("Tab")
        return f"5 voci, popup {rows} -> {filtered} campi, scelto {value}"

    def table_style():
        """Popup Stile tabella: intestazione, righe alterne, bordi, sfondo e bordi di colonna."""
        canvas.locator("[data-rs-type=table]").click()
        page.wait_for_selector(".o_rs_props_title:text-is('Tabella')")
        page.click(".o_rs_props .o_rs_table_style_btn")
        page.wait_for_selector(".o_rs_table_style")
        dlg = ".o_rs_table_style"
        set_color = lambda sel, color: page.locator(sel).evaluate(
            "(el, c) => { el.value = c; el.dispatchEvent(new Event('input', {bubbles: true})); }", color)
        set_color(f"{dlg} .col-md-6 >> nth=0 >> .o_rs_color[data-key=background] input[type=color]", "#000080")
        set_color(f"{dlg} .col-md-6 >> nth=0 >> .o_rs_color[data-key=color] input[type=color]", "#ffffff")
        set_color(f"{dlg} .col-md-6 >> nth=1 >> .o_rs_color[data-key=alt_background] input[type=color]", "#eeeeee")
        page.fill(f"{dlg} .o_rs_rows_height", "7")
        page.locator(f"{dlg} .o_rs_rows_height").press("Tab")
        page.select_option(f"{dlg} .o_rs_rows_valign", "middle")
        page.click(f"{dlg} .o_rs_preset[data-preset=horizontal]")
        page.select_option(f"{dlg} .o_rs_table_border_width", "2")
        set_color(f"{dlg} .o_rs_style_column >> nth=1 >> input[type=color]", "#ffff00")
        page.check(f"{dlg} .o_rs_style_column >> nth=0 >> .o_rs_col_border_right")
        page.click(".o_rs_style_apply")
        page.wait_for_selector(dlg, state="detached")
        wait_canvas()
        page.wait_for_timeout(600)
        th = canvas.locator("[data-rs-type=table] th").first.evaluate(
            "el => [getComputedStyle(el).backgroundColor, getComputedStyle(el).color, getComputedStyle(el).borderTopWidth]")
        expect(th[0] == "rgb(0, 0, 128)" and th[1] == "rgb(255, 255, 255)" and th[2] == "2px", f"intestazione: {th}")
        cells = canvas.locator("[data-rs-type=table] tbody tr").evaluate_all(
            "trs => trs.slice(0, 2).map(tr => [...tr.cells].map(td => getComputedStyle(td).backgroundColor))")
        expect(len(cells) == 2, f"righe: {cells}")
        expect(cells[1][0] == "rgb(238, 238, 238)", f"riga alterna: {cells}")
        expect(all(row[1] == "rgb(255, 255, 0)" for row in cells), f"colonna gialla (vince sulla riga): {cells}")
        right = canvas.locator("[data-rs-type=table] tbody td").first.evaluate("el => getComputedStyle(el).borderRightStyle")
        height = canvas.locator("[data-rs-type=table] tbody td").first.evaluate("el => el.getBoundingClientRect().height")
        expect(right == "solid" and height > 20, f"bordo destro {right}, altezza {height}")
        return f"intestazione {th}, righe {cells}, altezza {height:.0f}px"

    def drag_and_drop():
        """Barra del blocco selezionato (nome · etichetta, ↑↓, cestino) e trascinamento."""
        total = "[data-rs-type=text]"
        canvas.locator(total, has_text="Totale positivo").click()
        wait_canvas()
        caption = canvas.locator(".o_rs_cv_toolbar .o_rs_cv_caption").inner_text()
        expect(not canvas.locator(".o_rs_cv_toolbar .o_rs_cv_parent").is_disabled(), "contenitore non selezionabile")
        expect(caption.startswith("Testo") and "Totale positivo" in caption, f"barra: {caption!r}")
        path = lambda: canvas.locator(total, has_text="Totale positivo").get_attribute("data-rs-path")
        inside_if = path()
        # Fuori dalla condizione, prima di tutto il resto della pagina.
        drag_in_canvas("[data-rs-path='0']", "before")
        expect(path() == "0", f"dopo il trascinamento in cima: {path()}")
        expect(canvas.locator(".o_rs_cv_toolbar .o_rs_cv_parent").is_disabled(),
               "Seleziona il contenitore attivo su un blocco senza contenitore")
        # Freccia giù: diventa il secondo blocco della pagina.
        canvas.locator(".o_rs_cv_toolbar .o_rs_cv_down").click()
        wait_canvas()
        expect(path() == "1", f"dopo la freccia giù: {path()}")
        # Di nuovo dentro la condizione (al centro del blocco Condizione).
        drag_in_canvas("[data-rs-type=if]", "inside")
        expect(path() == inside_if, f"di nuovo nella condizione: {path()} invece di {inside_if}")
        # Blocco nuovo trascinato dalla colonna Blocchi dopo il primo blocco della pagina.
        drag_in_canvas("[data-rs-path='0']", "after", toolbox_type="spacer")
        new_type = canvas.locator("[data-rs-path='1']").get_attribute("data-rs-type")
        expect(new_type == "spacer", f"blocco nuovo in posizione 1: {new_type}")
        delete_selected()
        wait_canvas()
        expect(canvas.locator("[data-rs-path='1']").get_attribute("data-rs-type") != "spacer", "spaziatore non eliminato")
        # Al passaggio del mouse su un altro blocco compare solo il nome.
        canvas.locator("[data-rs-type=table]").hover()
        page.wait_for_timeout(200)
        hover = canvas.locator(".o_rs_cv_hover").inner_text()
        expect(hover.startswith("Tabella"), f"nome al passaggio: {hover!r}")
        return f"barra {caption!r}; trascinato in cima, ↓, rientrato in {inside_if}; spaziatore dalla colonna Blocchi"

    def section_label_borders():
        """Sezione: etichetta con sfondo, bordi come nei fogli di calcolo, classi dal menu."""
        canvas.locator("[data-rs-type=text]", has_text="Riga 1").click()
        select_parent()
        page.wait_for_selector(".o_rs_props .o_rs_section_title_text")
        page.fill(".o_rs_props .o_rs_section_title_text", "Dati ordine")
        page.click(".o_rs_props .o_rs_border_all")
        page.select_option(".o_rs_props .o_rs_border_style", "double")
        page.select_option(".o_rs_props .o_rs_border_width", "3")
        page.select_option(".o_rs_props .o_rs_css_add", "o_rs_keep_together")
        page.wait_for_selector(".o_rs_props .o_rs_css_chip[data-class=o_rs_keep_together]", timeout=3000)
        chips = page.locator(".o_rs_props .o_rs_css_chip").all_inner_texts()
        expect(any("pagine" in c or "pages" in c for c in chips), f"classe dal menu: {chips}")
        wait_canvas()
        page.wait_for_timeout(600)
        title = canvas.locator(".o_rs_section_title", has_text="Dati ordine")
        expect(title.count() == 1, "etichetta della sezione assente nella pagina")
        bg = title.evaluate("el => getComputedStyle(el).backgroundColor")
        expect(bg not in ("rgba(0, 0, 0, 0)", "transparent"), f"sfondo dell'etichetta: {bg}")
        section = canvas.locator("[data-rs-type=section] > div").first
        css = section.evaluate("el => [getComputedStyle(el).borderTopStyle, getComputedStyle(el).borderTopWidth,"
                               " el.className]")
        expect(css[0] == "double" and css[1] == "3px" and "o_rs_keep_together" in css[2], f"bordo/classe: {css}")
        # Il testo libero mostra le classi scelte dal menu.
        free = page.locator(".o_rs_props .o_rs_css_text").input_value()
        expect("o_rs_keep_together" in free, f"campo classi: {free!r}")
        return f"etichetta con sfondo {bg}, bordo {css[0]} {css[1]}, classi {css[2]!r}"

    def section_source_and_layout():
        """Sezione con sorgente (partner_id), campi del documento, larghezza, altezza, piè di pagina."""
        canvas.locator("body").click(position={"x": 3, "y": 3})
        page.wait_for_selector(".o_rs_props :text('Seleziona un blocco')")
        add_block("section")
        set_field(".o_rs_props .o_rs_path_section", "partner_id")
        page.wait_for_selector(".o_rs_props :text('I blocchi interni usano i campi di res.partner')")
        add_block("field")                     # dentro la sezione: campi del contatto
        inp = page.locator(".o_rs_props .o_rs_path_field input.o-autocomplete--input")
        inp.fill("")
        inp.type("stre", delay=30)
        page.wait_for_selector(".o-autocomplete--dropdown-menu li")
        items = page.locator(".o-autocomplete--dropdown-menu li").all_inner_texts()
        expect(any("(street)" in i for i in items), f"suggerimenti dal contatto: {items}")
        inp.fill("name")
        inp.press("Tab")
        wait_canvas()
        customer = canvas.locator("[data-rs-type=section]").last.inner_text()
        # Usa i campi del documento: lo stesso campo "name" diventa il numero d'ordine.
        page.check(".o_rs_props .o_rs_use_document")
        wait_canvas()
        document = canvas.locator("[data-rs-type=section]").last.inner_text()
        expect(customer != document and "S0" in document, f"cliente {customer!r} / documento {document!r}")
        # Larghezza 50% a destra, altezza 30 mm, a piè di ogni pagina.
        select_parent()
        page.wait_for_selector(".o_rs_props .o_rs_section_width_mode")
        page.select_option(".o_rs_props .o_rs_section_width_mode", "percent")
        set_number(".o_rs_props .o_rs_section_width_value", 50)
        page.click(".o_rs_props .o_rs_section_halign[data-halign=right]")
        set_number(".o_rs_props .o_rs_section_height", 30)
        # I pulsanti di allineamento verticale compaiono con l'altezza.
        page.wait_for_selector(".o_rs_props .o_rs_valign[data-key=valign] .o_rs_valign_btn[data-valign=middle]")
        page.click(".o_rs_props .o_rs_valign[data-key=valign] .o_rs_valign_btn[data-valign=middle]")
        page.select_option(".o_rs_props .o_rs_section_position", "footer")
        wait_canvas()
        box = canvas.locator("[data-rs-type=section]").last.locator(".o_rs_page_footer").evaluate(
            "el => { const r = el.getBoundingClientRect(); const p = document.querySelector('.page').getBoundingClientRect();"
            " return [Math.round(r.width / p.width * 100), Math.round(r.right - p.right), Math.round(r.height)]; }")
        expect(48 <= box[0] <= 52 and abs(box[1]) <= 2 and box[2] >= 100, f"larghezza %, distanza dal margine destro, altezza px: {box}")
        marker = canvas.locator(".o_rs_cv_repeat").last.inner_text()
        expect("piè di ogni pagina" in marker, f"segno di sezione ripetuta: {marker!r}")
        # PDF vero con la sezione ripetuta.
        with page.expect_response(lambda r: "/report_studio/preview" in r.url, timeout=90000) as info:
            page.click(f"{topbar} .o_rs_btn_preview")
        resp = info.value
        ok_pdf = resp.status == 200 and "pdf" in resp.headers.get("content-type", "")
        page.click(".o_dialog button:has-text('Chiudi')")
        page.wait_for_selector(".o_dialog", state="detached")
        expect(ok_pdf, f"anteprima PDF: HTTP {resp.status}")
        delete_selected()
        return f"campo cliente {customer!r} -> documento {document!r}; riquadro {box}; {marker!r}; PDF ok"

    def grid_block():
        """Griglia: 5x3, unione di celle, blocchi nelle celle, bordi propri, altezza righe, sfondo."""
        # Regole della griglia (funzioni pure, dal browser).
        logic = page.evaluate("""() => {
            const g = odoo.loader.modules.get("@report_studio/js/grid_layout");
            let n = 0;
            const mk = (row, col) => ({ row, col, rowspan: 1, colspan: 1, children: [], id: ++n });
            const grid = { columns: [], rows: [], children: [] };
            g.setSize(grid, 2, 3, mk);
            const a = g.cellAt(grid, 0, 0);
            g.cellAt(grid, 0, 1).children.push("x");
            const merged = g.setSpan(grid, a, 1, 2, mk);
            const cells = grid.children.length;
            const cut = g.setSpan(grid, g.cellAt(grid, 1, 1), 2, 1, mk);
            g.cellAt(grid, 1, 2).children.push("y");
            g.setSize(grid, 1, 2, mk);
            return { merged, cells, moved: a.children, cut, after: grid.children.length,
                     widths: grid.columns.map((c) => c.width), lastSpan: a.colspan };
        }""")
        # "x" entra con l'unione, "y" quando la griglia si riduce (cella più vicina).
        expect(logic["merged"] == "" and logic["cells"] == 5 and logic["moved"] == ["x", "y"], f"unione: {logic}")
        expect(logic["cut"] == "outside" and logic["after"] == 1 and logic["lastSpan"] == 2, f"riduzione: {logic}")
        canvas.locator("body").click(position={"x": 3, "y": 3})
        page.wait_for_selector(".o_rs_props :text('Seleziona un blocco')")
        add_block("grid")
        set_number(".o_rs_props .o_rs_grid_cols", 5)
        set_number(".o_rs_props .o_rs_grid_rows", 3)
        set_number(".o_rs_props .o_rs_grid_row_height >> nth=1", 12)
        page.click(".o_rs_props .o_rs_grid_preset[data-preset=none]")
        wait_canvas()
        grid = canvas.locator("[data-rs-type=grid]").last
        try:
            grid.locator("td[data-rs-type=cell]").nth(14).wait_for(timeout=10000)
        except Exception:
            raise AssertionError("griglia 5x3 non disegnata")
        # Prima cella: unita su 2 colonne, con un testo e un campo.
        grid.locator("td[data-rs-type=cell]").first.click()
        page.wait_for_selector(".o_rs_props_title:text-is('Cella')")
        set_number(".o_rs_props .o_rs_cell_colspan", 2)
        add_block("text")
        page.fill(".o_rs_props textarea", "Data di partenza:")
        select_parent()
        page.wait_for_selector(".o_rs_props_title:text-is('Cella')")
        add_block("field")
        set_field(".o_rs_props .o_rs_path_field", "name")
        wait_canvas()
        first = grid.locator("td[data-rs-type=cell]").first
        expect(first.get_attribute("colspan") == "2", "cella non unita")
        page.wait_for_timeout(300)
        expect(grid.locator("td[data-rs-type=cell]").count() == 14, "unione: le celle non sono 14")
        expect("Data di partenza:" in first.inner_text() and "S0" in first.inner_text(), f"cella: {first.inner_text()!r}")
        # Una cella della seconda riga: solo la riga sotto (casella da compilare) e sfondo.
        cell = grid.locator("tr").nth(1).locator("td[data-rs-type=cell]").nth(1)
        cell.click()
        page.wait_for_selector(".o_rs_props_title:text-is('Cella')")
        page.check(".o_rs_props .o_rs_cell_own_borders")
        page.click(".o_rs_props .o_rs_cell_border_side[data-side=bottom]")
        page.locator(".o_rs_props .o_rs_cell_background input[type=color]").evaluate(
            "el => { el.value = '#ffff00'; el.dispatchEvent(new Event('input', {bubbles: true})); }")
        wait_canvas()
        cell = grid.locator("tr").nth(1).locator("td[data-rs-type=cell]").nth(1)
        css = cell.evaluate("el => { const s = getComputedStyle(el); return [s.borderBottomStyle, s.borderTopStyle,"
                            " s.backgroundColor, Math.round(el.getBoundingClientRect().height)]; }")
        expect(css[0] == "solid" and css[1] == "none" and css[2] == "rgb(255, 255, 0)" and css[3] >= 40,
               f"bordo sotto, sopra, sfondo, altezza px: {css}")
        # Posizione verticale dei blocchi nella cella unita: didascalia in alto, valore in basso.
        grid.locator("td[data-rs-type=cell]").first.locator("[data-rs-type=text]").click()
        page.wait_for_selector(".o_rs_props_title:text-is('Testo')")
        hint = page.locator(".o_rs_props .o_rs_valign[data-key=vpos] .o_rs_valign_hint").inner_text()
        expect("righe della cella" in hint, f"avviso altezza mancante: {hint!r}")
        page.click(".o_rs_props .o_rs_valign[data-key=vpos] .o_rs_valign_btn[data-valign=top]")
        select_parent()
        page.wait_for_selector(".o_rs_props_title:text-is('Cella')")
        select_parent()
        page.wait_for_selector(".o_rs_props_title:text-is('Griglia')")
        set_number(".o_rs_props .o_rs_grid_row_height >> nth=0", 20)
        wait_canvas()
        grid.locator("td[data-rs-type=cell]").first.locator("[data-rs-type=field]").click()
        page.wait_for_selector(".o_rs_props_title:text-is('Campo')")
        expect(page.locator(".o_rs_props .o_rs_valign_hint").count() == 0, "avviso con le righe alte")
        page.click(".o_rs_props .o_rs_valign[data-key=vpos] .o_rs_valign_btn[data-valign=bottom]")
        wait_canvas()
        page.wait_for_timeout(400)
        pos = grid.locator("td[data-rs-type=cell]").first.evaluate("""td => {
            const r = td.getBoundingClientRect();
            const text = td.querySelector('[data-rs-type=text]').getBoundingClientRect();
            const field = td.querySelector('[data-rs-type=field]').getBoundingClientRect();
            return [Math.round(text.top - r.top), Math.round(r.bottom - field.bottom), Math.round(r.height)]; }""")
        expect(pos[0] <= 8 and pos[1] <= 8 and pos[2] >= 70, f"testo dall'alto, campo dal basso, altezza cella (px): {pos}")
        # Pulizia: si elimina la griglia.
        select_parent()
        page.wait_for_selector(".o_rs_props_title:text-is('Cella')")
        select_parent()
        page.wait_for_selector(".o_rs_props_title:text-is('Griglia')")
        delete_selected()
        return f"logica {logic}; 5x3 -> 14 celle, cella unita con testo e campo, casella {css}; in alto/in basso {pos}"

    def translations():
        """Menu lingua: traduzione IT di un testo; pagina centrale nella lingua scelta."""
        select = page.locator(f"{topbar} .o_rs_lang_select")
        base = select.input_value()
        options = select.locator("option").all_inner_texts()
        codes = select.locator("option").evaluate_all("els => els.map(e => e.value)")
        other = next((c for c in codes if c != base), None)
        expect(other and any("(principale)" in o for o in options), f"menu lingua: {options}")
        short = other.split("_")[0].upper()
        canvas.locator("[data-rs-type=text]", has_text="Riga 1").click()
        page.wait_for_selector(".o_rs_props_title:text-is('Testo')")
        page.select_option(f"{topbar} .o_rs_lang_select", other)
        page.wait_for_selector(".o_rs_props .o_rs_translating")
        area = page.locator(".o_rs_props textarea.o_rs_text_content")
        expect(area.input_value() == "" and "Riga 1" in (area.get_attribute("placeholder") or ""),
               "in traduzione la casella deve essere vuota con il testo base come suggerimento")
        area.fill("Linea uno\nLinea due")
        wait_canvas()
        page.wait_for_timeout(600)
        expect(canvas.locator(".page").locator("text=Linea uno").count() == 1, "la pagina non mostra la traduzione")
        expect(canvas.locator(".page").locator("text=Riga 1").count() == 0, f"in {other} la pagina mostra ancora il testo base")
        label = [o for o in select.locator("option").all_inner_texts() if o.startswith(short)]
        expect(label and "✓" in label[0], f"lingua tradotta non marcata: {label}")
        page.select_option(f"{topbar} .o_rs_lang_select", base)
        wait_canvas()
        page.wait_for_timeout(600)
        expect(area.input_value().startswith("Riga 1"), f"testo base cambiato: {area.input_value()!r}")
        expect(canvas.locator(".page").locator("text=Riga 1").count() == 1, "torna alla lingua principale: testo base assente")
        # Opzione della pagina: stampa nella lingua del cliente.
        canvas.locator("body").click(position={"x": 3, "y": 3})
        page.wait_for_selector(".o_rs_props :text('Seleziona un blocco')")
        page.check(".o_rs_props .o_rs_print_lang")
        field = page.locator(".o_rs_props .o_rs_print_lang_field").input_value()
        expect(field == "partner_id", f"campo contatto: {field}")
        return f"base {base}, {other} tradotto, opzione lingua cliente su {field}"

    def open_by_url():
        page.goto(f"{args.base}/odoo/action-report_studio.action_rs_report_list")
        page.wait_for_selector(lst, timeout=30000)

    ok = step(page, "login", login)
    if ok:
        step(page, "seconda_lingua", ensure_second_lang)
    if ok and not step(page, "menu_report_studio", open_from_menu):
        ok = step(page, "apri_da_url", open_by_url)
    if ok:
        step(page, "layout_elenco", list_layout)
    if ok and step(page, "nuovo_report_vuoto", new_blank_report):
        step(page, "blocchi", build_blocks)
        step(page, "larghezze_logica", width_logic)
        step(page, "carattere_ed_etichetta", fonts_and_label)
        step(page, "larghezze_colonne", column_widths)
        step(page, "sposta_colonne", move_columns)
        step(page, "blocchi_impaginazione", layout_blocks)
        step(page, "allineamento", alignment)
        step(page, "campo_suggerimenti", field_suggestions)
        step(page, "stile_tabella", table_style)
        step(page, "trascina_blocchi", drag_and_drop)
        step(page, "sezione_etichetta_bordi", section_label_borders)
        step(page, "sezione_sorgente_posizione", section_source_and_layout)
        step(page, "griglia", grid_block)
        step(page, "traduzioni", translations)
        step(page, "salva_versione", save_version)
        step(page, "bozza", draft)
        step(page, "anteprima_pdf", preview_pdf)
        step(page, "errore_server_leggibile", invalid_save_shows_server_message)
        step(page, "ripristina_versioni", restore_versions)
        step(page, "popup_versioni", versions_dialog)
        step(page, "blocchi_riutilizzabili", custom_blocks)
        step(page, "copia_versione", copy_version)
        step(page, "torna_elenco", back_to_list)
        step(page, "ordina_per_nome", sort_by_name)   # qui l'elenco ha almeno due report
        step(page, "scheda_report", report_page)
        step(page, "blocchi_pagina", blocks_page)
        step(page, "template", templates_flow)
        step(page, "struttura_documento", layout_flow)
        step(page, "esporta_importa", export_import)
        step(page, "ricerca", search_by_name)
        step(page, "nuovo_da_report_studio", new_from_studio_report)
        archived["name"] = f"Da Odoo {STAMP}"
        if step(page, "nuovo_da_documento_odoo", new_from_odoo_document):
            if steps[-1].get("info") == SKIPPED:
                archived["name"] = f"Da studio {STAMP}"
                step(page, "apri_da_elenco", lambda: open_from_list(archived["name"]))
            else:
                step(page, "anteprima_qweb", preview_qweb)
            if step(page, "archivia", archive):
                step(page, "filtro_archiviati", filter_archived)
                step(page, "riattiva_da_elenco", reactivate_toggle)

    # Pulizia: i report creati da questo giro (nome con STAMP) vengono eliminati,
    # così l'elenco non cresce a ogni esecuzione. Non è un passo del test.
    try:
        removed = page.evaluate("""async (stamp) => {
            const call = (method, args) => fetch(`/web/dataset/call_kw/rs.report/${method}`, {
                method: 'POST', headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({jsonrpc: '2.0', params: {model: 'rs.report', method, args,
                    kwargs: {context: {active_test: false}}}})}).then((r) => r.json());
            const ids = (await call('search', [[['name', 'like', stamp]]])).result || [];
            if (!ids.length) return 0;
            const res = await call('unlink', [ids]);
            return res.error ? `errore: ${res.error.data?.message || res.error.message}` : ids.length; }""", STAMP)
        print(f"Report di prova eliminati: {removed}")
    except Exception as exc:  # noqa
        print(f"Pulizia non riuscita: {exc}")
    if lang_state["activated"]:
        try:
            rpc("res.lang", "write", [lang_state["activated"], {"active": False}])
            print("Italiano disattivato di nuovo")
        except Exception as exc:  # noqa
            print(f"Disattivazione dell'italiano non riuscita: {exc}")

    browser.close()

with open(f"{args.out}/report.json", "w") as fh:
    json.dump({"steps": steps, "events": events}, fh, indent=2, ensure_ascii=False)

failed = [s for s in steps if not s["ok"]]
js_errors = [e for e in events if e["kind"] != "http"]
print(f"\nPassi: {len(steps)}, falliti: {len(failed)}; errori JS: {len(js_errors)}; HTTP >= 400: {len(events) - len(js_errors)}")
for e in events:
    print(f"  [passo {e['step']:02d}] {e['kind']}: {e['text'][:300]}")
sys.exit(1 if failed or js_errors else 0)
