"""RAM-resident shard-placement optimization and raw binary checkpoint baseline."""
import hashlib, ipaddress, json, random, secrets, sys, time
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.request import build_opener, ProxyHandler

SHARDS = 32
MIB = 1024 * 1024

class Placement:
    def __init__(self, mib, seed):
        self.mib, self.seed = mib, seed
        self.token = secrets.token_hex(16)
        self.steps = 0
        self.counts = [0] * SHARDS
        rng = random.Random(seed)
        # Each byte is a real assignment of one logical item to a shard.
        # 75% initially land in the first half of shards (skewed workload).
        table = bytes(i % 16 if i < 192 else 16 + i % 16 for i in range(256))
        self.items = bytearray(mib * MIB)
        for start in range(0, len(self.items), MIB):
            block = rng.randbytes(MIB).translate(table)
            self.items[start:start+len(block)] = block
            for j in range(SHARDS):
                self.counts[j] += block.count(j)

    def metadata(self):
        return dict(mib=self.mib, seed=self.seed, steps=self.steps, counts=self.counts)

    def cost(self):
        ideal = len(self.items) / SHARDS
        return sum((c-ideal)**2 for c in self.counts) / (SHARDS*ideal**2)

    def summary(self):
        h = hashlib.sha256(self.items)
        h.update(json.dumps(self.metadata(), sort_keys=True, separators=(',', ':')).encode())
        return dict(token=self.token, steps=self.steps, best_cost=self.cost(), digest=h.hexdigest(), state_bytes=len(self.items))

    def advance(self, steps, bias, seed):
        if type(steps) is not int or not 1 <= steps <= 1000000 or not 0 <= bias <= 1:
            raise ValueError('invalid advance parameters')
        rng = random.Random(seed)
        for _ in range(steps):
            i = rng.randrange(len(self.items)); old = self.items[i]
            new = min(range(SHARDS), key=self.counts.__getitem__) if rng.random() < bias else rng.randrange(SHARDS)
            if self.counts[old] > self.counts[new] + 1:
                self.items[i] = new
                self.counts[old] -= 1; self.counts[new] += 1
        self.steps += steps

    def pull(self, donor, port):
        # Direct guest-to-guest binary transfer; no base64, JSON array or disk I/O.
        # The controller supplies the private experiment address.
        ip = ipaddress.IPv4Address(donor)
        if not ip.is_private: raise ValueError('private donor IP required')
        t = time.monotonic()
        with build_opener(ProxyHandler({})).open(f'http://{ip}:{port}/checkpoint', timeout=90) as response:
            meta = json.loads(response.headers['X-Darwin-Meta'])
            counts = meta['counts']
            if (meta['mib'] != self.mib or meta['seed'] != self.seed or
                int(response.headers['Content-Length']) != len(self.items) or
                len(counts) != SHARDS or any(type(c) is not int or c < 0 for c in counts) or
                sum(counts) != len(self.items) or type(meta['steps']) is not int or meta['steps'] < 0):
                raise ValueError('checkpoint metadata mismatch')
            # Bounded buffer, restore directly into already allocated memory.
            view = memoryview(self.items)
            try:
                offset = 0
                while offset < len(view):
                    n = response.readinto(view[offset:offset+MIB])
                    if not n: raise ValueError('truncated checkpoint')
                    offset += n
            finally: view.release()
            self.steps, self.counts = meta['steps'], counts
        return dict(bytes_transferred=len(self.items), transfer_seconds=time.monotonic()-t)

def serve():
    mib, seed = map(int, sys.argv[1:3]); mode = sys.argv[3]
    bind = sys.argv[4] if len(sys.argv)>4 else '0.0.0.0'
    port = int(sys.argv[5]) if len(sys.argv)>5 else 8080
    state = Placement(mib, seed)
    class Handler(BaseHTTPRequestHandler):
        def reply(self, obj, status=200):
            body = json.dumps(obj, allow_nan=False).encode()
            self.send_response(status); self.send_header('Content-Type','application/json')
            self.send_header('Content-Length',str(len(body))); self.end_headers(); self.wfile.write(body)
        def do_GET(self):
            if self.path == '/health': self.reply({'ready':True})
            elif self.path == '/state': self.reply(state.summary())
            elif self.path == '/checkpoint' and mode == 'app':
                self.send_response(200); self.send_header('Content-Type','application/octet-stream')
                self.send_header('Content-Length',str(len(state.items)))
                self.send_header('X-Darwin-Meta',json.dumps(state.metadata(),separators=(',',':')))
                self.end_headers(); self.wfile.write(state.items)
            else: self.send_error(404)
        def do_POST(self):
            try:
                n = int(self.headers.get('Content-Length','0'))
                if not 0<n<=4096: raise ValueError('invalid request length')
                d = json.loads(self.rfile.read(n))
                if self.path == '/advance':
                    state.advance(d['steps'],d['bias'],d['seed']); self.reply(state.summary())
                elif self.path == '/pull' and mode == 'app': self.reply(state.pull(d['donor'],port))
                else: self.send_error(404)
            except (ValueError,KeyError,TypeError,OSError) as e: self.reply({'error':str(e)},400)
        def log_message(self,*args): pass
    HTTPServer((bind,port),Handler).serve_forever()

if __name__ == '__main__': serve()
