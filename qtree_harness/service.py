"""Small typed service atop the existing authenticated, project-scoped flow endpoint."""

from .core import VERSION, Harness, engine_config
from .live import connect
from .registry import Registry, keys
from .releases import Releases, channel, latest, shipped


def catalog(directory, kind):
    history = Releases(directory).history()
    approved = shipped() if kind == "qualified" else {}
    recipes = Registry().items
    for k, event in latest(history).items():
        approved.pop(k, None)
        recipes[k] = event["body"]["recipe"]
    approved.update(channel(history, kind))
    return Registry(recipes.values()), approved


def plan(directory, request, project, rid, save):
    keys(request, ["category", "inputs"], ["workflow", "workers", "channel"])
    recipe = request.get("workflow")
    if recipe is not None and (not isinstance(recipe, str) or not recipe):
        raise ValueError("Expected a versioned workflow")
    registry, releases = catalog(directory, request.get("channel", "qualified"))
    kwargs = dict(registry=registry, releases=releases)
    if "workers" in request:
        # Client requests cannot supply parents, prices, credentials or resource metadata.
        h = connect(directory, request["workers"], **kwargs)
    else:
        h = Harness(directory, **kwargs)
    return h.plan(
        request["category"],
        request["inputs"],
        explicit=recipe,
        project=project,
        service=True,
        rid=rid,
        save=save,
    )


def config(directory, ctx):
    if ctx.get("harness") != VERSION or ctx.get("service") != 1:
        raise ValueError("Unknown service ABI")
    if ctx["backend"] == "webos":
        if ctx["settings"].get("parents"):
            raise ValueError("PCC parent attachment is operator-only")
        h = connect(directory, ctx["settings"]["ids"])
    elif ctx["backend"] == "python":
        h = Harness(directory)
    else:
        raise ValueError("Unsupported backend")
    return engine_config(h.workers, h.action)


async def request(op, *, project=None, **kw):
    import team_workflows

    return await team_workflows.call(action=op, project=project, **kw)


async def submit(category, inputs, *, project=None, **options):
    return await request(
        "preview",
        project=project,
        harness=dict(category=category, inputs=inputs, **options),
    )


async def approve(preview):
    return await request(
        "approve",
        rid=preview["rid"],
        project=preview["project"],
        proof=preview["proof"],
    )


async def result(rid, project=None):
    return (await request("status", rid=rid, project=project))["harness"]
