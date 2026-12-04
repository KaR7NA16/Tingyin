PAGE_PORT = 47321


def page_url(port=PAGE_PORT):
    return f"http://127.0.0.1:{port}/"


def launch(port, open_page, make_server):
    try:
        server = make_server(port)
    except OSError:
        open_page(page_url(port))
        return None
    open_page(page_url(port))
    return server
