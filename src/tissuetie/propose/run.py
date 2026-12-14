import functools
from dataclasses import dataclass, field

import numpy as np

from ..transforms import apply_transform, record_of

from .. import cost, keypoints as kp, polish
from ..offsets import sentence
from ..align import COARSE_KEEP, RANK, coarse_keep, keep_decision, layer_on_tissue, measure, search, strip, tissue_residual
from ..pyramid import Pyramid
from ..tissue import TissueMask
from . import density, elastic
from . import image_features as feat
from . import supplied as sup
from .base import Candidate, Reference
from .footprint import ORIENTATION_TEXT, coarse_candidates
from .nucleus_density import REPORT, SELECT

apply = apply_transform
CROSS_CHECK_POINTS = 2000


@dataclass
class Task:
    pyr: Pyramid
    tissue: TissueMask
    layer_xy: np.ndarray
    nuclei_xy: np.ndarray | None
    start: dict
    start_source: str
    pairing: str
    unit: str
    settings: object
    seed: int = 0
    scales: tuple = (1.0,)
    search: bool = True
    reference: Reference | None = None
    supplied: sup.Supplied | None = None
    elastic: bool = True
    pixel_size_confirmed: bool = False
    allow_warp: bool = True
    notes: list = field(default_factory=list)

    @functools.cached_property
    def layer_sample(self) -> np.ndarray:
        xy = self.layer_xy
        if len(xy) > kp.COVER_SAMPLE:
            xy = xy[np.random.default_rng(0).choice(len(xy), kp.COVER_SAMPLE, replace=False)]
        return xy

    @property
    def landmarks(self) -> bool:
        return self.unit == "cells" and self.pairing == "same_section"

    @property
    def may_replace(self) -> bool:
        return bool(self.search and self.start_source in ("supplied", "fit"))

    @property
    def report_part(self) -> int | None:
        return REPORT if self.may_replace or self.start_source == "fit" else None

    @property
    def limit_um(self) -> float:
        return float(self.settings.tissue_residual_um)

    @property
    def the_reference(self) -> Reference | None:
        return self.reference or (self.supplied.reference if self.supplied else None)


def _measure(t: Task, rec: dict, **kw) -> dict:
    nuc = None if t.nuclei_xy is None else apply(rec, t.nuclei_xy)
    return measure(t.pyr if t.landmarks else None, apply(rec, t.layer_xy), nuc, t.tissue, pairing=t.pairing,
                   unit=t.unit, settings=t.settings, seed=t.seed, **kw)


def _result_from_keypoints(t: Task, rec: dict, read: dict, part: int | None) -> dict:
    tissue = tissue_residual(apply(rec, t.layer_xy), t.tissue)
    on = layer_on_tissue(tissue, t.settings, t.tissue)
    tier, reason = read["tier"], read["reason"]
    conflicts = ["scale_conflict"] if (read.get("scale") or {}).get("refused") else []
    cautions = list(read.get("cautions") or [])
    if on["measured"] and not on["outline_ok"]:
        cautions.append(sentence(f"the layer's outline lies {on['outline_p90_um']:g} um outside the H&E tissue and the check "
                                 f"allows {on['outline_limit_um']:g} um; the check did not separate placed-right from displaced "
                                 "sections on real Visium data and sets no tier"))
    if tier != "pending" and on["measured"] and not on["ok"]:
        tier = "pending"
        conflicts.append("footprint_conflict")
        reason = sentence(f"the layer's footprint disagrees with the H&E tissue: {on['share_on_tissue']:.2f} of its points on "
                          f"tissue (needs {on['share_on_tissue_min']:g})")
    fp = read["footprint"] or {}
    verified = sentence(f"the reference image and the H&E agree to {read['unseen_p90_um']:g} um (90th percentile of matches the "
                        f"fit did not see); the layer's frame is as declared by the vendor, and its outline lies within "
                        f"{fp.get('p90_um', 'n/a')} um of the area the matches cover and within "
                        f"{on.get('outline_p90_um', 'n/a')} um of the H&E tissue")
    return {"tier": tier, "conflicts": conflicts if tier == "pending" else [], "residual_p90_um": read["unseen_p90_um"],
            "n_landmarks": read["n_unseen"], "landmarks": "image keypoints", "censored": None, "nucleus": None, "cells": None,
            "tissue": tissue, "marginal": read["marginal"],
            "uncertainty": {"landmarks": "image keypoints", "windows": read["n_windows"], "level": kp.BOOT_LEVEL,
                            "p90_interval_um": read["p90_interval_um"], "block_windows": 4},
            "measurement": {"windows": "report" if part == REPORT else "unseen", "route": "image keypoints",
                            "covered_share": read["covered_share"], "passed_share": read["passed_share"],
                            "registration_error_um": {"p90": read["unseen_p90_um"], "median": read["unseen_median_um"],
                                                      "p90_interval": read["p90_interval_um"]},
                            "layer_footprint": {"against_matches": read["footprint"], "against_tissue": on},
                            "implied_frame": read["scale"], "window_map": read.get("window_map"), "reason": reason, "verified": verified,
                            "cautions": cautions,
                            "limits_um": {"tissue_level": t.limit_um, "footprint_caution": fp.get("limit_um")},
                            "needs": {"covered_share": float(getattr(t.settings, "covered_share_min", kp.COVERED_SHARE_MIN)),
                                      "passed_share": kp.PASSED_SHARE_MIN},
                            "not_verified": "This tier verifies the registration of the H&E image to the layer's own image, "
                                            "not where the layer's points sit in that image."}}


def _transform_gap(a: dict, b: dict, xy: np.ndarray, seed: int = 0) -> tuple[float, float]:
    if len(xy) > CROSS_CHECK_POINTS:
        xy = xy[np.random.default_rng(seed).choice(len(xy), CROSS_CHECK_POINTS, replace=False)]
    d = np.hypot(*(apply(a, xy) - apply(b, xy)).T)
    return float(np.median(d)), float(np.percentile(d, 90))


def _check(source: str, kind: str, n: int, median: float, p90: float, limit: float) -> dict:
    return {"source": source, "kind": kind, "n": int(n), "median_um": round(median, 2), "p90_um": round(p90, 2),
            "limit_um": limit, "flag": bool(median > limit)}


def _cross_checks(t: Task, final: dict, corr: list, explorer: list, keypoint_read: dict | None) -> list:
    out = []
    for c in corr:
        d = np.hypot(*(apply(final, c.layer_um) - c.image_um).T)
        out.append(_check(c.name, "placements", len(d), float(np.median(d)), float(np.percentile(d, 90)), t.limit_um))
    if explorer:
        best = min(explorer, key=lambda c: _transform_gap(final, c.transform, t.layer_xy)[0])
        med, p90 = _transform_gap(final, best.transform, t.layer_xy)
        out.append(_check(best.name, "transform", min(len(t.layer_xy), CROSS_CHECK_POINTS), med, p90, t.limit_um))
    if keypoint_read and keypoint_read["measured"]:
        out.append({**_check("image_keypoints", "unseen_matches", keypoint_read["n_unseen"],
                             keypoint_read["unseen_median_um"], keypoint_read["unseen_p90_um"], t.limit_um),
                    "flag": bool(keypoint_read["unseen_p90_um"] > t.limit_um)})
    return out


def _chain(name: str, roots: dict) -> str:
    root = name.split("+")[0]
    first = roots.get(root, "nucleus_density" if root == "start" else "footprint")
    return first if "+" not in name or first == "nucleus_density" else f"{first}>nucleus_density"


def _describe(c: Candidate, read: dict | None = None) -> dict:
    out = c.describe()
    if read is not None:
        out["keypoints"] = kp.public(read)
        out["tier"], out["residual_p90_um"] = read["tier"], read["unseen_p90_um"]
    return out


def _review(result: dict, transform: dict, checks: list) -> list:
    out = []
    if result.get("tier") == "pending":
        out.append("pending")
    out.extend(c for c in result.get("conflicts") or [] if c not in out)
    if result.get("marginal"):
        out.append("marginal")
    if (record_of(transform).get("warp") or {}).get("fitted", {}).get("large_warp"):
        out.append("large_warp")
    if any(c["flag"] for c in checks):
        out.append("disagreement")
    m = result.get("measurement") or {}
    if "cross_check_disagrees" in (m.get("flags") or []):
        out.append("cross_check_disagrees")
    if (m.get("implied_frame") or {}).get("flag"):
        out.append("pixel_size")
    if m.get("cautions"):
        out.append("caution")
    return out


def _read(t: Task, record: dict, evidence, cons: kp.Consensus, part: int | None = REPORT) -> dict:
    with cost.stage("keypoint_read"):
        return kp.read(record, evidence, cons, limit_um=t.limit_um, seed=t.seed, layer_points=t.layer_sample, part=part,
                       pixel_size_confirmed=t.pixel_size_confirmed,
                       covered_min=float(getattr(t.settings, "covered_share_min", kp.COVERED_SHARE_MIN)),
                       passed_min=float(getattr(t.settings, "passed_share_min", kp.PASSED_SHARE_MIN)))


def _consensus_for(matches, cands: list):
    usable = [c for c in cands if c.proposer == "image_features"]
    if matches is None or not usable:
        return None, None
    anchor = max(usable, key=lambda c: (c.evidence["n_inliers"], -c.evidence["fit_residual_p90_um"]))
    return kp.consensus(matches, anchor.transform), anchor


def _all_member(c: sup.Correspondences) -> kp.Consensus:
    colour = c.colour
    return kp.Consensus(colour == 0, colour == 1, 0.0, int((colour == 0).sum()), int((colour == 1).sum()), 0.0)


def _footprint(t: Task) -> list[Candidate]:
    out = []
    for c in coarse_candidates(t.layer_xy, t.tissue, t.start, t.scales)[:COARSE_KEEP]:
        out.append(Candidate(name=c["name"], proposer="footprint", family=c["family"],
                             method=f"Footprint overlap with the tissue mask, orientation {ORIENTATION_TEXT[c['orientation']]}, "
                                    f"scale {c['scale']:g}, overlap {c['coarse_iou']:.2f}",
                             fitted_on="the whole footprint", transform=c["transform"],
                             evidence={"coarse_iou": c["coarse_iou"], "coarse_um": c["coarse_um"]}))
    return out


def run(t: Task) -> dict:
    """Step 3 for one section and layer: the residual check of the start frame, then every proposer's candidates, each
    measured on windows it was not fitted to, and a candidate kept only when its tier is higher and its residual lower
    beyond bootstrap noise (`align.search`'s rules with nucleus landmarks, `keypoints.beats` with image keypoints)."""
    decides = t.may_replace and t.pairing in ("same_section", "serial_section") and t.unit not in ("regions", "bulk")
    with cost.stage("first_measure"):
        first = strip(_measure(t, t.start, settle=True, part=SELECT if decides else t.report_part))
    s = t.supplied
    out = {"first": first, "gate": first, "transform": t.start, "result": first, "kept": False, "proposer": None, "candidates": [],
           "search": None, "keypoints": None, "cross_checks": [], "needs_review": [], "source": t.start_source,
           "reference_image": s.reference_info if s and s.reference_info else None,
           "notes": list(t.notes) + (list(s.notes) if s else []), "evidence": {}}
    if t.pairing not in ("same_section", "serial_section") or t.unit in ("regions", "bulk"):
        out.pop("gate")
        return out
    cands, matches, explorer, corr = [], None, [], []
    if s is not None:
        if s.explorer is not None and s.fixed_um_per_px:
            explorer = sup.explorer_candidates(s.explorer, s.fixed_um_per_px, t.pyr.um_per_px)
        corr = list(s.correspondences)
    ref = t.the_reference
    if ref is not None:
        if not feat.available():
            out["notes"].append("opencv is not installed: the reference image was not matched")
        else:
            matches = feat.match(ref, t.pyr, scales=t.scales)
            if matches is None:
                out["notes"].append("no image features matched between the reference and the H&E")
            else:
                if matches.reference_um_per_px:
                    ref.um_per_px = matches.reference_um_per_px
                    out["notes"].append(f"the reference pixel size is {matches.reference_um_per_px:.4g} um per pixel, estimated from "
                                        "the match of the reference to the H&E; the placement is measured like any other.")
                cands += feat.fit_candidates(matches, t.seed)
                out["evidence"]["image_features"] = matches.describe()
    for c in corr:
        k = sup.correspondence_candidate(c, t.seed)
        if k is not None:
            cands.append(k)
    cands += explorer
    after = []
    if t.landmarks:
        read = _landmark_path(t, out, cands, matches, after)
    else:
        read = _keypoint_path(t, out, cands, matches, corr, after)
    if decides:
        _publish(t, out, after)
    out.pop("gate", None)
    out["cross_checks"] = _cross_checks(t, out["transform"], corr, explorer, read)
    out["needs_review"] = _review(out["result"], out["transform"], out["cross_checks"])
    if out.get("proposed_unverified") and out["result"].get("tier") == "pending":
        out["needs_review"].append("proposed_unverified")
    return out


def _publish(t: Task, out: dict, after: list) -> None:
    rec = out["transform"]
    changed = record_of(rec) != record_of(t.start)
    published = out.pop("_published", False)
    if published:
        result = out["result"]
    elif changed:
        result = strip(_on(t, rec, REPORT))
        result["tissue"] = tissue_residual(apply(rec, t.layer_xy), t.tissue)
    else:
        result = strip(_measure(t, rec, settle=True, part=REPORT))
    for step in after:
        step(result)
    out["result"] = result
    out["first"] = strip(_measure(t, t.start, settle=True, part=REPORT)) if changed or published else result
    if out.get("proposed_unverified") and result.get("tier") != "pending":
        out.pop("proposed_unverified")


def _on(t: Task, rec: dict, part: int) -> dict:
    return _measure(t, rec, part=part, outline=False, settle=True)


def _elastic_possible(t: Task, out: dict) -> bool:
    return bool(t.elastic and t.allow_warp and t.may_replace and t.the_reference is not None and elastic.available()
                and not record_of(out["transform"]).get("warp"))


def _elastic_candidate(t: Task, out: dict, matches) -> Candidate | None:
    ref = t.the_reference
    if not _elastic_possible(t, out):
        return None
    try:
        with cost.stage("elastic"):
            cand, info = elastic.refine(ref, t.pyr, t.tissue, out["transform"],
                                        invert=bool(matches is not None and matches.polarity == "inverted"),
                                        layer_xy=t.layer_xy, seed=t.seed)
    except (RuntimeError, ValueError) as exc:
        out["evidence"]["elastic"] = {"refused": str(exc)[:200]}
        return None
    out["evidence"]["elastic"] = info
    return cand


def _polish_step(t: Task, out: dict) -> None:
    if not (t.may_replace and t.landmarks):
        return
    with cost.stage("polish"):
        done = polish.polish(t.pyr, t.tissue, t.layer_xy, t.nuclei_xy, out["transform"], settings=t.settings,
                             pairing=t.pairing, unit=t.unit, seed=t.seed, report=False)
    if done is None:
        return
    out.update(transform=done["transform"], polished=True)
    out["evidence"]["polish"] = done["polish"]


def _density_applies(t: Task, out: dict, cands: list) -> bool:
    if not density.REGISTERED or not t.may_replace or out["gate"]["tier"] == "nucleus_verified":
        return False
    if t.start_source == "supplied" and out["gate"]["tier"] in (None, "pending"):
        return True
    return not any(c.proposer == "image_features" for c in cands)


def _landmark_path(t: Task, out: dict, cands: list, matches, after: list) -> dict | None:
    if _density_applies(t, out, cands):
        found, info = density.candidates(t.pyr, t.tissue, t.nuclei_xy if t.nuclei_xy is not None else t.layer_xy, t.start,
                                         start_supplied=t.start_source == "supplied", seed=t.seed)
        cands += found
        out["evidence"]["density"] = info
    roots = {c.name: c.proposer for c in cands}
    first = out["gate"]
    out["candidates"] = [_describe(c) for c in cands]
    if t.may_replace and first["tier"] != "nucleus_verified":
        extra = [(c.name, c.family, c.transform) for c in cands]
        supplied = t.start_source == "supplied"
        contradicted = None
        if supplied and first["tier"] in (None, "pending"):
            cons, anchor = _consensus_for(matches, cands)
            if cons is not None:
                seen = _read(t, t.start, matches, cons)
                if seen["measured"] and seen["unseen_p90_um"] > t.limit_um:
                    supplied = False
                    contradicted = (f"the supplied frame was set aside: the image keypoints held out from every fit place it "
                                    f"{seen['unseen_p90_um']:.1f} um at the 90th percentile, beyond the {t.limit_um:g} um "
                                    f"tissue limit ({seen['n_unseen']} matches)")
        with cost.stage("search"):
            found = search(t.pyr, t.tissue, t.layer_xy, t.nuclei_xy, t.start, first["tier"], settings=t.settings,
                           pairing=t.pairing, unit=t.unit, seed=t.seed, scales=t.scales, extra_seeds=extra, allow_warp=t.allow_warp,
                           start_supplied=supplied, report=False)
        out["search"] = {k: v for k, v in found.items() if k not in ("transform", "result", "finish")}
        if found.get("finish") is not None:
            def finish(result, found=found):
                found["finish"](result)
                for key in ("no_fit", "choice_rule"):
                    if key in found:
                        out["search"][key] = found[key]
                if found.get("proposed_unverified"):
                    out["proposed_unverified"] = True

            after.append(finish)
        if contradicted is not None:
            out["search"]["supplied_set_aside"] = {"cause": "image keypoint cross-check", "reason": contradicted}

            def prefix(result, contradicted=contradicted):
                if out.get("proposed_unverified") and found["kept"]:
                    m = result.get("measurement") or {}
                    m["reason"] = sentence(contradicted, m.get("reason"))
                    result["measurement"] = m

            after.append(prefix)
        if not found["kept"] and found.get("no_fit"):
            def no_fit(result, said=found["no_fit"]):
                m = result.get("measurement") or {}
                m["reason"] = sentence(m.get("reason"), said)
                result["measurement"] = m

            after.append(no_fit)
        if found["kept"]:
            out.update(kept=True, transform=found["transform"], source="fit", proposer=_chain(found["chosen"], roots))
    _polish_step(t, out)
    if _elastic_possible(t, out) and _on(t, out["transform"], SELECT)["tier"] != "nucleus_verified":
        cand = _elastic_candidate(t, out, matches)
        if cand is not None:
            best = _on(t, out["transform"], SELECT)
            chosen = _on(t, cand.transform, SELECT)
            keep, gain, steady = keep_decision(best, chosen, t.seed)
            out["candidates"].append(_describe(cand) | {"tier": chosen["tier"], "residual_p90_um": chosen["residual_p90_um"],
                                                        "improvement": {**gain, "shares_not_lower": steady}})
            if keep:
                out.update(kept=True, transform=cand.transform, source="fit",
                           proposer=f"{out['proposer']}>elastic" if out["proposer"] else "elastic")
    read = None
    cons, anchor = _consensus_for(matches, cands)
    if cons is not None:
        read = _read(t, out["transform"], matches, cons)
        start = _read(t, t.start, matches, cons)
        out["keypoints"] = {"n_matches": int(len(matches.layer_um)), "anchor": anchor.name,
                            "tolerance_um": round(cons.tolerance_um, 2), "kept": kp.public(read),
                            "start": kp.public(start)}
    return read


def _evidence(t: Task, cands: list, matches, corr: list):
    cons, anchor = _consensus_for(matches, cands)
    if cons is not None:
        return matches, cons, f"image features ({anchor.name})"
    for c in corr:
        cons = _all_member(c)
        if (cons.unseen.sum() >= kp.MIN_KEYPOINTS):
            return c, cons, f"supplied {c.name}"
    return None, None, None


def _judge(t: Task, items: list, ev, cons: kp.Consensus) -> tuple[list, list]:
    reads = [(c, _read(t, c.transform, ev, cons, SELECT)) for c in items]
    eligible = lambda r: r["passed_share"] >= kp.PASSED_SHARE_MIN and r["covered_share"] >= kp.RANK_COVERED_MIN
    ranked = sorted((x for x in reads if x[1]["measured"]),
                    key=lambda x: (not eligible(x[1]), x[1]["unseen_p90_um"], -RANK.get(x[1]["tier"], 0)))
    return reads, ranked


def _keypoint_path(t: Task, out: dict, cands: list, matches, corr: list, after: list) -> dict | None:
    ev, cons, name = _evidence(t, cands, matches, corr)
    items = cands + (_footprint(t) if t.may_replace else [])
    if ev is None:
        out["candidates"] = [_describe(c) for c in items]
        if t.may_replace:
            current_tier = out["gate"]["tier"]
            for c in items:
                if c.proposer != "footprint":
                    continue
                r = strip(_measure(t, c.transform, part=SELECT))
                out["candidates"][items.index(c)] |= {"tier": r["tier"], "residual_p90_um": r["residual_p90_um"]}
                if RANK.get(r["tier"], 0) > RANK.get(current_tier, 0) and current_tier in (None, "pending"):
                    out.update(kept=True, transform=c.transform, source="fit", proposer=c.proposer)
                    current_tier = r["tier"]
            first_fp = next((c for c in items if c.proposer == "footprint"), None)
            if not out["kept"] and first_fp is not None and record_of(first_fp.transform) != record_of(t.start) \
                    and out["gate"]["tier"] in (None, "pending") and t.start_source != "supplied":
                out.update(kept=True, transform=first_fp.transform, source="fit", proposer=first_fp.proposer,
                           ranking=[{"candidate": c.name, "coarse_iou": c.evidence["coarse_iou"]} for c in items
                                    if c.proposer == "footprint"])

                def proposed(result, first_fp=first_fp):
                    if result["tier"] == "pending":
                        said = (f"no candidate reached a tier; the best-ranked orientation ({first_fp.name}, footprint overlap "
                                f"{first_fp.evidence['coarse_iou']:.2f}) is proposed for review and is not verified")
                        m = result.get("measurement") or {}
                        m["reason"] = sentence(m.get("reason"), said)
                        result["measurement"] = m
                        out["proposed_unverified"] = True

                after.append(proposed)
        return None
    start = _read(t, t.start, ev, cons, SELECT)
    reads, ranked = _judge(t, items if t.may_replace else [], ev, cons)
    out["candidates"] = [_describe(c, r) for c, r in reads]
    current, current_sel = t.start, start
    if ranked:
        best, best_read = ranked[0]
        keep, gain = kp.beats(start, best_read, t.seed, rivals=max(1, len(reads)))
        out["keypoints_decision"] = {"evidence": name, "best": best.name, "improvement": gain, "kept": bool(keep),
                                     "windows": "select"}
        if keep:
            current, current_sel = best.transform, best_read
            out.update(kept=True, transform=best.transform, source="fit", proposer=best.proposer)
    if t.may_replace and current_sel["tier"] != "tissue_verified":
        out["transform"] = current
        cand = _elastic_candidate(t, out, matches)
        if cand is not None:
            read = _read(t, cand.transform, ev, cons, SELECT)
            keep, gain = kp.beats(current_sel, read, t.seed)
            out["candidates"].append(_describe(cand, read) | {"improvement": gain})
            if keep:
                current, current_sel = cand.transform, read
                out.update(kept=True, transform=cand.transform, source="fit",
                           proposer=f"{out['proposer']}>elastic" if out["proposer"] else "elastic")
    out["transform"] = current
    part = t.report_part if t.report_part is not None else kp.HELD_OUT
    final = _read(t, current, ev, cons, part)
    first = _read(t, t.start, ev, cons, part)
    if final["measured"]:
        out["result"] = _result_from_keypoints(t, current, final, part)
        out["_published"] = True
    out["keypoints"] = {"evidence": name, "n_fit": final["n_fit"], "tolerance_um": round(cons.tolerance_um, 2),
                        "kept": kp.public(final), "start": kp.public(first)}
    return final
