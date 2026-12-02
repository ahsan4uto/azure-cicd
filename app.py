from http.server import BaseHTTPRequestHandler, HTTPServer

def get_message():
    return "Hello from my first pipeline-built container!"

class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(get_message().encode())

if __name__ == "__main__":
    HTTPServer(("", 8080), Handler).serve_forever()
