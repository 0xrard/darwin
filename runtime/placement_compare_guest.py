"""Appended to the existing Placement implementation for the comparison guest."""
import os


def serve_compare(mib, seed, mode, bind='0.0.0.0', port=8080):
    state = saved = None
    token = secrets.token_hex(16)

    def snapshot():
        logical = state.summary() if state is not None else dict(steps=0, best_cost=None, digest=None, state_bytes=0)
        return dict(logical, token=token, pid=os.getpid())

    def advance(units, bias, domain):
        for i in range(units):
            state.advance(1000, bias, seed*100000 + domain + i)

    class Handler(BaseHTTPRequestHandler):
        def reply(self, value):
            body = json.dumps(value, allow_nan=False).encode()
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path == '/state': self.reply(snapshot())
            else: self.send_error(404)

        def do_POST(self):
            nonlocal state, saved
            try:
                n = int(self.headers.get('Content-Length', '0'))
                if not 0 < n <= 4096: raise ValueError('invalid body')
                data = json.loads(self.rfile.read(n))
                if not isinstance(data, dict): raise ValueError('invalid body')
                if self.path == '/warm':
                    units = data['units']
                    if state is not None or type(units) is not int or not 1 <= units <= 2000: raise ValueError('invalid warmup')
                    state = Placement(mib, seed)
                    advance(units, .65, 0)
                    self.reply(snapshot())
                elif self.path == '/reset' and mode == 'reused-replay':
                    if data or state is None: raise ValueError('invalid reset')
                    state = None
                    self.reply(snapshot())
                elif self.path == '/capture' and mode == 'app-checkpoint':
                    if data or state is None or saved is not None: raise ValueError('invalid capture')
                    saved = bytes(state.items), tuple(state.counts), state.steps
                    self.reply(dict(state=snapshot(), payload_bytes=len(saved[0])))
                elif self.path == '/restore' and mode == 'app-checkpoint':
                    if data or saved is None or state is None: raise ValueError('invalid restore')
                    state.items[:] = saved[0]
                    state.counts = list(saved[1]); state.steps = saved[2]
                    self.reply(snapshot())
                elif self.path == '/scenario':
                    units, policy = data['units'], data['policy']
                    if state is None or type(units) is not int or not 1 <= units <= 20 or type(policy) is not int or not 0 <= policy < 3: raise ValueError('invalid scenario')
                    advance(units, (.15, .65, 1.)[policy], 10000 + policy*100)
                    self.reply(snapshot())
                else: self.send_error(404)
            except (ValueError, TypeError, KeyError): self.send_error(400)

        def log_message(self, *args): pass

    with HTTPServer((bind, port), Handler) as server:
        server.serve_forever()


if __name__ == '__main__':
    serve_compare(int(sys.argv[1]), int(sys.argv[2]), sys.argv[3])
