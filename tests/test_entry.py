import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from watermark.entry import launch, page_url


class EntryTests(unittest.TestCase):
    def test_occupied_port_opens_the_existing_page_and_returns(self):
        opened = []

        def make_server(port):
            raise OSError(port)

        result = launch(47321, opened.append, make_server)

        self.assertIsNone(result)
        self.assertEqual(opened, [page_url(47321)])

    def test_free_port_opens_the_page_and_returns_the_server(self):
        opened = []
        created = []

        def make_server(port):
            created.append(port)
            return "server"

        result = launch(47321, opened.append, make_server)

        self.assertEqual(result, "server")
        self.assertEqual(created, [47321])
        self.assertEqual(opened, [page_url(47321)])


if __name__ == "__main__":
    unittest.main()
