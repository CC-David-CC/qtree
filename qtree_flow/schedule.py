"""Capacity and CC admission share one transaction on the project home."""

from __future__ import annotations

import json
import math
import time
import uuid
from dataclasses import asdict, dataclass, field

from .policies import canonical, digest, integer, number


@dataclass(frozen=True)
class Worker:
    id: str
    slots: int = 1
    host: str = "local"
    processor: str = "local"
    model: str = ""
    capabilities: tuple[str, ...] = ("local",)
    memory: int = 0
    disk: int = 0
    context: int = 0
    checkpoints: tuple[str, ...] = ()
    price: dict = field(default_factory=dict)
    setup_cc: int = 0
    transfer_cc: int = 0
    seconds: float = 1
    quality: float = 0.5
    reliability: float = 0.99
    weight: float = 1
    priority: int = 0

    def __post_init__(self):
        if not self.id or not self.host or not self.capabilities:
            raise ValueError("A worker needs an identity, host and capabilities")
        for n in (
            self.slots,
            self.memory,
            self.disk,
            self.context,
            self.setup_cc,
            self.transfer_cc,
            self.priority,
        ):
            integer(n)
        if any(number(v) > 1 for v in (self.quality, self.reliability)):
            raise ValueError("Worker ratings range from 0 to 1")
        number(self.weight, positive=True)
        number(self.seconds, positive=True)
        for n in self.price.values():
            integer(n)

    def public(self):
        return json.loads(canonical(asdict(self)))

    def handles(self, cap, filters):
        return (
            cap in self.capabilities
            and all(
                filters.get(k, getattr(self, k)) == getattr(self, k)
                for k in ("processor", "model")
            )
            and all(
                getattr(self, k) >= filters.get(k, 0)
                for k in ("memory", "disk", "context")
            )
            and self.id in filters.get("workers", [self.id])
            and self.host in filters.get("hosts", [self.host])
            and self.id not in filters.get("avoid", [])
            and self.host not in filters.get("avoid", [])
            and set(filters.get("requires", [])) <= set(self.capabilities)
        )


def utility(worker, filters, stats, load, capacity, ceiling, seed, weighted):
    attempts = stats["attempts"] if stats else 0
    quality = (worker.quality * 2 + (stats["accepted"] if stats else 0)) / (
        2 + attempts
    )
    reliability = (worker.reliability * 2 + (stats["successful"] if stats else 0)) / (
        2 + attempts
    )
    seconds = (worker.seconds * 2 + (stats["seconds"] if stats else 0)) / (2 + attempts)
    local = filters.get("local")
    hit = local is not None and local in worker.checkpoints
    estimate = (ceiling * 2 + (stats["cc"] if stats else 0)) / (2 + attempts)
    if not hit:
        estimate += worker.setup_cc + worker.transfer_cc
    metrics = dict(
        economy=1 / (1 + math.log1p(estimate)),
        latency=1 / (1 + seconds * (1 + load)),
        throughput=max(0, capacity - load) / (1 + seconds),
        quality=quality,
        reliability=reliability,
        locality=int(hit),
    )
    objective = filters.get("objective", "balanced")
    weights = filters.get("weights") or (
        {objective: 1}
        if objective != "balanced"
        else dict(
            economy=1, latency=1, quality=1, reliability=1, locality=2, throughput=0.25
        )
    )
    score = sum(metrics[k] * v for k, v in weights.items())
    if worker.host == filters.get("affinity"):
        score += 1
    if worker.host == filters.get("anti_affinity"):
        score -= 1
    score += worker.priority
    if weighted:
        # Deterministic exponential race for weighted sampling without replacement.
        u = (1 + int(digest([seed, worker.id])[:13], 16)) / ((1 << 52) + 1)
        score = worker.weight / -math.log(u)
    return score, dict(
        objective=objective,
        score=score,
        expected_cc=estimate,
        cache_hit=hit,
        occupied=load,
        slots=capacity,
        metrics=metrics,
    )


class Scheduler:
    def __init__(self, journal):
        self.j = journal
        self.db = journal.db

    def available(self, pool):
        caps = dict(self.db.execute("SELECT worker,slots FROM capacities"))
        used = dict(
            self.db.execute(
                "SELECT worker,count(*) FROM attempts WHERE state IN ('active','unknown') GROUP BY worker"
            )
        )
        return sum(
            max(0, min(caps.get(w.id, w.slots), w.slots) - used.get(w.id, 0))
            for w in pool
        )

    def rank(self, candidates, action, filters, seed, weighted=False, avoid=()):
        caps = dict(self.db.execute("SELECT worker,slots FROM capacities"))
        busy = {}
        for row in self.db.execute("""SELECT worker,count(*),sum(coalesce(json_extract(resources,'$.memory'),0)),
            sum(coalesce(json_extract(resources,'$.disk'),0)) FROM attempts
            WHERE state IN ('active','unknown') GROUP BY worker"""):
            busy[row[0]] = row[1:]
        items = []
        for w, cost in candidates:
            stats = self.db.execute(
                "SELECT * FROM stats WHERE worker=? AND action=?", (w.id, action)
            ).fetchone()
            load, mem, disk = busy.get(w.id, (0, 0, 0))
            capacity = min(caps.get(w.id, w.slots), w.slots)
            free = (
                load < capacity
                and mem + filters.get("memory", 0) <= w.memory
                and disk + filters.get("disk", 0) <= w.disk
            )
            score, reason = utility(
                w, filters, stats, load, capacity, cost, seed, weighted
            )
            items.append(
                ((free, w.id not in avoid, score, -load, w.id), w, cost, reason)
            )
        return sorted(items, key=lambda entry: entry[0], reverse=True)

    def turn(self, run, node, worker, free):
        """Competing projects and runs take turns. A short expiring ticket cannot strand a slot."""
        rid = run["rid"]
        now = time.time()
        project = run["project"] or "_local"
        db = self.db
        db.execute(
            "DELETE FROM contenders WHERE worker=? AND touched<?", (worker, now - 1)
        )
        priority = run["priority"] + node.get("priority", 0)
        db.execute(
            """INSERT INTO contenders VALUES(?,?,?,?,?,?) ON CONFLICT(worker,rid)
                   DO UPDATE SET touched=excluded.touched,priority=max(priority,excluded.priority)""",
            (worker, rid, project, priority, now, now),
        )
        if not free:
            return False
        first = db.execute(
            """SELECT c.rid FROM contenders c
                 LEFT JOIN turns p ON p.worker=c.worker AND p.kind='project' AND p.id=c.project
                 LEFT JOIN turns r ON r.worker=c.worker AND r.kind='run' AND r.id=c.rid
                 WHERE c.worker=? ORDER BY coalesce(p.last,0),coalesce(r.last,0),c.priority DESC,c.entered,c.rid LIMIT 1""",
            (worker,),
        ).fetchone()[0]
        if first != rid:
            return False
        db.executemany(
            "INSERT OR REPLACE INTO turns VALUES(?,?,?,?)",
            [(worker, "project", project, now), (worker, "run", rid, now)],
        )
        db.execute("DELETE FROM contenders WHERE worker=? AND rid=?", (worker, rid))
        return True

    def reserve(
        self,
        run,
        owner,
        path,
        node,
        inputs,
        candidates,
        limits,
        deadline,
        avoid,
        validation,
    ):
        rid = run["rid"]
        action = node["use"]
        filters = node.get("resources", {})
        with self.j.tx():
            live = self.db.execute("SELECT * FROM runs WHERE rid=?", (rid,)).fetchone()
            if (
                live["owner"] != owner
                or live["requested"]
                or live["state"] != "running"
            ):
                return "control", None
            count = self.db.execute(
                "SELECT count(*) FROM attempts WHERE rid=? AND state='active'", (rid,)
            ).fetchone()[0]
            if count >= live["concurrency"]:
                return "capacity", None
            left = (
                None
                if live["budget"] is None
                else live["budget"] - live["charged"] - live["reserved"]
            )
            for stage, limit in limits.items():
                if limit is None:
                    continue
                data = self.j.node(rid, stage)
                room = limit - data["charged"] - data["reserved"]
                left = room if left is None else min(left, room)
            affordable = [
                (w, c)
                for w, c in candidates
                if (left is None or c <= left) and c <= node.get("max_cc", c)
            ]
            if not affordable:
                # Other active reservations may be released below their maximum.
                if count and any(c <= node.get("max_cc", c) for _, c in candidates):
                    return "capacity", None
                return "budget", None
            ordinal = len(self.j.attempts(rid, path)) + 1
            chosen = self.rank(
                affordable,
                action,
                filters,
                [rid, path, ordinal],
                node.get("select") == "weighted",
                avoid,
            )[0]
            rank, w, cost, reason = chosen
            if not self.turn(run, node, w.id, rank[0]):
                return "unavailable", None
            aid = str(uuid.uuid5(uuid.NAMESPACE_URL, f"qtree/{rid}/{path}/{ordinal}"))
            now = time.time()
            self.db.execute(
                """INSERT INTO attempts(id,rid,path,ordinal,worker,action,state,start,deadline,
                  lease,owner,input_hash,ceiling,scopes,resources,validation)
                  VALUES(?,?,?,?,?,?,'active',?,?,?,?,?,?,?,?,?)""",
                (
                    aid,
                    rid,
                    path,
                    ordinal,
                    w.id,
                    action,
                    now,
                    deadline,
                    now + 30,
                    owner,
                    self.j.artifact(inputs),
                    cost,
                    canonical(list(limits)),
                    canonical(filters),
                    canonical(validation),
                ),
            )
            self.db.execute(
                "UPDATE runs SET reserved=reserved+? WHERE rid=?", (cost, rid)
            )
            self.db.executemany(
                "UPDATE nodes SET reserved=reserved+? WHERE rid=? AND path=?",
                [(cost, rid, stage) for stage in limits],
            )
            self.j.event(
                rid,
                path,
                "dispatch",
                attempt=aid,
                worker=w.id,
                ceiling=cost,
                reason=reason,
            )
            return "active", self.db.execute(
                "SELECT * FROM attempts WHERE id=?", (aid,)
            ).fetchone()
