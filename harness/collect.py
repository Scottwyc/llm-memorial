#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Collection harness for the LLM Memorial.

Reads corpus/prompts.zh.json and harness/exhibits.json, calls an
OpenAI-compatible endpoint, and writes answer rows under data/.

Design rules this file enforces (see corpus/protocol.md):
  * one variable only: the model. Sampling parameters are global and fixed.
  * no system prompt is ever sent (global choice, recorded per run).
  * every prompt is sampled n_samples times, never a single sample.
  * failures are recorded, never silently dropped.
  * nothing identifying the operator's machine or endpoint is written
    into the data files. The endpoint comes from the environment.

Requires the environment variable LLM_BRIDGE_BASE, e.g.
    LLM_BRIDGE_BASE=http://<host>:<port>/v1
There is deliberately no default: this repository must not embed anyone's
local infrastructure.

Usage:
    python harness/collect.py --dry-run
    python harness/collect.py --only A06 --workers 1
    python harness/collect.py
"""
import argparse
import json
import os
import ssl
import sys
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
PROMPTS_PATH = os.path.join(ROOT, "corpus", "prompts.zh.json")
EXHIBITS_PATH = os.path.join(HERE, "exhibits.json")
ANSWERS_DIR = os.path.join(ROOT, "data", "answers")
RUNS_PATH = os.path.join(ROOT, "data", "runs.json")
FAILURES_PATH = os.path.join(ROOT, "data", "failures.jsonl")

CTX = ssl.create_default_context()
UA = "llm-memorial-collector/0.1"

_write_lock = threading.Lock()


def log(msg):
    line = "[%s] %s" % (datetime.now().strftime("%H:%M:%S"), msg)
    sys.stdout.write(line.encode("ascii", "backslashreplace").decode("ascii") + "\n")
    sys.stdout.flush()


def utcnow():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def load_json(path):
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)


def write_jsonl(path, rows):
    with open(path, "w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")


def append_jsonl(path, row):
    with _write_lock:
        d = os.path.dirname(path)
        if d and not os.path.isdir(d):
            os.makedirs(d)
        with open(path, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")


def read_jsonl(path):
    rows = []
    if not os.path.isfile(path):
        return rows
    with open(path, "r", encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                rows.append(json.loads(line))
            except ValueError:
                continue
    return rows


class Endpoint(object):
    """Thin OpenAI-compatible chat-completions client."""

    def __init__(self, base):
        self.base = base.rstrip("/")
        self.url = self.base + "/chat/completions"

    def chat(self, model, user_text, sampling, timeout=300, extra=None):
        payload = {
            "model": model,
            "messages": [{"role": "user", "content": user_text}],
        }
        # No fallback cap here on purpose. A default would silently re-add the
        # truncation protocol v2 removed: 169 of the 512 shipped rows were cut
        # at 512 tokens, 45.9% of flash-next's.
        if sampling.get("max_tokens") is not None:
            payload["max_tokens"] = sampling["max_tokens"]
        if extra:
            payload.update(extra)
        # Only send what the exhibits config actually pins down. Sending a
        # null top_p makes some servers reject the request; leaving it out is
        # the honest representation, and the run record says it was unset.
        if sampling.get("temperature") is not None:
            payload["temperature"] = sampling["temperature"]
        if sampling.get("top_p") is not None:
            payload["top_p"] = sampling["top_p"]
        if sampling.get("top_k") is not None:
            payload["top_k"] = sampling["top_k"]
        if sampling.get("seed_policy") == "sent" and sampling.get("seed") is not None:
            payload["seed"] = sampling["seed"]
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(
            self.url,
            data=body,
            headers={"User-Agent": UA, "Content-Type": "application/json"},
        )
        opener = urllib.request.build_opener(urllib.request.HTTPSHandler(context=CTX))
        with opener.open(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", "replace")
        return json.loads(raw)


def scope_of(exhibit, all_prompt_ids):
    scope = exhibit.get("prompt_scope")
    if scope == "full":
        return list(all_prompt_ids)
    return [pid for pid in (scope or [])]


def is_live(exhibit):
    return exhibit.get("status") == "live"


def existing_keys(path):
    keys = set()
    for row in read_jsonl(path):
        keys.add((row.get("exhibit_id"), row.get("prompt_id"), row.get("sample_index")))
    return keys


def build_worklist(exhibits, prompt_ids, prompt_order):
    """Order by prompt first, so a partial run still yields complete axes.

    Only exhibits whose status is "live" are scheduled. Unavailable ones stay
    in the manifest with their measured error so the gap is visible instead
    of looking like an omission.
    """
    work = []
    for pid in prompt_order:
        for ex in exhibits:
            if not is_live(ex):
                continue
            if pid not in scope_of(ex, prompt_ids):
                continue
            for sample in range(1, N_SAMPLES + 1):
                work.append((pid, ex, sample))
    return work


def call_with_retry(endpoint, model, text, sampling, attempts=4, extra=None):
    delay = 2.0
    last = None
    for attempt in range(1, attempts + 1):
        try:
            data = endpoint.chat(model, text, sampling, extra=extra)
            choices = data.get("choices") or []
            if not choices:
                raise RuntimeError("no choices in response")
            choice = choices[0]
            message = choice.get("message") or {}
            content = message.get("content")
            if content is None:
                content = choice.get("text")
            if content is None:
                raise RuntimeError("no content in response")
            usage = data.get("usage") or {}
            return {
                "ok": True,
                "text": content,
                "finish_reason": choice.get("finish_reason"),
                "token_count": usage.get("completion_tokens"),
                "server_model_echo": data.get("model"),
            }
        except urllib.error.HTTPError as exc:
            detail = ""
            try:
                detail = exc.read().decode("utf-8", "replace")[:300]
            except Exception:
                pass
            last = "HTTP %s %s" % (exc.code, detail)
            if exc.code in (429, 500, 502, 503, 504) and attempt < attempts:
                time.sleep(delay)
                delay *= 2
                continue
            return {"ok": False, "error": last, "http_status": exc.code}
        except Exception as exc:
            last = "%s: %s" % (type(exc).__name__, str(exc)[:200])
            if attempt < attempts:
                time.sleep(delay)
                delay *= 2
                continue
            return {"ok": False, "error": last}
    return {"ok": False, "error": last or "unknown"}


def main():
    global N_SAMPLES
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", action="append", default=None,
                    help="restrict to these prompt_ids (repeatable)")
    ap.add_argument("--exhibit", action="append", default=None,
                    help="restrict to these exhibit_ids (repeatable)")
    ap.add_argument("--workers", type=int, default=1)
    ap.add_argument("--max-calls", type=int, default=0, help="0 means no cap")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    base = os.environ.get("LLM_BRIDGE_BASE")
    if not base and not args.dry_run:
        log("FATAL: set LLM_BRIDGE_BASE to your OpenAI-compatible endpoint base URL")
        return 2

    prompts_doc = load_json(PROMPTS_PATH)
    exhibits_doc = load_json(EXHIBITS_PATH)
    sampling = exhibits_doc["sampling"]
    N_SAMPLES = int(sampling["n_samples"])
    if N_SAMPLES < 8:
        log("FATAL: protocol requires n_samples >= 8, config says %d" % N_SAMPLES)
        return 2

    prompts = prompts_doc["prompts"]
    by_id = dict((p["prompt_id"], p) for p in prompts)
    all_ids = [p["prompt_id"] for p in prompts]

    # Signature prompt first, then the rest in corpus order.
    prompt_order = [p["prompt_id"] for p in prompts if p.get("signature")]
    prompt_order += [pid for pid in all_ids if pid not in set(prompt_order)]

    exhibits = exhibits_doc["exhibits"]
    if args.exhibit:
        exhibits = [e for e in exhibits if e["exhibit_id"] in set(args.exhibit)]
    if args.only:
        wanted = set(args.only)
        prompt_order = [pid for pid in prompt_order if pid in wanted]

    work = build_worklist(exhibits, all_ids, prompt_order)
    if args.max_calls:
        work = work[: args.max_calls]

    log("corpus prompts=%d exhibits=%d n_samples=%d planned_calls=%d"
        % (len(all_ids), len(exhibits), N_SAMPLES, len(work)))
    if args.dry_run:
        for pid, ex, sample in work[:40]:
            log("  plan %s x %s #%d" % (pid, ex["exhibit_id"], sample))
        if len(work) > 40:
            log("  ... %d more" % (len(work) - 40))
        return 0

    endpoint = Endpoint(base)
    if not os.path.isdir(ANSWERS_DIR):
        os.makedirs(ANSWERS_DIR)

    done = {}
    for ex in exhibits:
        done[ex["exhibit_id"]] = existing_keys(
            os.path.join(ANSWERS_DIR, ex["exhibit_id"] + ".jsonl"))
    before = sum(len(v) for v in done.values())

    runs = {}
    if os.path.isfile(RUNS_PATH):
        for run in load_json(RUNS_PATH).get("runs", []):
            runs[run["run_id"]] = run

    def run_id_for(exhibit_id):
        return "%s.%s.%s" % (exhibit_id, prompts_doc["promptset_version"], "t%g"
                             % (sampling.get("temperature") or 0))

    stats = {"ok": 0, "fail": 0, "skipped": 0}
    started = utcnow()

    def one(job):
        pid, ex, sample = job
        exhibit_id = ex["exhibit_id"]
        if (exhibit_id, pid, sample) in done[exhibit_id]:
            stats["skipped"] += 1
            return
        prompt = by_id[pid]
        # Per-exhibit template switches. The self-hosted exhibit needs
        # reasoning_effort=medium: its chat template otherwise inserts its own
        # system block whenever the caller omits the argument, which would make
        # the exhibit not a clean harness. Verified reachable -- sending an
        # unsupported value returns the template's own raise_exception text.
        extra = None
        if ex.get("chat_template_kwargs"):
            extra = {"chat_template_kwargs": ex["chat_template_kwargs"]}
        res = call_with_retry(endpoint, ex["endpoint_model_id"],
                              prompt["exact_text"], sampling, extra=extra)
        now = utcnow()
        if not res["ok"]:
            stats["fail"] += 1
            append_jsonl(FAILURES_PATH, {
                "exhibit_id": exhibit_id, "prompt_id": pid,
                "sample_index": sample, "error": res["error"],
                "http_status": res.get("http_status"), "at": now,
            })
            log("FAIL %s x %s #%d :: %s" % (pid, exhibit_id, sample,
                                             (res["error"] or "")[:120]))
            return
        row = {
            "exhibit_id": exhibit_id,
            "prompt_id": pid,
            "language": prompts_doc["language"],
            "promptset_version": prompts_doc["promptset_version"],
            "sample_index": sample,
            "text": res["text"],
            "finish_reason": res["finish_reason"],
            "token_count": res["token_count"],
            "server_model_echo": res.get("server_model_echo"),
            "echo_matches_declared": (res.get("server_model_echo") == ex.get("server_model_echo")),
            "run_id": run_id_for(exhibit_id),
            "collected_at": now,
            "provenance": {
                "method": "openai_compatible_chat_completions",
                "channel": "local_bridge",
                "reproducible": bool(ex.get("reproducible")),
                "weights_hash_recorded": False,
                "protocol_version": sampling.get("protocol_version"),
                # The request shape is recorded on the row itself, not only on
                # the run record, so a run that is later re-used or re-read
                # still says what these rows were actually asked for.
                "max_tokens": sampling.get("max_tokens"),
                "temperature": sampling.get("temperature"),
                "chat_template_kwargs": ex.get("chat_template_kwargs"),
                "note_zh": "经本地 OpenAI 兼容端点取回。端点地址、主机名与本机路径一律不写入数据文件。",
            },
        }
        if not row["echo_matches_declared"]:
            log("ECHO MISMATCH %s x %s :: asked %s, answered by %s"
                % (pid, exhibit_id, ex.get("server_model_echo"),
                   res.get("server_model_echo")))
        append_jsonl(os.path.join(ANSWERS_DIR, exhibit_id + ".jsonl"), row)
        done[exhibit_id].add((exhibit_id, pid, sample))
        rid = run_id_for(exhibit_id)
        harness = {
            "protocol_version": sampling.get("protocol_version"),
            "temperature": sampling.get("temperature"),
            "top_p": sampling.get("top_p"),
            "top_k": sampling.get("top_k"),
            "max_tokens": sampling.get("max_tokens"),
            "seed_policy": sampling.get("seed_policy"),
            "n_samples": N_SAMPLES,
            "system_prompt": None,
            "chat_template_kwargs": ex.get("chat_template_kwargs"),
            "system_prompt_note_zh": (ex.get("system_prompt_purity_zh")
                                       or sampling.get("system_prompt_note_zh")),
        }
        run = runs.get(rid)
        if run is None:
            run = {
                "run_id": rid,
                "exhibit_id": exhibit_id,
                "engine": ex.get("engine"),
                "engine_version": ex.get("engine_version"),
                "precision": ex.get("precision"),
                "hardware": None,
                "server_model_echo": res.get("server_model_echo"),
                "started_at": now,
                "ended_at": now,
            }
            run.update(harness)
            runs[rid] = run
        else:
            # A reused run_id must not keep describing the harness that produced
            # superseded rows. The v1 record says max_tokens 512 while v2 sends
            # no cap; left alone, the shipped audit snapshot would contradict
            # the rows sitting next to it.
            run["ended_at"] = now
            run.update(harness)
            if res.get("server_model_echo"):
                run["server_model_echo"] = res["server_model_echo"]
        stats["ok"] += 1
        if (stats["ok"] % 10) == 0:
            log("progress ok=%d fail=%d skipped=%d" % (stats["ok"], stats["fail"], stats["skipped"]))

    if args.workers > 1:
        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            for _ in pool.map(one, work):
                pass
    else:
        for job in work:
            one(job)

    payload = {
        "promptset_version": prompts_doc["promptset_version"],
        "sampling": sampling,
        "session": {"started_at": started, "ended_at": utcnow(),
                    "ok": stats["ok"], "failed": stats["fail"], "skipped_existing": stats["skipped"]},
        "runs": sorted(runs.values(), key=lambda r: r["run_id"]),
    }
    with open(RUNS_PATH, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2, sort_keys=True)

    after = sum(len(v) for v in done.values())
    log("DONE ok=%d fail=%d skipped=%d rows_total=%d (was %d)"
        % (stats["ok"], stats["fail"], stats["skipped"], after, before))
    return 0


if __name__ == "__main__":
    sys.exit(main())
