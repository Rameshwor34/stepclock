"""Controlled head/fixed-camera comparison on paired, synchronised development videos."""
from .exam import _inside
from .metrics.edges import score
from .repeats import row, to_path
from .steps.model import StepModel


def camera_gap(work, job, head, fixed, rounds):
    """Train each direction independently. No weights are saved or used by the product."""
    store = work.store
    sheet = store.job(job)
    videos = [store.video(i) for i in (head, fixed)]
    if [v["camera"] for v in videos] != ["head", "fixed"]:
        raise ValueError("supply the head camera video first and the fixed video second")
    if len({(v["factory"], v["worker"]) for v in videos}) != 1:
        raise ValueError("paired videos must be the same job and participant at the same site")
    blocks = {}
    for part in ("learn", "tune"):
        labels = [[r for _, r in store.repeats(v, job, split=part, approved=1, source="person")]
                  for v in (head, fixed)]
        if not labels[0] or len(labels[0]) != len(labels[1]):
            raise ValueError(f"both views need the same number of hand-labelled {part} repeats")
        for a, b in zip(*labels):
            if max(abs(a.start - b.start), abs(a.end - b.end)) > .5 or a.kind != b.kind:
                raise ValueError(f"synchronise the two views and check the {part} labels")
        blocks[part] = labels
    if max(rs[-1].end for rs in blocks["learn"]) > min(rs[0].start for rs in blocks["tune"]):
        raise ValueError("tuning must follow learning in both views")
    if any(len([r for r in rs if r.kind == "normal"]) < 2 for rs in blocks["tune"]):
        raise ValueError("at least two normal tuning repeats are required per view")
    if rounds < 1:
        raise ValueError("rounds must be positive")
    features = [work.x(head), work.x(fixed)]
    output = {}
    for i, video in enumerate(videos):
        learn = blocks["learn"][i]
        end = row(learn[-1].end)
        net = StepModel.train([(features[i][:end], to_path(learn, end))], len(sheet.steps),
                              sheet.required, rounds=rounds, dev=work.dev)
        results = {}
        for label, j in (("same_view", i), ("other_view", 1 - i)):
            truth = blocks["tune"][j]
            results[label] = score(_inside(net.repeats(features[j]), truth), truth)
        results["edge_gap_s"] = (results["other_view"]["edge_median"]
                                 - results["same_view"]["edge_median"])
        output[video["camera"]] = results
    return output
