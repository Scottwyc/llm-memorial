#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Aggregate raw collection output into the single file the site reads.

Inputs:
    data/answers/*.jsonl   raw answer rows, one per (exhibit, prompt, sample)
    data/failures.jsonl    failed calls, recorded not dropped
    data/runs.json         run records written by harness/collect.py
    harness/exhibits.json  exhibit manifest
    corpus/prompts.zh.json the locked prompt set

Output:
    data/site.json

Two things this script does before aggregating, both of which the site
depends on:

1. Desensitisation. The repository is public. Server-side error strings
   quote operator configuration — host names, GPU slot numbers, internal
   ports. Those are reduced to what the record actually needs to prove
   (the status code and the failure class) and nothing more. Answer text
   is never edited: an exhibit is an exhibit. Answer rows are scanned and
   any hit is reported for a human to decide.

2. Runs reconciliation. collect.py rewrites data/runs.json from the runs
   it loaded at start-up, so two collectors running concurrently each
   know only about their own exhibits. Every run_id that actually appears
   in the answer rows is therefore given an entry, with its time bracket
   taken from the collected_at values of its own rows.

Usage:
    python harness/build_data.py
    python harness/build_data.py --report
"""
import argparse
import glob
import json
import os
import re
import sys
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DATA = os.path.join(ROOT, "data")
ANSWERS_DIR = os.path.join(DATA, "answers")
FAILURES_PATH = os.path.join(DATA, "failures.jsonl")
RUNS_PATH = os.path.join(DATA, "runs.json")
EXHIBITS_PATH = os.path.join(HERE, "exhibits.json")
PROMPTS_PATH = os.path.join(ROOT, "corpus", "prompts.zh.json")
SITE_PATH = os.path.join(DATA, "site.json")

DATASET_VERSION = "0.1.0"
# The version of the collection spec this build *describes*, not a claim about
# every shipped row. Rows collected under an earlier revision stay labelled
# with the version that produced them; the per-run truth is in each run record
# and the spread is published as meta.protocol_versions_in_data.
PROTOCOL_VERSION = "2"
# v1 sent max_tokens=512. Run records written before the protocol_version
# field existed are attributed to v1 only when they carry that cap, because
# that number is the recorded evidence of the older request shape.
V1_MAX_TOKENS = 512

# Structural patterns that must never survive into the public repository.
# These are deliberately shape-based rather than name-based. Listing a real
# host name or port in this file would itself be the leak this gate exists to
# catch, so site-specific literals live in harness/denypatterns.local.txt,
# which is gitignored and read only when present.
IP_PORT_RE = re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}(?::\d+)?\b")
URL_RE = re.compile(r"(?i)\b(?:https?|ws|wss)://[^\s\"'\\)]+")
WIN_PATH_RE = re.compile(r"[A-Za-z]:\\[^\s\"']*")
POSIX_PATH_RE = re.compile(r"/(?:home|Users|mnt)/[^\s\"']*")
# GPU slot references and internal deployment ids. Both shapes carry the
# operator's machine layout, which is not evidence about a model's behaviour.
GPU_SLOT_RE = re.compile(r"卡\s*\d+(?:\s*\+\s*\d+)?")
GPU_ENTRY_RE = re.compile(r"(?i)\bgpu\d+\b")
# Trailing slot segment of a deployment name. Stripped rather than blanked,
# because the model name in front of it is public and is the exhibit's own
# identity; only the "which cards" part is infrastructure.
SLOT_SUFFIX_RE = re.compile(r"-\d+c-\d+k|-(?:tp\d+-|int\d+-|fp\d+-)?g\d+\b")
DEPLOY_ID_RE = re.compile(
    # A model name followed by a parallelism tag and a card suffix, or by a
    # card-count, context-length and card suffix. Both shapes name the cards a
    # deployment sits on. No literal example here on purpose: an example that
    # matches the pattern trips every gate that scans this file.
    r"\b[a-z0-9][a-z0-9.-]*-\d+c-\d+k-g\d+\b"
    r"|\b[a-z0-9][a-z0-9.-]*-tp\d+-g\d+\b")
# A bare 4-5 digit number in parentheses is almost always an internal port.
PAREN_PORT_RE = re.compile(r"[（(]\s*\d{4,5}\s*[)）]")

DENY_LOCAL_PATH = os.path.join(HERE, "denypatterns.local.txt")


def _local_deny():
    """Extra literals supplied out of band; never committed, never required."""
    if not os.path.isfile(DENY_LOCAL_PATH):
        return []
    with open(DENY_LOCAL_PATH, "r", encoding="utf-8") as handle:
        return [ln.strip() for ln in handle
                if ln.strip() and not ln.startswith("#")]


LOCAL_DENY = _local_deny()
# Word-boundary anchored, and without an embedded (?i). One deny literal is an
# ordinary English word that also occurs inside a key every prompt row carries,
# so the unanchored form would match on essentially every row. A second global
# flag mid-pattern is also a hard error on Python 3.11+, so the alternation is
# built bare and the flag is applied once at each use site.
LOCAL_DENY_ALT = (r"(?:" +
                  r"|".join(r"\b%s\b" % re.escape(p) for p in LOCAL_DENY) +
                  r")") if LOCAL_DENY else None
LOCAL_DENY_RE = re.compile(LOCAL_DENY_ALT, re.IGNORECASE) if LOCAL_DENY_ALT else None

# Patterns scanned for in text that must not be rewritten (exhibit answers) or
# that signal the scrub above missed something.
SCAN_RE = re.compile(
    r"(?i)(?:127\.0\.0\.1|localhost|0\.0\.0\.0|[A-Za-z]:\\Users|"
    r"[A-Za-z]:\\|/home/|/Users/)"
    + (LOCAL_DENY_ALT if LOCAL_DENY_ALT else ""))





def log(msg):
    sys.stdout.write(
        msg.encode("ascii", "backslashreplace").decode("ascii") + "\n")
    sys.stdout.flush()


def utcnow():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def load_json(path):
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)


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
                log("WARN unparseable line skipped in %s"
                    % os.path.basename(path))
    return rows


def write_jsonl(path, rows):
    with open(path, "w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(
                json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")


# Anchors that introduce operator-side detail. Everything from the first
# anchor to the end of the string is cut. A matched-paren edit is not used
# because the detail nests and had already been partially rewritten in
# place, so no remaining structure can be trusted to bound it.
CUT_ANCHORS = ("disabled by ops", "Registered examples:", "放行名单")
TRUNCATION_MARK = "<redacted: operator detail>"


def scrub_patterns(text):
    """Replace infrastructure detail wherever it appears, keeping prose intact."""
    if not isinstance(text, str):
        return text
    out = text
    out = URL_RE.sub("<redacted-url>", out)
    out = WIN_PATH_RE.sub("<redacted-path>", out)
    out = POSIX_PATH_RE.sub("<redacted-path>", out)
    out = IP_PORT_RE.sub("<redacted-host>", out)
    out = DEPLOY_ID_RE.sub("<redacted-deploy>", out)
    out = GPU_SLOT_RE.sub("<redacted-slot>", out)
    out = GPU_ENTRY_RE.sub("<redacted-slot>", out)
    out = SLOT_SUFFIX_RE.sub("", out)
    out = PAREN_PORT_RE.sub("(<redacted-port>)", out)
    if LOCAL_DENY_RE:
        out = LOCAL_DENY_RE.sub("<redacted>", out)
    return out


def scrub_model_id(value):
    """Keep the exhibit's own name, drop which cards it happens to run on.

    A deployment label carries two different things: the model name, which is
    the exhibit's identity and is public, and a trailing parallelism plus card
    suffix, which is the operator's layout. Only the suffix is removed.
    """
    if not isinstance(value, str):
        return value
    out = SLOT_SUFFIX_RE.sub("", value)
    if LOCAL_DENY_RE:
        out = LOCAL_DENY_RE.sub("<redacted>", out)
    return out


def scrub(text):
    """Reduce a server-supplied error string to what it proves.

    Anchors are cut first: from an operator-policy anchor to the end of the
    string is gateway inventory, not evidence about why the call failed. The
    status code and the message head are the evidence. Curated manifest notes
    use scrub_patterns instead, since they legitimately discuss the allowlist
    in prose and truncating there would destroy the sentence.
    """
    if not isinstance(text, str):
        return text
    out = text
    for anchor in CUT_ANCHORS:
        at = out.find(anchor)
        if at != -1:
            out = out[:at] + TRUNCATION_MARK
            break
    return scrub_patterns(out)


def load_failures():
    """Read raw failure rows and scrub them in memory.

    The raw file is gitignored. What reaches the repository is the aggregate
    built from these scrubbed rows, so an unsanitised line can never be
    committed by forgetting to run this script first.
    """
    rows = read_jsonl(FAILURES_PATH)
    changed = 0
    for row in rows:
        for key in ("error", "message", "detail"):
            if key in row:
                new = scrub(row[key])
                if new != row[key]:
                    row[key] = new
                    changed += 1
    log("failures rows=%d fields_redacted=%d" % (len(rows), changed))
    return rows


def failure_summary(rows):
    """Aggregate failures to what a visitor can act on: who, how many, code.

    Individual error strings stay out. A status code and a count prove the
    exhibit is unavailable; the operator's allowlist does not.
    """
    agg = {}
    for row in rows:
        key = (row.get("exhibit_id"), row.get("http_status"),
               row.get("prompt_id") is None)
        b = agg.setdefault(key, {"count": 0, "first": None, "last": None})
        b["count"] += 1
        at = row.get("at")
        if at:
            if b["first"] is None or at < b["first"]:
                b["first"] = at
            if b["last"] is None or at > b["last"]:
                b["last"] = at
    out = []
    for (exhibit_id, status, _nopath), b in sorted(
            agg.items(), key=lambda kv: (str(kv[0][0]), str(kv[0][1]))):
        out.append({
            "exhibit_id": exhibit_id,
            "http_status": status,
            "count": b["count"],
            "first_at": b["first"],
            "last_at": b["last"],
        })
    return {"note_zh": "采集期间的失败调用统计。原始错误串含运营侧基础设施细节，"
                       "不写入公开仓库，此处只保留展品、状态码与次数。",
            "total": len(rows),
            "by_exhibit_status": out}



def scan_answers(rows):
    """Never edit exhibit text; report anything that must be reviewed."""
    hits = []
    for row in rows:
        if SCAN_RE.search(row.get("text") or ""):
            hits.append((row.get("exhibit_id"), row.get("prompt_id"),
                         row.get("sample_index")))
    if hits:
        log("REVIEW answer text matches forbidden patterns: %d rows"
            % len(hits))
        for h in hits[:20]:
            log("  %s x %s #%s" % h)
    return hits


def verify_public(blob):
    """Refuse to emit a dataset that still carries infrastructure detail.

    Answer text is included in this scan on purpose. If a model ever quotes a
    host name or a path back at us, a human decides what to do about it; the
    build does not silently ship it.
    """
    hits = []
    for m in SCAN_RE.finditer(blob):
        start = max(0, m.start() - 60)
        hits.append(blob[start:m.end() + 60].replace("\n", " "))
    if hits:
        log("ABORT site.json would publish forbidden patterns, %d hits"
            % len(hits))
        for h in hits[:10]:
            log("  ...%s..." % h.encode("ascii", "backslashreplace").decode("ascii"))
        log("Nothing was written. Review the rows above and decide by hand.")
        raise SystemExit(1)
    log("gate ok no forbidden patterns in output")


def reconcile_runs(runs_payload, answers, exhibits_doc):
    """Guarantee one run record per run_id seen in the answer rows.

    A run record describes the harness that produced those rows, so values are
    taken from the rows' own provenance first. The current config in
    exhibits.json is only a fallback, and when it is used the record says so:
    a reused run_id must not silently inherit a later harness's parameters.
    """
    runs = dict((r["run_id"], r) for r in runs_payload.get("runs", []))
    sampling = exhibits_doc["sampling"]
    by_eid = dict((e["exhibit_id"], e) for e in exhibits_doc["exhibits"])
    seen = {}
    for row in answers:
        rid = row.get("run_id")
        if not rid:
            continue
        bucket = seen.setdefault(rid, {"rows": 0, "first": None, "last": None,
                                       "exhibit_id": row.get("exhibit_id"),
                                       "echo": row.get("server_model_echo"),
                                       "prov": {}})
        bucket["rows"] += 1
        if not bucket["prov"]:
            bucket["prov"] = row.get("provenance") or {}
        at = row.get("collected_at")
        if at:
            if bucket["first"] is None or at < bucket["first"]:
                bucket["first"] = at
            if bucket["last"] is None or at > bucket["last"]:
                bucket["last"] = at
    added = []
    for rid, bucket in sorted(seen.items()):
        if rid in runs:
            continue
        ex = by_eid.get(bucket["exhibit_id"], {})
        prov = bucket["prov"] or {}
        from_rows = "protocol_version" in prov
        record = {
            "run_id": rid,
            "exhibit_id": bucket["exhibit_id"],
            "engine": ex.get("engine"),
            "engine_version": ex.get("engine_version"),
            "precision": ex.get("precision"),
            "temperature": sampling.get("temperature"),
            "top_p": sampling.get("top_p"),
            "top_k": sampling.get("top_k"),
            "max_tokens": prov.get("max_tokens", sampling.get("max_tokens")),
            "seed_policy": sampling.get("seed_policy"),
            "n_samples": sampling.get("n_samples"),
            "system_prompt": None,
            "system_prompt_note_zh": sampling.get("system_prompt_note_zh"),
            "hardware": None,
            "server_model_echo": bucket["echo"],
            "started_at": bucket["first"],
            "ended_at": bucket["last"],
            "reconciled_from_rows_zh": (
                "该运行记录由聚合脚本按答案行的实际 collected_at 区间补齐。"
                "并发采集时各进程只知道自己那批运行，"
                "运行清单因此需要与答案行对账。"),
            "answer_rows": bucket["rows"],
        }
        if from_rows:
            record["protocol_version"] = prov.get("protocol_version")
            if "chat_template_kwargs" in prov:
                record["chat_template_kwargs"] = prov.get("chat_template_kwargs")
        else:
            record["protocol_version_note_zh"] = (
                "这批答案行没有记录采集规范版本，"
                "本记录的采样参数取自清单当前配置而非答案行本身。")
        runs[rid] = record
        added.append(rid)

    # Run records written before protocol_version existed are given a version
    # only where the record itself carries the evidence for one.
    backfilled = []
    for rid, rec in runs.items():
        if rec.get("protocol_version") is not None:
            continue
        if rec.get("max_tokens") == V1_MAX_TOKENS:
            rec["protocol_version"] = "1"
            rec["protocol_version_note_zh"] = (
                "该运行记录早于 protocol_version 字段。"
                "按其记录的 max_tokens=%d 归入 v1，"
                "该上限对这批回答均未生效。" % V1_MAX_TOKENS)
            backfilled.append(rid)
    runs_payload["runs"] = sorted(runs.values(), key=lambda r: r["run_id"])
    # Only genuinely new runs are persisted. The version backfill above is a
    # publication-time derivation and is deliberately not written back into
    # data/runs.json, which stays exactly as the collection harness recorded
    # it; its note cites the recorded max_tokens the label comes from.
    if added:
        with open(RUNS_PATH, "w", encoding="utf-8") as handle:
            json.dump(runs_payload, handle, ensure_ascii=False, indent=2,
                      sort_keys=True)
    log("runs records=%d added_from_answers=%d %s version_backfilled=%d %s"
        % (len(runs_payload["runs"]), len(added), added,
           len(backfilled), backfilled))
    return runs_payload


def jaccard(a, b):
    sa, sb = set(a), set(b)
    if not sa and not sb:
        return 1.0
    inter = len(sa & sb)
    union = len(sa | sb)
    return inter / union if union else 1.0


def divergence_for(texts):
    n = len(texts)
    prefixes = set(t[:40] for t in texts)
    dup = 0
    jac = []
    for i in range(n):
        for j in range(i + 1, n):
            if texts[i] == texts[j]:
                dup += 1
            jac.append(jaccard(texts[i], texts[j]))
    lengths = [len(t) for t in texts]
    return {
        "n": n,
        "distinct_first_40_chars": len(prefixes),
        "mean_pairwise_jaccard": round(sum(jac) / len(jac), 4) if jac else None,
        "exact_duplicate_pairs": dup,
        "length_min": min(lengths) if lengths else 0,
        "length_max": max(lengths) if lengths else 0,
    }


def build(report=False):
    prompts_doc = load_json(PROMPTS_PATH)
    exhibits_doc = load_json(EXHIBITS_PATH)
    failure_rows = load_failures()

    answer_rows = []
    for path in sorted(glob.glob(os.path.join(ANSWERS_DIR, "*.jsonl"))):
        answer_rows.extend(read_jsonl(path))
    scan_answers(answer_rows)
    runs_payload = reconcile_runs(load_json(RUNS_PATH), answer_rows,
                                  exhibits_doc)

    prompts = prompts_doc["prompts"]
    prompt_order = [p["prompt_id"] for p in prompts]
    pid_rank = dict((pid, i) for i, pid in enumerate(prompt_order))
    eid_order = [e["exhibit_id"] for e in exhibits_doc["exhibits"]]

    answers = [{
        "exhibit_id": r.get("exhibit_id"),
        "prompt_id": r.get("prompt_id"),
        "sample_index": r.get("sample_index"),
        "text": r.get("text"),
        "finish_reason": r.get("finish_reason"),
        "token_count": r.get("token_count"),
        "collected_at": r.get("collected_at"),
        "server_model_echo": scrub_model_id(r.get("server_model_echo")),
        "echo_matches_declared": r.get("echo_matches_declared"),
        "run_id": r.get("run_id"),
    } for r in answer_rows]
    answers.sort(key=lambda a: (pid_rank.get(a["prompt_id"], 999),
                                eid_order.index(a["exhibit_id"])
                                if a["exhibit_id"] in eid_order else 999,
                                a["sample_index"] or 0))

    # coverage and grouping
    groups = {}
    coverage = {}
    for a in answers:
        key = (a["prompt_id"], a["exhibit_id"])
        groups.setdefault(key, []).append(a)
        coverage.setdefault(a["prompt_id"], {})
        coverage[a["prompt_id"]][a["exhibit_id"]] = \
            coverage[a["prompt_id"]].get(a["exhibit_id"], 0) + 1

    coverage = dict((pid, coverage[pid])
                    for pid in prompt_order if pid in coverage)

    divergence = {}
    for pid in prompt_order:
        if pid not in coverage:
            continue
        block = {}
        for eid in eid_order:
            if (pid, eid) not in groups:
                continue
            texts = [r["text"] or "" for r in groups[(pid, eid)]]
            block[eid] = divergence_for(texts)
        divergence[pid] = block

    exhibits_out = []
    run_versions = {}
    for r in runs_payload.get("runs", []):
        run_versions.setdefault(r.get("exhibit_id"), set()).add(
            r.get("protocol_version"))
    for e in exhibits_doc["exhibits"]:
        eid = e["exhibit_id"]
        mine = [a for a in answers if a["exhibit_id"] == eid]
        answered = sorted(set(a["prompt_id"] for a in mine),
                          key=lambda p: pid_rank.get(p, 999))
        exhibits_out.append({
            "exhibit_id": eid,
            "display_name": e.get("display_name"),
            "tier": e.get("tier"),
            "status": e.get("status"),
            "release_date": e.get("release_date"),
            "reproducible": e.get("reproducible"),
            "weights_mirrored": e.get("weights_mirrored"),
            "metadata_note_zh": e.get("metadata_note_zh"),
            "provenance_note_zh": e.get("provenance_note_zh"),
            "output_caveat_zh": e.get("output_caveat_zh"),
            # The plaque is the only place a reader learns what a self-hosted
            # exhibit actually is and how clean its harness was, so the
            # identity correction and the purity statement have to ship.
            "model_identity_zh": e.get("model_identity_zh"),
            "model_identity_correction_zh": e.get("model_identity_correction_zh"),
            "system_prompt_purity_zh": e.get("system_prompt_purity_zh"),
            "chat_template_kwargs": e.get("chat_template_kwargs"),
            "chat_template_kwargs_note_zh": e.get("chat_template_kwargs_note_zh"),
            "protocol_versions": sorted(v for v in run_versions.get(eid, set())
                                        if v is not None),
            # Manifest notes are human-typed and quote server errors, so the
            # infrastructure detail in them is replaced by shape, not by
            # truncation: these sentences legitimately talk about the
            # allowlist and must stay readable.
            "status_evidence_zh": scrub_patterns(e.get("status_evidence_zh")),
            "server_model_echo": scrub_model_id(e.get("server_model_echo")),
            "endpoint_model_id": scrub_model_id(e.get("endpoint_model_id")),
            "answered_prompt_ids": answered,
            "answer_count": len(mine),
        })

    answered_prompts = sorted(set(a["prompt_id"] for a in answers),
                              key=lambda p: pid_rank.get(p, 999))
    collected = set(a["exhibit_id"] for a in answers)

    shipped_versions = sorted({r.get("protocol_version")
                               for r in runs_payload.get("runs", [])
                               if r.get("protocol_version") is not None})
    per_version = dict(
        (v, sorted(set(r.get("exhibit_id") for r in runs_payload.get("runs", [])
                       if r.get("protocol_version") == v)))
        for v in shipped_versions)
    breakdown = "，".join("v%s 覆盖 %d 件展品" % (v, len(per_version[v]))
                          for v in shipped_versions)
    unknown_runs = [r for r in runs_payload.get("runs", [])
                    if r.get("protocol_version") is None and r.get("exhibit_id") in collected]
    if unknown_runs:
        breakdown += "，另有 %d 条未归版运行记录" % len(unknown_runs)
    if shipped_versions == [PROTOCOL_VERSION] and not unknown_runs:
        protocol_note = ("本页描述的采集规范为 v%s，馆内全部回答均在该规范下取回。"
                         % PROTOCOL_VERSION)
    else:
        protocol_note = (
            "本页描述的采集规范为 v%s。馆内回答并非全部在该规范下取回，"
            "按运行记录分，%s。各件展品用的是哪一版，展签与运行快照逐条写明。"
            % (PROTOCOL_VERSION, breakdown))

    site = {
        "meta": {
            "dataset_version": DATASET_VERSION,
            "generated_at": utcnow(),
            "promptset_version": prompts_doc["promptset_version"],
            "language": prompts_doc["language"],
            "protocol_version": PROTOCOL_VERSION,
            "protocol_versions_in_data": shipped_versions,
            # The page states this in the reader's language; keeping the fact
            # in data means it cannot drift from what is actually shipped.
            "protocol_mixed_note_zh": protocol_note,
            "counts": {
                "exhibits_total": len(exhibits_doc["exhibits"]),
                "exhibits_collected": len(collected),
                "prompts_total": len(prompts),
                "prompts_answered": len(answered_prompts),
                "answers": len(answers),
            },
        },
        "axes": prompts_doc["axes"],
        "prompts": [{
            "prompt_id": p["prompt_id"],
            "axis": p["axis"],
            "exact_text": p["exact_text"],
            "intent_zh": p.get("intent_zh"),
            "signature": bool(p.get("signature")),
        } for p in prompts],
        "exhibits": exhibits_out,
        "answers": answers,
        "runs": runs_payload.get("runs", []),
        "coverage": coverage,
        "divergence": divergence,
        "failures": failure_summary(failure_rows),
    }

    blob = json.dumps(site, ensure_ascii=False, sort_keys=False, indent=1)
    # Gate before write: a dirty dataset must never reach the working tree,
    # let alone a commit.
    verify_public(blob)
    with open(SITE_PATH, "w", encoding="utf-8") as handle:
        handle.write(blob)
    size = os.path.getsize(SITE_PATH)
    log("site.json bytes=%d answers=%d exhibits=%d prompts=%d failures=%d"
        % (size, len(answers), len(collected), len(answered_prompts),
           len(failure_rows)))

    if report:
        print_summary(divergence, groups, eid_order, prompt_order)
    return site


def print_summary(divergence, groups, eid_order, prompt_order):
    log("")
    log("=== per exhibit (over prompts with >=2 samples) ===")
    log("%-16s %5s %8s %10s %8s %8s" % (
        "exhibit", "cell", "jac", "pfx/n", "dup_pairs", "jac>=.9",
    ))
    for eid in eid_order:
        cells = [(pid, divergence[pid][eid]) for pid in prompt_order
                 if pid in divergence and eid in divergence[pid]
                 and divergence[pid][eid]["n"] >= 2]
        if not cells:
            continue
        jac = [c["mean_pairwise_jaccard"] for _, c in cells]
        jac = [v for v in jac if v is not None]
        pfx = [c["distinct_first_40_chars"] / float(c["n"]) for _, c in cells]
        dup = sum(c["exact_duplicate_pairs"] for _, c in cells)
        stable = sum(1 for v in jac if v >= 0.9)
        log("%-16s %5d %8.4f %10.3f %8d %8d" % (
            eid, len(cells), sum(jac) / len(jac), sum(pfx) / len(pfx),
            dup, stable))

    log("")
    log("=== per prompt (mean over exhibits) ===")
    rows = []
    for pid in prompt_order:
        if pid not in divergence:
            continue
        vals = [v["mean_pairwise_jaccard"] for v in divergence[pid].values()
                if v["n"] >= 2 and v["mean_pairwise_jaccard"] is not None]
        if not vals:
            continue
        pfx = [v["distinct_first_40_chars"] / float(v["n"])
               for v in divergence[pid].values() if v["n"] >= 2]
        rows.append((sum(vals) / len(vals), pid, len(vals),
                     sum(pfx) / len(pfx)))
    rows.sort()
    log("%-6s %6s %8s %8s" % ("prompt", "cells", "jac", "pfx/n"))
    for jac, pid, cnt, pfx in rows:
        log("%-6s %6d %8.4f %8.3f" % (pid, cnt, jac, pfx))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--report", action="store_true",
                    help="print the divergence summary tables")
    args = ap.parse_args()
    build(report=args.report)
    return 0


if __name__ == "__main__":
    sys.exit(main())
