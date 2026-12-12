"""Conservative ceilings. Unknown data-dependent bounds are explicit, never quoted as free."""

from .spec import FANS, JOINS, SERIAL, resolve


def costs(spec, params, scope):
    def add(values):
        values = list(values)
        return None if None in values else sum(values)

    def cap(value, ceiling):
        if ceiling is None:
            return value
        return ceiling if value is None else min(value, ceiling)

    def times(x, count):
        return 0 if not count else None if x is None else x * count

    def visit(node, env, seen):
        op = node["op"]
        cost = 0

        def child(n):
            return visit(n, env, seen)

        if op == "task":
            copies = node.get(
                "count",
                len(scope["eligible"][node["use"]])
                if node.get("select") in ("all", "eligible")
                else 1,
            )
            price = node.get("max_cc", 0 if node["use"] == "identity" else None)
            cost = times(
                cap(times(price, node.get("retry", 0) + 1), node.get("task_cc")), copies
            )
        elif op in FANS:
            try:
                count = node.get("count")
                if count is None:
                    count = len(resolve(node["items"], env))
                if op == "partition":
                    count = node["parts"]
                cost = times(child(node["body"]), count)
            except (ValueError, TypeError):
                cost = None
        elif op in SERIAL or op in ("parallel", "race", "graph"):
            cost = add(child(x) for x in node["steps"])
        elif op in ("loop", "until", "retry"):
            cost = times(child(node["body"]), node.get("max", node.get("attempts")))
        elif op == "machine":
            # Sum over possible states is a safe bound even for data-dependent cycles.
            cost = times(
                add(child(v["do"]) for v in node["states"].values()), node["max"]
            )
        elif op == "workflow":
            key = node["name"]
            cost = (
                None
                if key in seen
                else visit(spec["workflows"][key], env, seen | {key})
            )
        elif op in JOINS and "using" in node:
            cost = None if op == "reduce" else child(node["using"])
        else:
            cost = add(
                child(node[k])
                for k in ("body", "then", "else", "default", "otherwise", "undo")
                if k in node
            )
            if "cases" in node:
                cost = add([cost, *map(child, node["cases"].values())])
        return cap(cost, node.get("budget_cc"))

    upper = visit(spec["root"], {"params": params}, set())
    return dict(
        upper_cc=cap(upper, spec.get("budget_cc")),
        budget_cc=spec.get("budget_cc"),
        concurrency=scope["limit"],
        rates={w["id"]: w["price"] for w in scope["workers"] if w["price"]},
    )
