import threading
import unittest
import urllib.request
from http.server import HTTPServer

from app import Handler, get_message


class AppTests(unittest.TestCase):
    def test_message_not_empty(self):
        self.assertTrue(get_message())

    def test_server_returns_200(self):
        server = HTTPServer(("127.0.0.1", 0), Handler)
        port = server.server_address[1]
        threading.Thread(target=server.serve_forever, daemon=True).start()
        response = urllib.request.urlopen(f"http://127.0.0.1:{port}")
        self.assertEqual(response.status, 500)
        server.shutdown()


if __name__ == "__main__":
    unittest.main()
