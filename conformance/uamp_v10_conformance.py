"""UAMP 1.0 black-box checks. Use a disposable scope. Python 3.11+."""
import argparse
import hashlib
import http.client
import ipaddress
import json
import os
import secrets
import sys
import time
from datetime import datetime, timezone
from urllib.parse import urlsplit

def expect(condition, message):
    if not condition:
        raise AssertionError(message)

def sha(raw):
    return hashlib.sha256(raw).hexdigest()

def iso(ms):
    return datetime.fromtimestamp(ms / 1000, timezone.utc).isoformat(timespec="milliseconds")

def run(args, passed):
    url = urlsplit(args.base_url)
    expect(url.scheme in ("http", "https") and url.hostname and not
           (url.username or url.password or url.query or url.fragment), "invalid base URL")
    try:
        local = ipaddress.ip_address(url.hostname).is_loopback
    except ValueError:
        local = url.hostname == "localhost"
    expect(local or url.scheme == "https" or not any(os.getenv(k) for k in
           ("UAMP_TOKEN", "UAMP_PEER_TOKEN")), "use TLS for remote credentials")
    primary, other = args.scope, args.other_scope
    expect(primary != other, "two distinct scopes required")
    def call(op, data=None, status=200, key=None, peer=False):
        cls = http.client.HTTPSConnection if url.scheme == "https" else http.client.HTTPConnection
        conn = cls(url.hostname, url.port, timeout=args.timeout)
        headers = {"Content-Type": "application/json"}
        credential = os.getenv("UAMP_PEER_TOKEN" if peer else "UAMP_TOKEN")
        if credential:
            headers["Authorization"] = "Bearer " + credential
        if key:
            headers["Idempotency-Key"] = key
        path = "/v2/health" if op == "health" else "/v2/memories/" + op
        payload = None if data is None else json.dumps(data, ensure_ascii=False).encode()
        try:
            conn.request("GET" if data is None else "POST", url.path.rstrip("/") + path, payload, headers)
            response = conn.getresponse()
            raw = response.read()
            media = response.headers.get_content_type()
            code = response.status
        finally:
            conn.close()
        expect(code in (status if isinstance(status, tuple) else (status,)), f"{op} expected {status}, got {code}")
        if op == "export":
            return
        obj = json.loads(raw)
        expect(isinstance(obj, dict), "object response")
        if code >= 400:
            expect(media == "application/problem+json" and obj.get("status") == code and
                   all(isinstance(obj.get(k), str) and obj[k] for k in ("title","type","detail")),
                   f"{op} invalid ProblemDetails")
            return None
        expect(media == "application/json", f"{op} invalid media type")
        return obj

    def ok(label, test=True):
        expect(test, label)
        passed.append(label)

    ok("health", call("health")["status"] == "healthy")
    grants = call("scopes")
    ok("scope grants", all(primary in grants[k] or "*" in grants[k] for k in ("read_scopes","write_scopes")))
    tag = "quartz" + secrets.token_hex(6)
    key = secrets.token_hex(16)
    now = time.time_ns() // 1000000
    day = 86400000
    content = "資料 🌐 " + tag + " café"
    raw = content.encode()
    body = dict(content=content, write_scope=primary, effective_at=iso(now-day))
    event = call("ingest", body, 201, key)
    eid = event["event_id"]
    ok("receipt", eid and event["logical_seq"] > 0 and event["write_scope"] == primary and
       event["utf8_byte_len"] == len(raw) and event["payload_sha256"] == sha(raw) and
       event["idempotency_replayed"] is False and datetime.fromisoformat(event["committed_at"]).tzinfo)
    replay = call("ingest", body, 200, key)
    ok("stable replay", replay["idempotency_replayed"] is True and
       all(replay[k] == v for k,v in event.items() if k != "idempotency_replayed"))
    for field, value in [("content",content+"!"), ("effective_at",iso(now-2*day))]:
        call("ingest", {**body, field:value}, 409, key)
        ok("conflict " + field)

    def find(word=tag, scope=primary, **opts):
        return call("recall", dict(query=word, read_scopes=[scope], **opts))["items"]
    def ids(**opts):
        return [x["event_id"] for x in find(**opts)]

    items = find(recall_profile="standard")
    ok("standard recall", len(items)==1 and items[0]["event_id"]==eid and items[0]["source_scope"]==primary)
    item = items[0]
    lo, hi = item["utf8_byte_span"]
    ok("offline UTF-8 span and SHA-256", 0 <= lo < hi <= len(raw) and raw[lo:hi] == item["excerpt"].encode()
       and sha(raw[lo:hi]) == item["sha256_digest"])
    ok("deep recall", ids(recall_profile="deep") == [eid])
    verify = dict(event_id=eid, expected_sha256=sha(raw))
    result = call("verify", verify)
    ok("full verification", result["verified"] is True and result["raw_span_text"] == content and
       result["full_event_sha256"] == result["recomputed_sha256"] == sha(raw) and result["scope_uri"] == primary)
    start = raw.index("🌐".encode())
    part = raw[start:start+4]
    result = call("verify", dict(verify, utf8_byte_span=[start,start+4], expected_sha256=sha(part)))
    ok("nonzero byte offset", result["verified"] is True and result["raw_span_text"].encode()==part
       and result["recomputed_sha256"]==sha(part) and result["full_event_sha256"]==sha(raw))
    ok("wrong digest", call("verify", dict(verify, expected_sha256="0"*64))["verified"] is False)
    for kind, span in [("split character",[1,3]), ("past end",[0,len(raw)+1]), ("reverse",[4,2])]:
        call("verify", dict(verify, utf8_byte_span=span), 400)
        ok(kind)
    change = dict(write_scope=primary, content=tag+" replacement", supersedes_event_id=eid,
                  valid_from_ms=now+day, expires_at=iso(now+2*day))
    nxt = call("ingest", change, 201, secrets.token_hex(16))
    new = nxt["event_id"]
    ok("successor", new != eid and nxt["logical_seq"] > event["logical_seq"])
    ok("before validity", ids(as_of=iso(now-2*day))==[])
    ok("past", ids(as_of_ms=now-day//2)==[eid])
    ok("current and implicit now", ids(as_of=iso(now))==ids()==[eid])
    ok("before change", ids(as_of_ms=now+day-1)==[eid])
    ok("inclusive change", ids(as_of_ms=now+day)==[new])
    ok("future", ids(as_of=iso(now+day+1))==[new])
    ok("exclusive expiry", ids(as_of_ms=now+2*day)==[])
    fine = "sapphire"+secrets.token_hex(6)
    base = iso(now+day).split(".")[0]
    def moment(digits):
        return base+"."+digits+"Z"
    narrow = call("ingest", dict(write_scope=primary, content=fine, valid_from=moment("000100"),
                                  valid_until=moment("000900")), 201, secrets.token_hex(16))
    for t, want in [("000099",[]), ("000100",[narrow["event_id"]]), ("000900",[])]:
        ok("fraction "+t, ids(word=fine, as_of=moment(t))==want)
    for k, val in [("effective_at","invalid"), ("valid_from","2026-02-30T00:00:00Z"),
                   ("valid_until",iso(now-day)), ("expires_at","invalid"),
                   ("effective_at_ms",2**63-1), ("valid_until_ms",-(2**63))]:
        call("ingest", dict({"content":tag,"write_scope":primary}, **{k:val}), 400, secrets.token_hex(16))
        ok("invalid "+k)
    for k, val in [("as_of","bad"), ("as_of_ms",2**63-1), ("recall_profile","fast"),
                   ("recall_profile",None), ("recall_profile",""), ("recall_profile","DEEP")]:
        call("recall", {"query":tag,"read_scopes":[primary],k:val}, 400)
        ok("invalid "+k+" "+str(val))
    denied = call("recall", dict(query=tag,read_scopes=[other]), (200,403))
    ok("scope isolation", denied is None or denied["items"]==[])
    if os.getenv("UAMP_PEER_TOKEN"):
        peer = call("ingest", dict(write_scope=other,content=tag+" private"), 201, secrets.token_hex(16), True)
        own = call("recall", dict(query=tag,read_scopes=[other]), peer=True)["items"]
        ok("peer control", [i["event_id"] for i in own]==[peer["event_id"]] and ids()==[eid])
        call("verify", verify, (403,404), peer=True)
        ok("peer verification denied")
        call("ingest", body, 403, secrets.token_hex(16), True)
        ok("peer write denied")
    for data, method in [(None,"GET"), ({},"POST")]:
        call("export",data,404)
        ok("no bulk export "+method)

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--scope", default="org:acme/dept:ops")
    parser.add_argument("--other-scope", default="org:acme/dept:design")
    parser.add_argument("--timeout", type=float, default=30)
    checks = []
    try:
        run(parser.parse_args(), checks)
    except Exception as error:
        reason = str(error) if isinstance(error, AssertionError) else type(error).__name__
        print(json.dumps(dict(result="FAIL", completed=checks, reason=reason)))
        sys.exit(1)
    print(json.dumps(dict(result="100% PASS", passed=len(checks), checks=checks)))
