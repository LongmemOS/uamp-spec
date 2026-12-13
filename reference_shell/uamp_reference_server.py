"""NON-PRODUCTION REFERENCE ADAPTER. Loopback only, ephemeral data, Python 3.11+."""
import argparse, hashlib, json, os, re, sqlite3, time, uuid
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer

EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)
BILLION = 10**9
A, B = "org:acme/dept:ops", "org:acme/dept:design"
db = sqlite3.connect(":memory:")
db.row_factory = sqlite3.Row
db.executescript("""
CREATE TABLE events(seq INTEGER PRIMARY KEY, id UNIQUE, scope, body, digest,
                    start_ns TEXT, end_ns TEXT, parent UNIQUE, stamp, nonce UNIQUE, fingerprint);
CREATE VIRTUAL TABLE words USING fts5(body);
""")

def require(ok, status=400):
    if not ok:
        raise ValueError(status)

def digest(data):
    return hashlib.sha256(data).hexdigest()

def stamp(ns):
    whole, part = divmod(ns, BILLION)
    return (EPOCH + timedelta(seconds=whole)).isoformat()[:-6] + f".{part:09d}Z"

def instant(name, value):
    if name.endswith("_ms"):
        require(type(value) is int and -62135596800000 <= value <= 253402300799999)
        return value * 1000000
    require(isinstance(value, str))
    m = re.fullmatch(r"([0-9]{4}-[0-9]{2}-[0-9]{2}[Tt][0-9]{2}:[0-9]{2}:[0-5][0-9])(?:[.]([0-9]{1,9}))?([Zz]|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])", value)
    require(m)
    delta = datetime.fromisoformat(m[1] + m[3].upper()).astimezone(timezone.utc) - EPOCH
    return (delta.days * 86400 + delta.seconds) * BILLION + int((m[2] or "").ljust(9, "0"))

def bound(obj, fields, default):
    values = [instant(k, obj[k]) for k in fields.split() if k in obj]
    return values[0] if values else default

def text(value):
    require(isinstance(value, str) and value.strip() and "\0" not in value)
    return value

def receipt(e, replay):
    return dict(event_id=e["id"], logical_seq=e["seq"], committed_at=e["stamp"],
                write_scope=e["scope"], payload_sha256=e["digest"], utf8_byte_len=len(e["body"].encode()),
                idempotency_replayed=replay)

def ingest(obj, scope, key):
    require(text(obj["write_scope"]) == scope, 403)
    body = text(obj.get("content", obj.get("raw_payload")))
    require(body == obj.get("raw_payload", body))
    now = time.time_ns()
    start = bound(obj, "effective_at valid_from_utc valid_from effective_at_ms valid_from_ms", None)
    end = bound(obj, "valid_until valid_until_utc expires_at expires_at_utc valid_until_ms expires_at_ms", None)
    parent = text(obj["supersedes_event_id"]) if "supersedes_event_id" in obj else None
    extra = {k: obj[k] for k in ("metadata", "classification", "event_kind", "actor_id", "source_runtime") if k in obj}
    fp = digest(json.dumps([scope, body, start, end, parent, extra], sort_keys=True).encode())
    if key is not None:
        old = db.execute("SELECT * FROM events WHERE nonce=?", (text(key),)).fetchone()
        if old:
            require(old["fingerprint"] == fp, 409)
            return 200, receipt(old, True)
    if start is None:
        start = now
    require(end is None or start < end)
    if parent:
        prev = db.execute("SELECT scope FROM events WHERE id=?", (parent,)).fetchone()
        require(prev, 404)
        require(prev["scope"] == scope, 403)
        require(not db.execute("SELECT 1 FROM events WHERE parent=?", (parent,)).fetchone(), 409)
    with db:
        seq = db.execute("INSERT INTO events VALUES(NULL,?,?,?,?,?,?,?,?,?,?)",
                         (uuid.uuid4().hex, scope, body, digest(body.encode()), str(start),
                          None if end is None else str(end), parent, stamp(now), key, fp)).lastrowid
        db.execute("INSERT INTO words(rowid,body) VALUES(?,?)", (seq, body))
    return 201, receipt(db.execute("SELECT * FROM events WHERE seq=?", (seq,)).fetchone(), False)

def recall(obj, scope):
    clock = time.perf_counter()
    query = text(obj["query"])
    require(obj.get("recall_profile", "standard") in ("standard", "deep"))
    at = bound(obj, "as_of as_of_utc as_of_ms", time.time_ns())
    scopes = obj.get("read_scopes", [])
    require(isinstance(scopes, list) and all(text(x) for x in scopes))
    k = obj.get("top_k", 10)
    require(type(k) is int and k > 0)
    items = []
    sql = """SELECT e.*, n.start_ns replacement, n.id successor FROM words
             JOIN events e ON e.seq=words.rowid LEFT JOIN events n ON n.parent=e.id
             WHERE words MATCH ? AND e.scope=? ORDER BY rank,e.seq DESC"""
    terms = " OR ".join('"' + word + '"' for word in re.findall(r"\w+", query)) or '""'
    if not scopes or scope in scopes:
        for e in db.execute(sql, (terms, scope)):
            if at < int(e["start_ns"]) or any(t and at >= int(t) for t in (e["end_ns"], e["replacement"])):
                continue
            data = e["body"].encode()
            require(digest(data) == e["digest"], 409)
            items.append(dict(event_id=e["id"], source_scope=scope, version_state="active",
                              effective_at=stamp(int(e["start_ns"])), utf8_byte_span=[0, len(data)],
                              excerpt=e["body"], sha256_digest=e["digest"], superseded_by=e["successor"]))
            if len(items) == k:
                break
    return 200, dict(items=items, mandatory_policies=[], server_logical_seq=db.execute(
        "SELECT coalesce(max(seq),0) FROM events").fetchone()[0], recall_latency_ms=(time.perf_counter()-clock)*1000)

def verify(obj, scope):
    e = db.execute("SELECT * FROM events WHERE id=? AND scope=?", (text(obj["event_id"]), scope)).fetchone()
    require(e, 404)
    raw = e["body"].encode()
    require(digest(raw) == e["digest"], 409)
    span = obj.get("utf8_byte_span", [0, len(raw)])
    require(isinstance(span, list) and len(span) == 2 and all(type(v) is int for v in span))
    lo, hi = span
    require(0 <= lo <= hi <= len(raw))
    raw[:lo].decode()
    part = raw[lo:hi]
    expected = text(obj["expected_sha256"])
    require(re.fullmatch("[a-fA-F0-9]{64}", expected))
    return 200, dict(verified=expected.lower() == digest(part), recomputed_sha256=digest(part),
                     full_event_sha256=e["digest"], raw_span_text=part.decode(), scope_uri=scope)

class Adapter(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def route(self):
        path = self.path.partition("?")[0]
        if (self.command, path) == ("GET", "/v2/health"):
            return 200, dict(status="healthy", service="UAMP", version="1.0.0")
        op = path.removeprefix("/v2/memories/")
        require(path != op and (self.command, op) in (("GET","scopes"), ("POST","verify"),
                                                     ("POST","ingest"), ("POST","recall")), 404)
        auth = self.headers.get("Authorization")
        scope = grants.get(auth)
        require(scope, 401)
        if op == "scopes":
            return 200, dict(actor_id=scope.split(":")[-1], auth_mode="demo", read_scopes=[scope],
                             write_scopes=[scope], max_classification="internal")
        length = int(self.headers.get("Content-Length", "0"))
        require(length > 0)
        obj = json.loads(self.rfile.read(length).decode(), parse_constant=lambda _: require(False))
        require(isinstance(obj, dict))
        if op == "ingest":
            return ingest(obj, scope, self.headers.get("Idempotency-Key"))
        return (verify if op == "verify" else recall)(obj, scope)

    def do_GET(self):
        try:
            status, obj = self.route()
        except (ValueError, KeyError, TypeError, OverflowError, RecursionError) as error:
            code = error.args[0] if error.args else None
            status = code if isinstance(code, int) and code in (401, 403, 404, 409) else 400
            obj = dict(type="about:blank", title=self.responses[status][0], status=status,
                       detail=self.responses[status][1], instance=self.path.partition("?")[0])
        raw = json.dumps(obj).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/problem+json" if status >= 400 else "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    do_POST = do_GET

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=0)
    primary, peer = os.getenv("UAMP_TOKEN"), os.getenv("UAMP_PEER_TOKEN")
    grants = {"Bearer " + primary if primary else None: A}
    if peer:
        require(peer != primary)
        grants["Bearer " + peer] = B
    with HTTPServer(("localhost", parser.parse_args().port), Adapter) as server:
        print(server.server_port, flush=True)
        server.serve_forever()
