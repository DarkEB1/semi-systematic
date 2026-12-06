import marimo

__generated_with = "0.25.2"
app = marimo.App(width="full", app_title="semi-systematic hub")


@app.cell
def _():
    import pathlib
    import sys

    import marimo as mo

    HERE = pathlib.Path(__file__).resolve().parent
    if str(HERE) not in sys.path:
        sys.path.insert(0, str(HERE))
    from pages import agent_log, board, book, data_health, experiments, knowledge, tools

    PAGES = {
        "experiments": experiments,
        "data-health": data_health,
        "knowledge": knowledge,
        "agent-log": agent_log,
        "tools": tools,
        "board": board,
        "book": book,
    }
    page = mo.ui.dropdown(options=list(PAGES), value="experiments", label="page")
    return PAGES, book, mo, page


@app.cell
def _(mo):
    # Filters are globals so they stay reactive; each page reads the ones it needs.
    owner = mo.ui.text(label="owner")
    tag = mo.ui.text(label="tag")
    dataset = mo.ui.text(label="dataset")
    status = mo.ui.dropdown(
        options=["", "draft", "final", "active", "superseded", "todo", "doing", "done"],
        value="",
        label="status",
    )
    query = mo.ui.text(label="search", placeholder="ILIKE over the chunk table")
    return dataset, owner, query, status, tag


@app.cell
def _(book, mo):
    # The Book page's form: check a journal row, then open a pull request with it.
    journal_form = book.entry_form(mo)
    send = mo.ui.run_button(label="Open the pull request")
    return journal_form, send


@app.cell
def _(book, journal_form, mo):
    checked, entry = book.check_entry(mo, journal_form.value)
    return checked, entry


@app.cell
def _(book, checked, entry, journal_form, mo, send):
    sent = book.send_entry(mo, entry) if send.value else mo.md("")
    book_form = mo.vstack([journal_form, checked, send, sent, book.journal_table(mo)])
    return (book_form,)


@app.cell
def _(PAGES, book_form, dataset, mo, owner, page, query, status, tag):
    filters = {
        "owner": owner.value,
        "tag": tag.value,
        "dataset": dataset.value,
        "status": status.value,
        "query": query.value,
    }
    controls = {
        "experiments": [owner, tag, dataset, status],
        "knowledge": [query],
        "board": [owner, status],
    }.get(page.value, [])
    body = PAGES[page.value].render(mo, filters)
    if page.value == "book":
        body = mo.vstack([body, book_form])
    mo.vstack([mo.md("# semi-systematic hub"), mo.hstack([page, *controls]), body])
    return


if __name__ == "__main__":
    app.run()
