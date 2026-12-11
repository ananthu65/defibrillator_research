"""Video rules (Increment 11 onward). Each rule is one small function built from the shared checks.

Registered rules run only when their status in configs/rules.yaml is `approved`; until then they
are reported as pending (D-043). Definitions and failure codes: docs/rule_engine/rules_status.md.
"""
from dataclasses import replace

from rules import checks
from rules.context import MULTIPLE_SHOCKS
from rules.coverage import COVERED, FROZEN_BASIS, LOW_CONFIDENCE_FLAG, REGION_NOT_CHECKED
from rules.outcome import assumed, failed, not_evaluable, passed, unable
from rules.registry import rule

FIRST_TAKEN, FIRST_PLACED, SECOND_TAKEN = "first_paddle_taken", "first_paddle_placed", "second_paddle_taken"
PADDLE_TAKEN_EVENT = {"apical": FIRST_TAKEN, "sternal": SECOND_TAKEN}   # identity under A-027; order by time (D-118)
BOTH_PLACED = "paddles_firmly_on_chest"
BUTTONS = "both_paddle_buttons_pressed"
GEL = "gel_applied"
SHOCK, REMOVAL = "shock_delivered_on_screen", "paddles_removed_after_shock"
APICAL, STERNAL = "apical_paddle_placed", "sternal_paddle_placed"
PLACEMENTS = (APICAL, STERNAL)
PADDLE_REGIONS = ("apical_paddle", "sternal_paddle")   # visibility-only regions (engine.yaml, D-108)
# (zone, per-zone gel event, region carrying its gel status past the 9d gate, placement-zone region) (D-111)
GEL_ZONES = (("apical", "apical_gel_applied", "apical_gel", "apical_zone"),
             ("sternal", "sternal_gel_applied", "sternal_gel", "sternal_zone"))

# Rule-result flags raised here (listed in docs/rule_engine/anomalies.md and output_contract.md)
DERIVED = "derived_placement"              # the result rests on a placement derived from the boxes (D-081, D-088)
PARALLEL = "possible_parallel_placement"   # cause flag: one parallel placement fails R2 and R8 (D-091, D-098)
PLACEMENT_MISSING = "placement_missing"    # R8: a placement is missing while its zone was in view (D-058)
CONTRADICTORY = "contradictory"            # R3/R4: the tags contradict the shock on the screen (D-129)
ONE_ZONE = "one_zone_in_view"              # R8: one placement seen, the other paddle's zone not in view (D-116)
DERIVED_GEL = "derived_gel_application"   # R1: the result rests on a gel application derived from the boxes (D-111)
PLACEMENT_TIME_UNKNOWN = "placement_time_unknown"   # R2, R1: a paddle placement needed to judge the order is unknown (D-118)
TAKE_DEDUCED = "take_order_from_placement"  # R2: the paddle taken first was deduced from its placement (no take tag, D-118)
SECOND_SHOCK = "second_shock_not_ruled_out"  # R5: the screen not in view throughout placement -> removal (D-132)
FLAGS = (DERIVED, PARALLEL, PLACEMENT_MISSING, CONTRADICTORY, ONE_ZONE, DERIVED_GEL, PLACEMENT_TIME_UNKNOWN,
         TAKE_DEDUCED, SECOND_SHOCK)


def _evidence_flags(events):
    """Flags carried by the events a result rests on: derived placement or gel, and the parallel cause flag."""
    flags = []
    for event in events:
        if event.metadata.get("derived_placement"):
            flags.append(DERIVED)
        if event.metadata.get("derived_gel_application"):
            flags.append(DERIVED_GEL)
        if PARALLEL in event.metadata.get("flags", ()):
            flags.append(PARALLEL)
    return tuple(dict.fromkeys(flags))


def _wrong_place(rule_id, code, found, window, reason, *, evidence, uses=(), flags=(), timestamps=None):
    """D-128: a wrong-place (or wrong-time) Fail also claims the step was not done in the right place. That
    absence needs clear evidence over `window`, where a correctly placed occurrence would have had to be: every
    outcome in `found` (a missing-event check over the window) covered and failing, so the region was visible
    throughout and nothing was seen with low confidence. Otherwise Unable to Verify, flagged
    correct_occurrence_unseen, naming the window."""
    where = f"from {window[0]:g} s to {window[1]:g} s"
    unseen = [m for m in found if not (m.coverage.status == COVERED and m.outcome == "fail")]
    if not unseen:
        return failed(rule_id, code, f"{reason}; none in the right place, although it was in view {where} (D-128)",
                      evidence=evidence, uses=(*uses, *found), flags=flags, timestamps=timestamps)
    why = ", ".join(f"{m.coverage.scope or m.event_name}: "
                    f"{'seen with low confidence' if LOW_CONFIDENCE_FLAG in m.flags else m.coverage.status}"
                    for m in unseen)
    low = tuple(dict.fromkeys(i for m in found for i in m.low_confidence_event_ids))
    return unable(rule_id, f"{reason}, but a correctly placed one may have been missed: not clearly in view {where} "
                  f"({why}) (D-128)", evidence=tuple(evidence) + low, uses=(*uses, *found),
                  flags=(*flags, checks.CORRECT_UNSEEN),
                  timestamps={**(timestamps or {}), "unseen_window_start": window[0], "unseen_window_end": window[1]})


def _pass_needs(rule_id, result, found, window, what):
    """D-132 (extends D-130): a Pass that also claims something did NOT happen needs that window in view: every
    outcome in `found` (a missing-event check over the window) covered and failing. Otherwise Unable to Verify,
    flagged correct_occurrence_unseen, naming the window. An uncertain result never becomes a Pass."""
    if result.kind != "pass_direct" or window is None:
        return result
    unseen = [m for m in found if not (m.coverage.status == COVERED and m.outcome == "fail")]
    if not unseen:
        return result
    if all(m.coverage.basis == FROZEN_BASIS for m in unseen):   # D-138: the region is frozen, so not checked
        return replace(result, reason=f"{result.reason}; whether {what} happened is not checked: the region is "
                       "frozen (D-138)", flags=tuple(dict.fromkeys((*result.flags, REGION_NOT_CHECKED))))
    where = f"from {window[0]:g} s to {window[1]:g} s"
    why = ", ".join(f"{m.coverage.scope or m.event_name}: "
                    f"{'seen with low confidence' if LOW_CONFIDENCE_FLAG in m.flags else m.coverage.status}"
                    for m in unseen)
    low = tuple(dict.fromkeys(i for m in found for i in m.low_confidence_event_ids))
    return unable(rule_id, f"{result.reason}; but {what} can't be ruled out: not clearly in view {where} ({why}) "
                  "(D-132)", evidence=tuple(result.evidence) + low, uses=tuple(found),
                  flags=(*result.flags, checks.CORRECT_UNSEEN),
                  timestamps={**result.timestamps, "unseen_window_start": window[0], "unseen_window_end": window[1]})


def _ordered(start, end):
    return (min(start, end), max(start, end))


def _region_less(ctx, event_name, window):
    """An event governed by no region (paddles_firmly_on_chest, paddles_removed_after_shock, first_paddle_placed)
    could be in either placement zone: its absence over the window needs both zones in view and no low-confidence
    detection of it (D-128)."""
    return [ctx.coverage.region_missing(region, event_name, window) for region in ("apical_zone", "sternal_zone")]


def _gel_seen_absent(ctx, window):
    """R1: gel could have been seen on both zones over the window (the zones' visibility, A-026)."""
    return [ctx.coverage.region_missing(region, name, window)
            for _, event, _, region in GEL_ZONES for name in (GEL, event)]


def _shock_contradicts(ctx, definition, rule_id, what, tag, shock):
    """D-129: the proposal fails R3 and R4 only when "the approved inference conditions are not satisfied". With
    the shock confirmed on the screen (an inference source, D-102), a tag placing the step after it, or before
    the placement, contradicts the shock: Unable to Verify, flagged contradictory."""
    if not shock.present or SHOCK not in _inference_sources(ctx, definition, rule_id):
        return None
    return unable(rule_id, f"{what}; but the shock on the screen at {shock.time:g} s shows the step was done "
                  "correctly (D-102): the evidence contradicts itself (D-129)", evidence=(tag.event_id, shock.event_id),
                  flags=(CONTRADICTORY,), uses=(shock,), timestamps={tag.event_name: tag.start, SHOCK: shock.time})


def _parallel(ctx, rule_id):
    """D-091, D-098: derived placements flagged possible_parallel_placement (present only past the gate)."""
    events = [e for name in PLACEMENTS for e in ctx.named(name) if PARALLEL in e.metadata.get("flags", ())]
    if not events:
        return None
    return failed(rule_id, "simultaneous", "both paddles were placed at the same time (derived placements flagged "
                  "possible_parallel_placement, D-091); one parallel placement fails R2 and R8 (D-098)",
                  evidence=tuple(e.event_id for e in events), flags=_evidence_flags(events),
                  timestamps={e.event_name: e.start for e in events})


# ---- R1 ---------------------------------------------------------------------------------------------

@rule("R1", requires=(GEL, *(z[1] for z in GEL_ZONES), FIRST_PLACED, FIRST_TAKEN, *PLACEMENTS),
      description="Gel applied twice, once to each placement zone, before the paddles are placed")
def gel_applied_twice(ctx, definition, results):
    """R1 (P-038): gel applied to each placement zone (either order) before the first placement (D-109, D-110).

    The gel phase ends at the earliest firm placement of either paddle (ctx.paddle_order, D-118),
    else at the earliest paddle taken. Annotation lag: an application within
    simultaneous_window_seconds after the end still counts. If the other paddle's placement is
    unknown and could have been earlier, a Pass whose gel may fall after it becomes Unable to Verify,
    `placement_time_unknown` (D-118).
    1. Gel only after the first placement (no gel before it, a gel tag or per-zone application after)
       -> Fail `after_placement`.
    2. Per zone, when each zone's gel status is known (the gel regions are in the header: past the 9d
       gate, D-112): both gelled -> Pass; one gelled and the other not gelled -> `applied_once`; neither
       gelled -> `missing`; otherwise (a zone unknown) -> Unable to Verify.
    3. Otherwise the tag-count proxy (D-113, A-026): separate `gel_applied` tags in the gel phase (closer
       than gel_minimum_gap_seconds are one application) against the zones' visibility in it. Both
       zones visible throughout: 2+ -> Pass, 1 -> `applied_once`, 0 -> `missing`. One zone visible: 0 ->
       `missing`, 1+ -> Unable to Verify. Neither -> Unable to Verify.
    4. A Pass checks gel_application_period_seconds between the two applications (unset:
       timing_not_checked; exceeded: `outside_time_period`). The order between the zones and more than
       two applications are not checked (OQ-021).
    """
    window = checks.simultaneous_window(ctx)
    order = ctx.paddle_order
    placement = order.earliest_placement
    end = order.gel_phase_end.start if order.gel_phase_end is not None else None

    def in_phase(event):
        return end is None or event.start <= end + window

    tags = ctx.named(GEL)
    zone_events = {name: ctx.named(event) for name, event, _, _ in GEL_ZONES}
    early = [t for t in tags if in_phase(t)] + [e for events in zone_events.values() for e in events if in_phase(e)]
    late = [e for e in [*tags, *(e for events in zone_events.values() for e in events)]
            if placement is not None and e.start > placement.start + window]
    if placement is not None and late and not early:
        first = min(late, key=lambda e: (e.start, e.event_id))
        window = (0.0, max(0.0, placement.start))   # D-128: a correct application would have come before it
        return _wrong_place("R1", "after_placement", _gel_seen_absent(ctx, window), window,
                            f"gel applied only at {first.start:g} s, after the first paddle was placed "
                            f"({placement.start:g} s); gel must come before the paddles (D-109)",
                            evidence=(first.event_id, placement.event_id), flags=_evidence_flags([first, placement]),
                            timestamps={first.event_name: first.start, "placement": placement.start})
    where = (f"before the first placement ({end:g} s)" if placement is not None else
             f"before the first paddle was taken ({end:g} s)" if end is not None else "in the recording")
    if all(ctx.coverage.region_status(region).scope is not None for _, _, region, _ in GEL_ZONES):
        result = _gel_by_zone(ctx, {name: [e for e in events if in_phase(e)] for name, events in zone_events.items()},
                              where)
    else:
        result = _gel_by_tags(ctx, [t for t in tags if in_phase(t)], end, where)
    result = _gel_order_check(result, order, early)
    if placement is not None and early:   # D-132: that paddle was not placed earlier, before the last counted gel
        last = max(e.start for e in early)
        window = _ordered(min(last, placement.start), placement.start)
        sternal = placement.event_name == STERNAL
        zone = [ctx.missing(STERNAL, window)] if sternal else [ctx.missing(APICAL, window),
                                                                *_region_less(ctx, FIRST_PLACED, window)[:1]]
        result = _pass_needs("R1", result, zone, window, f"an earlier placement of the "
                             f"{'sternal' if sternal else 'apical'} paddle (before the gel)")
    return result


def _gel_order_check(result, order, counted):
    """D-118: the other paddle's placement is unknown and could have been earlier than the known one;
    a Pass whose gel may fall after that placement becomes Unable to Verify."""
    if not result.passed or order.earliest_certain:
        return result
    unsure = [e for e in counted if e.start > order.unknown_from]
    if not unsure:
        return result
    unknown = "sternal" if order.placed["sternal"] is None else "apical"
    gel = min(unsure, key=lambda e: (e.start, e.event_id))
    return unable("R1", f"gel at {gel.start:g} s may have come after the {unknown} paddle was placed: that placement "
                  f"is unknown and could be any time after {order.unknown_from:g} s, before the "
                  f"{order.earliest_placement.event_name} at {order.earliest_placement.start:g} s (D-118)",
                  evidence=tuple(e.event_id for e in unsure), flags=(PLACEMENT_TIME_UNKNOWN,),
                  timestamps={"unknown_from": order.unknown_from, gel.event_name: gel.start})


def _gel_by_zone(ctx, applied, where):
    """D-110, D-113: each zone's gel status (past the 9d gate)."""
    gelled, not_gelled, unknown, uses = {}, [], [], []
    for name, event, region, _ in GEL_ZONES:
        if applied[name]:
            gelled[name] = applied[name][0]
            continue
        found = ctx.coverage.region_missing(region, event)
        uses.append(found)
        (not_gelled if found.outcome == "fail" else unknown).append(name)
    first = list(gelled.values())
    flags = _evidence_flags(first)
    if len(gelled) == 2:
        return _gel_passed(ctx, first, f"gel applied to both zones {where}", flags, uses)
    if len(gelled) == 1 and len(not_gelled) == 1:
        return failed("R1", "applied_once", f"gel applied to the {next(iter(gelled))} zone only {where}; none on the "
                      f"{not_gelled[0]} zone, although an application there would have been seen (D-110)",
                      evidence=tuple(e.event_id for e in first), uses=tuple(uses), flags=flags,
                      timestamps={e.event_name: e.start for e in first})
    if len(not_gelled) == 2:
        return failed("R1", "missing", f"no gel applied to either zone {where}, although applications there would "
                      "have been seen", uses=tuple(uses))
    return unable("R1", f"gel {where}: " + ", ".join([f"{n} zone gelled" for n in gelled] +
                  [f"{n} zone not gelled" for n in not_gelled] + [f"{n} zone unknown" for n in unknown]),
                  evidence=tuple(e.event_id for e in first), uses=tuple(uses), flags=flags)


def _separate(tags, gap):
    """Gel tags closer than gap (to the previous tag) are one application (gel_minimum_gap_seconds)."""
    applications, last = [], None
    for tag in tags:
        if last is None or tag.start - last.start >= gap:
            applications.append(tag)
        last = tag
    return applications


def _gel_by_tags(ctx, tags, end, where):
    """D-113: the tag-count proxy. Zone visibility in the gel phase stands for "the gel could have been seen" (A-026)."""
    applications = _separate(tags, ctx.config.engine.value("gel_minimum_gap_seconds"))
    window = (0.0, end) if end is not None else None
    zones = [ctx.coverage.region_missing(region, GEL, window) for _, _, _, region in GEL_ZONES]
    visible = [z.coverage.status == COVERED for z in zones]
    low = any(LOW_CONFIDENCE_FLAG in z.flags for z in zones)
    count = len(applications)
    evidence = tuple(t.event_id for t in applications)
    timestamps = {f"{GEL}_{i}": t.start for i, t in enumerate(applications, start=1)}
    statuses = ", ".join(f"{name} zone {z.coverage.status}" for (name, _, _, _), z in zip(GEL_ZONES, zones))
    proxy = f"{count} separate {GEL} tag(s) {where}; zones in the gel phase: {statuses} (tag-count proxy, D-113)"
    if all(visible) and count >= 2:
        return _gel_passed(ctx, applications[:2], proxy, (), zones)
    if low:   # low confidence is not absence (D-010)
        weak = tuple(dict.fromkeys(i for z in zones for i in z.low_confidence_event_ids))
        return unable("R1", f"{proxy}; a further gel application may have been seen with low confidence",
                      evidence=weak + evidence, uses=tuple(zones))
    if all(visible) and count == 1 and all(z.outcome == "fail" for z in zones):
        return failed("R1", "applied_once", f"{proxy}: gel applied once, although both zones were visible throughout",
                      evidence=evidence, uses=tuple(zones), timestamps=timestamps)
    if any(visible) and count == 0 and all(z.outcome == "fail" for z, v in zip(zones, visible) if v):
        return failed("R1", "missing", f"{proxy}: no gel applied, although "
                      + ("both zones were" if all(visible) else "a zone was") + " visible throughout", uses=tuple(zones))
    return unable("R1", f"{proxy}: which zones received gel cannot be established", evidence=evidence,
                  uses=tuple(zones), timestamps=timestamps)


def _gel_passed(ctx, applications, reason, flags, uses):
    times = sorted(e.start for e in applications)
    seconds = times[-1] - times[0]
    check = checks.time_limit(seconds, ctx.config.limit("gel_application_period_seconds"))
    evidence = tuple(e.event_id for e in applications)
    timestamps = {**{e.event_name if e.event_name != GEL else f"{GEL}_{i}": e.start
                     for i, e in enumerate(applications, start=1)}, "seconds": seconds}
    if check.checked and not check.within:
        first = times[0]   # D-128: an application within the period, from the first one, may have been missed
        window = (first, first + ctx.config.limit("gel_application_period_seconds").value)
        result = _wrong_place("R1", "outside_time_period", _gel_seen_absent(ctx, window), window,
                              f"{reason}, but {seconds:g} s apart: {check.note}", evidence=evidence,
                              uses=(*uses, check), flags=flags, timestamps=timestamps)
        return replace(result, timing_checked=True) if result.kind == "fail" else result
    return passed("R1", f"{reason}: {check.note}", evidence, uses=(*uses, check), flags=flags, timestamps=timestamps,
                  timing_checked=check.checked)



@rule("R2", requires=(FIRST_TAKEN, FIRST_PLACED, SECOND_TAKEN, *PLACEMENTS),
      description="The paddle taken first is placed before the other is taken (D-051, D-118)")
def second_paddle_after_first_placed(ctx, definition, results):
    """R2 (P-032): the paddle taken first is placed firmly before the other paddle is taken.

    Order-neutral (D-118): which paddle went first comes from event times (ctx.paddle_order), never
    from the tag names, which give identity only (A-027). A sternal-first learner who handles one
    paddle at a time passes R2; R8 reports the order.
    1. Derived placements flagged possible_parallel_placement (they reach the engine only past the
       gate, D-088) -> Fail `simultaneous` (D-091).
    2. Both paddles taken within simultaneous_window_seconds of each other -> Fail `simultaneous`,
       whichever is named first: neither was placed before the other was taken.
    3. A take missing -> Unable to Verify: the order can't be checked, unless the paddle without a take
       was placed before the other was taken: then it was taken first, flagged
       `take_order_from_placement`. (Otherwise the earlier take counts as first, an exact tie as apical.)
    4. Its firm placement seen -> compare it with the other paddle taken: before -> Pass; within
       simultaneous_window_seconds -> Fail `simultaneous`; after -> Fail `taken_before_first_placed`.
    5. Its placement not seen:
       - the sternal paddle taken first -> Unable to Verify, `placement_time_unknown`: no tag marks
         the sternal placement, so its absence is no evidence (D-118);
       - the apical paddle taken first -> coverage of both placement zones over the window between
         the two takes (D-092, D-095): both visible throughout -> Fail `first_placement_not_observed`
         (D-097, A-019); otherwise Unable to Verify. Past the gate, derived parallel placements
         refine this to `simultaneous` (step 1).
    """
    parallel = _parallel(ctx, "R2")
    if parallel is not None:
        return parallel
    order = ctx.paddle_order
    together = _taken_together(ctx, order)
    if together is not None:
        return together
    if order.first_taken is None:
        missing = [name for paddle, name in (("apical", FIRST_TAKEN), ("sternal", SECOND_TAKEN))
                   if order.taken[paddle] is None]
        found = ctx.missing(missing[0])
        return unable("R2", f"{order.reason}, so the order cannot be checked (coverage {found.coverage.status})",
                      evidence=found.low_confidence_event_ids, uses=(found,))
    first = order.first_taken
    other = "sternal" if first == "apical" else "apical"
    placed = order.placed[first]
    if placed is not None:
        result = _order(ctx, first, placed, order.taken[other], order.taken[first])
    else:
        result = _first_placement_missing(ctx, first, order.taken[first], order.taken[other])
    if order.take_deduced:   # the report shows that the paddle taken first was deduced, not tagged
        result = replace(result, reason=f"{result.reason}; {order.reason}", flags=(*result.flags, TAKE_DEDUCED))
    return result


def _taken_together(ctx, order):
    """Both paddles taken within the simultaneous window: neither was placed before the other was taken,
    whichever is named first (the apical tie-break never decides this)."""
    apical, sternal = order.taken["apical"], order.taken["sternal"]
    if apical is None or sternal is None:
        return None
    if checks.relation(apical.start, sternal.start, checks.simultaneous_window(ctx)) != checks.SIMULTANEOUS:
        return None
    return failed("R2", "simultaneous", f"both paddles taken together (apical at {apical.start:g} s, sternal at "
                  f"{sternal.start:g} s, within simultaneous_window_seconds): neither was placed before the other "
                  "was taken", evidence=(apical.event_id, sternal.event_id),
                  timestamps={apical.event_name: apical.start, sternal.event_name: sternal.start})


def _order(ctx, first, placed, other_taken, first_taken=None):
    relation = checks.relation(placed.start, other_taken.start, checks.simultaneous_window(ctx))
    evidence = (placed.event_id, other_taken.event_id)
    timestamps = {placed.event_name: placed.start, other_taken.event_name: other_taken.start}
    flags = _evidence_flags([placed])
    other = "sternal" if first == "apical" else "apical"
    if relation == checks.BEFORE:
        result = passed("R2", f"the {first} paddle (taken first) placed at {placed.start:g} s, before the {other} paddle "
                        f"was taken at {other_taken.start:g} s", evidence, flags=flags, timestamps=timestamps)
        # D-132: the other paddle was not taken earlier, from the first take to the first placement
        start = first_taken.start if first_taken is not None and first_taken.start <= placed.start else 0.0
        window = (start, placed.start)
        taken = [ctx.coverage.region_missing(f"{other}_paddle", PADDLE_TAKEN_EVENT[other], window)]
        return _pass_needs("R2", result, taken, window, f"an earlier take of the {other} paddle")
    if relation == checks.SIMULTANEOUS:
        return failed("R2", "simultaneous", f"the {other} paddle taken at {other_taken.start:g} s, at the same time as "
                      f"the {first} paddle (taken first) was placed ({placed.start:g} s)", evidence=evidence,
                      flags=flags, timestamps=timestamps)
    # D-128: an earlier firm placement of the first paddle, from its take to the other's take, may have been missed
    start = first_taken.start if first_taken is not None and first_taken.start <= other_taken.start else 0.0
    window = (start, other_taken.start)
    zone = ([ctx.missing(APICAL, window), *_region_less(ctx, FIRST_PLACED, window)]
            if first == "apical" else [ctx.missing(STERNAL, window)])
    return _wrong_place("R2", "taken_before_first_placed", zone, window, f"the {other} paddle taken at "
                        f"{other_taken.start:g} s, before the {first} paddle (taken first) was placed at "
                        f"{placed.start:g} s", evidence=evidence, flags=flags, timestamps=timestamps)


def _first_placement_missing(ctx, first, first_taken, other_taken):
    if first == "sternal":   # D-118: no tag marks the sternal placement, so its absence is no evidence
        return unable("R2", f"the sternal paddle was taken first ({first_taken.start:g} s), but its firm placement time "
                      "is unknown (no tag marks it, and derived placements reach the engine only past the gate), so "
                      "R2 cannot be checked (D-118)", evidence=(first_taken.event_id, other_taken.event_id),
                      flags=(PLACEMENT_TIME_UNKNOWN,))
    weak = ctx.missing(FIRST_PLACED)
    if LOW_CONFIDENCE_FLAG in weak.flags:   # low confidence is not absence (D-010)
        return unable("R2", "the first placement may have been seen with low confidence",
                      evidence=weak.low_confidence_event_ids, uses=(weak,))
    window = (first_taken.start, other_taken.start)
    zones = [ctx.missing(name, window) for name in PLACEMENTS]
    statuses = ", ".join(f"{z.event_name.split('_')[0]} zone {z.coverage.status}" for z in zones)
    where = f"between taking the first paddle ({window[0]:g} s) and the second ({window[1]:g} s)"
    if all(z.coverage.status == COVERED and z.outcome == "fail" for z in zones):
        return failed("R2", "first_placement_not_observed", f"no first placement observed {where}, although both "
                      "placement zones were visible throughout: either the paddles were placed in parallel, or the "
                      "second paddle was taken before the first was placed (A-019, D-097)",
                      evidence=(first_taken.event_id, other_taken.event_id), uses=tuple(zones),
                      timestamps={FIRST_TAKEN: window[0], SECOND_TAKEN: window[1]})
    return unable("R2", f"first placement not seen {where}, but the placement zones were not visible throughout "
                  f"({statuses})", evidence=(first_taken.event_id, other_taken.event_id), uses=tuple(zones))


# ---- R3 ---------------------------------------------------------------------------------------------

def _inference_sources(ctx, definition, rule_id):
    """R3/R4 parameters.inference_sources: canonical events that support Pass - Inferred (D-115).

    The paddle removal is never one: a removal doesn't show that a shock was delivered (D-115).
    """
    sources = definition.parameters.get("inference_sources")
    if not isinstance(sources, list) or [s for s in sources if s not in ctx.config.vocabulary.events]:
        # a configuration error: recorded as engine_error (D-063), never a result about the learner
        raise ValueError(f"{rule_id} inference_sources must be a list of canonical events, got {sources!r}")
    if REMOVAL in sources:
        raise ValueError(f"{rule_id} inference_sources must not include {REMOVAL}: a paddle removal doesn't show "
                         "that a shock was delivered (D-115)")
    return sources


@rule("R3", requires=(BOTH_PLACED, SHOCK, REMOVAL, FIRST_TAKEN, SECOND_TAKEN, *PLACEMENTS),
      description="Paddles placed firmly on the chest before the shock")
def paddles_firmly_on_chest(ctx, definition, results):
    """R3 (P-035): both paddles placed firmly on the chest before the shock.

    Placement timing and presence only: `not_in_zone` is not produced until the supervisor approves
    the chest regions (OQ-012, D-106).
    1. With a shock time (screen only, D-093):
       - a paddles_firmly_on_chest tag at or before the shock (within simultaneous_window_seconds
         after it: annotation timing) -> Pass - Direct;
       - past the gate, both derived placements at or before the shock -> Pass - Direct, flagged
         `derived_placement`;
       - only tags clearly after the shock -> with the shock an inference source, Unable to Verify,
         `contradictory` (D-129); otherwise Fail `placed_after_shock`, only with both zones in view from
         the first paddle taken to the shock (D-128).
    2. Otherwise (no direct evidence, or no shock time to judge it against): the inference first, the
       first confirmed event in inference_sources (D-057, D-115): the shock on screen -> Pass -
       Inferred. A paddle removal is never an inference source (D-115).
    3. No shock time -> the part that needs none is still judged (D-121): a firm placement seen -> Not
       evaluable because of R5, naming it; none seen while both zones were visible throughout, from the
       earliest take to the end of the recording -> Fail `missing`; otherwise Not evaluable because of R5.
    4. Coverage: the tag isn't made when only one paddle is visible (A-019), so a missing tag is
       Fail `missing` only if both placement zones were visible throughout the placement phase,
       the earliest take of either paddle -> shock (the recording's start when no take is known);
       otherwise Unable to Verify. Low confidence is never a Fail (D-010).
    """
    sources = _inference_sources(ctx, definition, "R3")
    shock = ctx.shock
    tags = ctx.named(BOTH_PLACED)
    if shock.present:
        window = checks.simultaneous_window(ctx)
        on_time = checks.first_valid(tags, lambda t: t.start <= shock.time + window)
        if on_time is not None:
            return passed("R3", f"paddles firmly on the chest at {on_time.start:g} s, before the shock at "
                          f"{shock.time:g} s", (on_time.event_id, shock.event_id), uses=(shock,),
                          timestamps={BOTH_PLACED: on_time.start, SHOCK: shock.time})
        derived = _derived_placements_before(ctx, shock.time + window)
        if derived:
            names = ", ".join(f"{_paddle(e.event_name)} at {e.start:g} s" for e in derived)
            return passed("R3", f"both paddles placed before the shock at {shock.time:g} s (derived placements: "
                          f"{names})", (*(e.event_id for e in derived), shock.event_id), uses=(shock,),
                          flags=_evidence_flags(derived), timestamps={**{e.event_name: e.start for e in derived},
                                                                      SHOCK: shock.time})
        if tags:
            what = f"paddles firmly on the chest only at {tags[0].start:g} s, after the shock at {shock.time:g} s"
            contradiction = _shock_contradicts(ctx, definition, "R3", what, tags[0], shock)
            if contradiction is not None:
                return contradiction
            taken = ctx.paddle_order.earliest_taken   # D-128: from the first paddle taken (else the start) to the shock
            window = (taken.start if taken is not None and taken.start <= shock.time else 0.0, shock.time)
            zones = [*_region_less(ctx, BOTH_PLACED, window), *(ctx.missing(name, window) for name in PLACEMENTS)]
            return _wrong_place("R3", "placed_after_shock", zones, window, what,
                                evidence=(tags[0].event_id, shock.event_id), uses=(shock,),
                                timestamps={BOTH_PLACED: tags[0].start, SHOCK: shock.time})
    support = _inferred(ctx, "R3", sources, "paddles firmly on the chest")
    if support is not None:
        return support
    if not shock.present:
        return _firm_placement_without_shock(ctx, shock, tags)
    return _firm_placement_missing(ctx, shock)


def _blocked_by_placement(rule_id, what):
    """D-119: with no firm placement observed (R3's step), "never pressed" or "never removed" would follow from the
    missing placement, not from the rule's own evidence, so the rule is not evaluable because of R3."""
    return not_evaluable(rule_id, "R3", f"not evaluable because of R3: no firm placement of the paddles was observed, "
                         f"so whether {what} can't be judged (a missing placement is R3's mistake only, D-119)")


def _recording_end(ctx):
    """The end of the recording: the header's duration, else the last event's end; None if neither."""
    header = ctx.coverage.header
    ends = [e.end for e in ctx.prepared.events]
    return header.duration_seconds if header is not None and header.duration_seconds else (max(ends) if ends else None)


def _window_to_end(ctx, start):
    end = _recording_end(ctx)
    return (start, end) if end is not None and end >= start else None


def _firm_placement_without_shock(ctx, shock, tags):
    """D-121: no shock time, so "before the shock" can't be judged; whether the paddles were placed still is."""
    derived = _derived_placements_before(ctx, float("inf"))
    if tags or derived:
        events = [tags[0]] if tags else derived
        seen = ", ".join(f"{_paddle(e.event_name) if e in derived else 'both'} at {e.start:g} s" for e in events)
        return checks.partly_evaluable("R3", shock, "R5", f"paddles placed firmly on the chest ({seen}); whether "
                                       "before the shock can't be judged", evidence=tuple(e.event_id for e in events),
                                       timestamps={e.event_name: e.start for e in events},
                                       flags=_evidence_flags(derived))
    taken = ctx.paddle_order.earliest_taken
    start = taken.start if taken is not None else 0.0
    window = _window_to_end(ctx, start)
    where = (f"from taking the first paddle ({start:g} s)" if taken is not None else "in the recording") + \
        (f" to the end ({window[1]:g} s)" if window else "")
    weak = ctx.missing(BOTH_PLACED, window)
    if LOW_CONFIDENCE_FLAG in weak.flags:
        return checks.partly_evaluable("R3", shock, "R5", "a firm placement may have been seen with low confidence",
                                       uses=(weak,))
    zones = [ctx.missing(name, window) for name in PLACEMENTS]
    if all(z.coverage.status == COVERED and z.outcome == "fail" for z in zones):
        return failed("R3", "missing", f"paddles not seen firmly on the chest {where}, although both placement "
                      "zones were visible throughout (D-106); no shock time is needed to judge this (D-121)",
                      evidence=(taken.event_id,) if taken is not None else (), uses=tuple(zones))
    statuses = ", ".join(f"{_paddle(z.event_name)} zone {z.coverage.status}" for z in zones)
    return checks.partly_evaluable("R3", shock, "R5", f"no firm placement seen {where}, and the placement zones "
                                   f"were not visible throughout ({statuses}), so whether the paddles were placed is "
                                   "unknown too", uses=tuple(zones))


def _derived_placements_before(ctx, time):
    """The earliest derived placement of each paddle, if both are at or before `time` (past the gate)."""
    first = [next((e for e in ctx.named(name) if e.metadata.get("derived_placement")), None) for name in PLACEMENTS]
    if all(e is not None and e.start <= time for e in first):
        return first
    return []


def _firm_placement_missing(ctx, shock):
    taken = ctx.paddle_order.earliest_taken   # the earliest take of either paddle, by time (D-118)
    known = taken is not None and taken.start <= shock.time
    start = taken.start if known else 0.0
    window = (start, shock.time)
    where = (f"between taking the first paddle ({start:g} s) and the shock ({shock.time:g} s)" if known
             else f"before the shock ({shock.time:g} s)")
    weak = ctx.missing(BOTH_PLACED, window)
    if LOW_CONFIDENCE_FLAG in weak.flags:
        return unable("R3", "paddles firmly on the chest may have been seen with low confidence",
                      evidence=weak.low_confidence_event_ids, uses=(shock, weak))
    zones = [ctx.missing(name, window) for name in PLACEMENTS]
    if all(z.coverage.status == COVERED and z.outcome == "fail" for z in zones):
        return failed("R3", "missing", f"paddles not seen firmly on the chest {where}, although both placement "
                      "zones were visible throughout (D-106)", evidence=(shock.event_id,), uses=(shock, *zones))
    statuses = ", ".join(f"{_paddle(z.event_name)} zone {z.coverage.status}" for z in zones)
    return unable("R3", f"paddles not seen firmly on the chest {where}, but the placement zones were not visible "
                  f"throughout ({statuses}); the tag is not made when only one paddle is visible (A-019)",
                  evidence=(shock.event_id,), uses=(shock, *zones))


def _inferred(ctx, rule_id, sources, what):
    """D-057, D-115: Pass - Inferred from the first source in inference_sources that is confirmed."""
    for source in sources:
        found = ctx.named(source)
        if found:
            event = found[0]
            return passed(rule_id, f"{what} inferred from {source} at {event.start:g} s", (event.event_id,),
                          inferred=True, timestamps={source: event.start})
    return None


# ---- R4 ---------------------------------------------------------------------------------------------

@rule("R4", requires=(BUTTONS, BOTH_PLACED, SHOCK, REMOVAL, *PLACEMENTS),
      description="Both discharge buttons pressed after placement and before the shock")
def both_buttons_pressed(ctx, definition, results):
    """R4 (P-036): both discharge buttons pressed after the paddles are placed, at or before the shock.

    The placement is paddles_firmly_on_chest, or (past the gate) the later of the two derived
    placements. A press within simultaneous_window_seconds of the placement or after the shock
    counts as at it (annotation timing, as R3). Repeated presses stay undecided (OQ-023).
    1. A press clearly before the placement, and none valid -> with the shock on the screen as an inference
       source, Unable to Verify, `contradictory` (D-129); otherwise Fail `before_placement`, only with both
       paddles in view from the placement to the shock or the recording end (D-128). Without a
       shock time, only when no press came after the placement (that one may have been valid).
    2. With a shock time: a valid press -> Pass - Direct (no placement observed: its order is not
       checked, `order_not_checked`); only presses clearly after the shock -> Unable to Verify,
       `contradictory` (the screen showed the shock before the press).
    3. Otherwise the inference from inference_sources (the shock on screen; D-057, D-115) -> Pass - Inferred.
    4. No shock time -> the part that needs none is still judged (D-121): a press after the placement
       -> Not evaluable because of R5, naming it; the paddles placed and no press while both paddles were
       visible throughout, from the placement to the end of the recording -> Fail `not_pressed`; otherwise
       Not evaluable because of R5.
    6. No press and no firm placement observed (R3's step), with or without a shock time, and R3 not passing
       by inference either -> Not evaluable because of R3: "never pressed" would follow from the missing
       placement (D-119). When R3 passes by inference (D-102), R4 is judged normally.
    5. Coverage: Fail `not_pressed` only if both paddles were visible throughout from the placement
       to the shock (D-108); otherwise Unable to Verify. Low confidence is never a Fail (D-010).
    """
    sources = _inference_sources(ctx, definition, "R4")
    shock = ctx.shock
    window = checks.simultaneous_window(ctx)
    placement = _placement(ctx)
    presses = ctx.named(BUTTONS)
    early = [p for p in presses if placement is not None and p.start < placement.start - window]
    later = [p for p in presses if p not in early]
    if shock.present:
        valid = checks.first_valid(later, lambda p: p.start <= shock.time + window)
        if valid is not None:
            return _pressed(valid, placement, shock)
    if early and (shock.present or not later):   # without a shock time a later press may be the valid one
        press = early[0]
        what = f"buttons pressed at {press.start:g} s, before the paddles were placed ({placement.start:g} s)"
        contradiction = _shock_contradicts(ctx, definition, "R4", what, press, shock)
        if contradiction is not None:
            return contradiction
        # D-128: a valid press from the placement to the shock (the recording end without one) may have been missed
        end = shock.time if shock.present else _recording_end(ctx)
        window = (placement.start, max(placement.start, end if end is not None else placement.start))
        paddles = [ctx.coverage.region_missing(region, BUTTONS, window) for region in PADDLE_REGIONS]
        return _wrong_place("R4", "before_placement", paddles, window, what,
                            evidence=(press.event_id, placement.event_id), flags=_evidence_flags([placement]),
                            timestamps={BUTTONS: press.start, "placement": placement.start})
    if shock.present and later:
        press = later[0]
        return unable("R4", f"buttons pressed only at {press.start:g} s, after the shock on the screen at "
                      f"{shock.time:g} s: the evidence contradicts itself", evidence=(press.event_id, shock.event_id),
                      flags=(CONTRADICTORY,), uses=(shock,), timestamps={BUTTONS: press.start, SHOCK: shock.time})
    support = _inferred(ctx, "R4", sources, "both buttons pressed")
    if support is not None:
        return support
    if not shock.present:
        return _press_without_shock(ctx, shock, placement, later)
    return _press_missing(ctx, placement, shock)


def _press_without_shock(ctx, shock, placement, later):
    """D-121: no shock time, so "at or before the shock" can't be judged; the press and its order against the
    placement still are (a press clearly before the placement already failed `before_placement`)."""
    if later:
        press = later[0]
        order = (f"after the placement ({placement.start:g} s)" if placement is not None
                 else "its order against the placement not checked: no placement observed")
        return checks.partly_evaluable(
            "R4", shock, "R5", f"both buttons pressed at {press.start:g} s, {order}; whether at or before the shock "
            "can't be judged", evidence=(press.event_id, *((placement.event_id,) if placement else ())),
            timestamps={BUTTONS: press.start, **({"placement": placement.start} if placement else {})},
            flags=_evidence_flags([placement] if placement else []))
    if placement is None and _r3_inferred(ctx) is None:   # R3 doesn't pass: placement unseen, not inferred
        return _blocked_by_placement("R4", "the buttons were pressed after it")
    start = placement.start if placement is not None else 0.0
    window = _window_to_end(ctx, start)
    where = (f"after the placement ({start:g} s)" if placement is not None else "in the recording") +         (f" to the end ({window[1]:g} s)" if window else "")
    weak = ctx.missing(BUTTONS, window)
    if LOW_CONFIDENCE_FLAG in weak.flags:
        return checks.partly_evaluable("R4", shock, "R5", "both buttons may have been pressed: seen with low "
                                       "confidence", uses=(weak,))
    paddles = [ctx.coverage.region_missing(region, BUTTONS, window) for region in PADDLE_REGIONS]
    if all(p.coverage.status == COVERED and p.outcome == "fail" for p in paddles):
        return failed("R4", "not_pressed", f"buttons not seen pressed {where}, although both paddles were visible "
                      "throughout (D-108); no shock time is needed to judge this (D-121)",
                      evidence=(placement.event_id,) if placement is not None else (), uses=tuple(paddles))
    statuses = ", ".join(f"{region.split('_')[0]} paddle {p.coverage.status}" for region, p in zip(PADDLE_REGIONS, paddles))
    return checks.partly_evaluable("R4", shock, "R5", f"buttons not seen pressed {where}, and the paddles were not "
                                   f"visible throughout ({statuses}), so whether they were pressed is unknown too",
                                   uses=tuple(paddles))


def _placement(ctx):
    """The event that marks both paddles placed: paddles_firmly_on_chest, else (past the gate) the
    later of the first derived placement of each paddle; None if neither."""
    tags = ctx.named(BOTH_PLACED)
    if tags:
        return tags[0]
    first = [next((e for e in ctx.named(name) if e.metadata.get("derived_placement")), None) for name in PLACEMENTS]
    if all(e is not None for e in first):
        return max(first, key=lambda e: (e.start, e.event_id))
    return None


def _pressed(press, placement, shock):
    evidence = (press.event_id, *((placement.event_id,) if placement else ()), shock.event_id)
    timestamps = {BUTTONS: press.start, SHOCK: shock.time, **({"placement": placement.start} if placement else {})}
    if placement is None:
        return passed("R4", f"both buttons pressed at {press.start:g} s, before the shock at {shock.time:g} s; order "
                      "against the placement not checked: no placement observed (R3 reports it)", evidence, uses=(shock,),
                      flags=(checks.ORDER_NOT_CHECKED,), timestamps=timestamps)
    return passed("R4", f"both buttons pressed at {press.start:g} s, after the placement ({placement.start:g} s) and "
                  f"before the shock ({shock.time:g} s)", evidence, uses=(shock,), flags=_evidence_flags([placement]),
                  timestamps=timestamps)


def _press_missing(ctx, placement, shock):
    if placement is None and _r3_inferred(ctx) is None:   # R3 doesn't pass: placement unseen, not inferred
        return _blocked_by_placement("R4", "the buttons were pressed after it")
    start = placement.start if placement is not None and placement.start <= shock.time else 0.0
    window = (start, shock.time)
    where = (f"between the placement ({start:g} s) and the shock ({shock.time:g} s)" if placement is not None
             and placement.start <= shock.time else f"before the shock ({shock.time:g} s)")
    paddles = [ctx.coverage.region_missing(region, BUTTONS, window) for region in PADDLE_REGIONS]
    weak = ctx.missing(BUTTONS, window)
    if LOW_CONFIDENCE_FLAG in weak.flags:
        return unable("R4", "both buttons may have been pressed: seen with low confidence",
                      evidence=weak.low_confidence_event_ids, uses=(shock, weak))
    if all(p.coverage.status == COVERED and p.outcome == "fail" for p in paddles):
        return failed("R4", "not_pressed", f"buttons not seen pressed {where}, although both paddles were visible "
                      "throughout (D-108)", evidence=(shock.event_id,), uses=(shock, *paddles))
    statuses = ", ".join(f"{region.split('_')[0]} paddle {p.coverage.status}" for region, p in zip(PADDLE_REGIONS, paddles))
    return unable("R4", f"buttons not seen pressed {where}, but the paddles were not visible throughout ({statuses})",
                  evidence=(shock.event_id,), uses=(shock, *paddles))


# ---- R5 ---------------------------------------------------------------------------------------------

@rule("R5", requires=(SHOCK, BOTH_PLACED, REMOVAL), description="Shock confirmed on screen")
def shock_confirmed_on_screen(ctx, definition, results):
    """R5 (P-033): one new shock indication on the screen.

    R5 judges only the shock indication. Since Increment 26 its `preceding_steps` is retired (D-123): each
    "X before the shock" relation is owned by X's rule (R3, R4, A1-A4, A9, A10), so R5 no longer checks the order and
    no longer flags `order_not_checked`. A leftover `preceding_steps` parameter is a configuration error.
    1. Two or more shocks (the preparation anomaly multiple_shocks) -> Unable to Verify.
    2. A shock on screen -> Pass - Direct; flagged second_shock_not_ruled_out when the screen was not in view
       throughout the D-101 window (D-132). The flag doesn't block an overall Pass: a second shock is a data
       anomaly, not a learner action.
    3. No shock on screen -> coverage of the screen over the window from paddles firmly on chest to
       paddles removed (the whole recording when either tag is missing, D-101): visible throughout
       -> Fail `missing`; otherwise Unable to Verify (D-094). Low confidence is never a Fail.
    """
    if "preceding_steps" in definition.parameters:
        # a configuration error: recorded as engine_error (D-063), never a result about the learner
        raise ValueError("R5 preceding_steps is retired (D-123): each relation before the shock is owned by its "
                         "own rule in procedure_order.yaml")
    if MULTIPLE_SHOCKS in ctx.shock.flags:
        return unable("R5", "more than one shock indication on the screen; a single shock cannot be confirmed "
                      "(timeline anomaly multiple_shocks)", evidence=ctx.shock.candidates, uses=(ctx.shock,))
    shocks = ctx.named(SHOCK)
    if not shocks:
        return _shock_missing(ctx)
    shock = shocks[0]
    # D-132: a second shock is a data anomaly, not a learner action: the Pass stays, flagged when the screen was
    # not in view throughout placement -> removal (D-101), so a second shock can't be ruled out
    window = _shock_window(ctx)
    seen = ctx.coverage.status(SHOCK, window).status == COVERED
    note = "" if seen else ("; a second shock can't be ruled out: the screen was not in view throughout "
                            + (f"{window[0]:g}-{window[1]:g} s" if window else "the recording") + " (D-132)")
    return passed("R5", f"shock confirmed on the screen at {shock.start:g} s{note}", (shock.event_id,),
                  flags=() if seen else (SECOND_SHOCK,), timestamps={SHOCK: shock.start})


def _shock_window(ctx):
    """D-101: from paddles firmly on chest to paddles removed; None (whole recording) if either is missing."""
    placed, removed = ctx.named(BOTH_PLACED), ctx.named(REMOVAL)
    if not placed or not removed or removed[0].start < placed[0].start:
        return None
    return (placed[0].start, removed[0].start)


def _shock_missing(ctx):
    window = _shock_window(ctx)
    found = ctx.missing(SHOCK, window)
    where = (f"between paddles firmly on chest ({window[0]:g} s) and paddles removed ({window[1]:g} s)"
             if window else "in the recording")
    if LOW_CONFIDENCE_FLAG in found.flags:
        return unable("R5", f"no confident shock on the screen {where}, but a low-confidence one may have been seen",
                      evidence=found.low_confidence_event_ids, uses=(found,))
    if found.coverage.status == COVERED and found.outcome == "fail":
        return failed("R5", "missing", f"no shock on the screen {where}, although the screen was visible throughout "
                      f"({found.coverage.basis})", uses=(found,))
    return unable("R5", f"no shock seen on the screen {where}, but the screen was not visible throughout it "
                  f"(coverage {found.coverage.status}; D-094, D-101)", uses=(found,))


# ---- R6 ---------------------------------------------------------------------------------------------

@rule("R6", requires=(REMOVAL, SHOCK, APICAL, STERNAL), description="Paddles removed after the shock")
def paddles_removed_after_shock(ctx, definition, results):
    """R6 (P-034). paddles_removed_after_shock means the paddles were removed; it doesn't prove a shock.

    1. No shock time (it comes only from the screen, D-093) -> Not evaluable because of R5, even if a
       removal is tagged: a removal doesn't show a shock (D-115). It never Fails without a shock time:
       "removed after the shock" means nothing without one, and a shock off screen can't be ruled out. The
       reason names any removal or placement that was seen (D-121).
    2. A removal clearly before the shock (more than removal_before_screen_tolerance_seconds: the
       screen may show the shock after the discharge, D-105) -> Fail `removed_before_shock` (the
       proposal: "a paddle is visibly removed before shock").
    3. Past the gate, a derived placement episode that ended (by a real exit) clearly before the
       shock, with no placement of that paddle on at the shock -> Fail `removed_before_shock`.
    4. A removal at the shock (within the tolerance before it) or after it -> Pass, with the
       shock_to_removal_seconds limit: unset -> timing_not_checked; approved "no limit" -> checked
       (D-103); exceeded -> Fail `too_late`.
    5. No removal -> Fail `missing` only if the paddles were placed (R3's step) and both placement zones
       were visible throughout from the shock time to the end of the recording; otherwise Unable to Verify
       (D-104). No firm placement observed and R3 not passing (no inference either) -> Not evaluable because
       of R3: "never removed" would follow from the missing placement (D-119). When R3 passes by inference
       (the shock on screen, D-102), R6 is judged normally against the shock time.
    """
    shock = ctx.shock
    if not shock.present:
        return _removal_without_shock(ctx, shock)
    window = ctx.config.engine.value("removal_before_screen_tolerance_seconds")   # D-105
    removals = ctx.named(REMOVAL)
    if removals and removals[0].start < shock.time - window:
        removal = removals[0]
        return failed("R6", "removed_before_shock", f"paddles removed at {removal.start:g} s, before the shock on "
                      f"the screen at {shock.time:g} s", evidence=(removal.event_id, shock.event_id), uses=(shock,),
                      timestamps={REMOVAL: removal.start, SHOCK: shock.time})
    early = _placements_ended_before(ctx, shock.time, window)
    if early:
        # D-128: "no placement on at the shock" is an absence: the zone must be in view from the exit to the shock
        names = ", ".join(f"{e.event_name.split('_')[0]} paddle off its zone at {e.metadata['end_seconds']:g} s"
                          for e in early)
        start = min(e.metadata["end_seconds"] for e in early)
        found = [ctx.missing(e.event_name, (min(e.metadata["end_seconds"], shock.time), shock.time)) for e in early]
        return _wrong_place("R6", "removed_before_shock", found, (min(start, shock.time), shock.time),
                            f"a paddle was removed before the shock at {shock.time:g} s (derived placements: {names})",
                            evidence=(*(e.event_id for e in early), shock.event_id), uses=(shock,),
                            flags=_evidence_flags(early), timestamps={SHOCK: shock.time})
    if removals:
        return _removed_at_or_after(ctx, removals[0], shock)
    return _removal_missing(ctx, shock)


def _placements_ended_before(ctx, shock_time, window):
    """Derived placement episodes (past the gate) that ended by a real exit clearly before the shock,
    for a paddle with no placement on at the shock."""
    evidence = []
    for name in PLACEMENTS:
        episodes = [e for e in ctx.named(name) if e.metadata.get("derived_placement") and "end_seconds" in e.metadata]
        on_at_shock = any(e.start <= shock_time + window and (not e.metadata.get("ended_by_exit")
                                                             or e.metadata["end_seconds"] >= shock_time - window)
                          for e in episodes)
        if on_at_shock:
            continue
        evidence += [e for e in episodes if e.start < shock_time and e.metadata.get("ended_by_exit")
                     and e.metadata["end_seconds"] < shock_time - window]
    return evidence


def _removed_at_or_after(ctx, removal, shock):
    seconds = max(0.0, removal.start - shock.time)   # within the tolerance before the shock counts as at it
    check = checks.time_limit(seconds, ctx.config.limit("shock_to_removal_seconds"))
    evidence = (removal.event_id, shock.event_id)
    timestamps = {REMOVAL: removal.start, SHOCK: shock.time, "seconds": seconds}
    if check.checked and not check.within:
        # D-128: a removal within the limit after the shock may have been missed
        window = (shock.time, shock.time + ctx.config.limit("shock_to_removal_seconds").value)
        zones = [*_region_less(ctx, REMOVAL, window), *(ctx.missing(name, window) for name in PLACEMENTS)]
        result = _wrong_place("R6", "too_late", zones, window, f"paddles removed {seconds:g} s after the shock: "
                              f"{check.note}", evidence=evidence, uses=(shock, check), timestamps=timestamps)
        return replace(result, timing_checked=True) if result.kind == "fail" else result
    result = passed("R6", f"paddles removed at {removal.start:g} s, after the shock at {shock.time:g} s: {check.note}",
                    evidence, uses=(shock, check), timestamps=timestamps, timing_checked=check.checked)
    # D-132: the paddles were not removed before the shock, from the firm placement to the shock
    placement = _placement(ctx)
    if placement is None or placement.start > shock.time:
        return result
    window = (placement.start, shock.time)
    return _pass_needs("R6", result, _region_less(ctx, REMOVAL, window), window, "a removal before the shock")


def _removal_without_shock(ctx, shock):
    """D-121: no shock time, so "after the shock" can't be judged; whether the paddles were removed at all still
    is. A removal is never evidence of a shock (D-115)."""
    removals = ctx.named(REMOVAL)
    exits = [e for name in PLACEMENTS for e in ctx.named(name)
             if e.metadata.get("derived_placement") and e.metadata.get("ended_by_exit")]
    if removals or exits:
        seen = removals[:1] or exits
        names = ", ".join(f"{e.event_name} at {e.start:g} s" if e in removals else
                          f"{_paddle(e.event_name)} paddle off its zone at {e.metadata['end_seconds']:g} s" for e in seen)
        return checks.partly_evaluable("R6", shock, "R5", f"paddles removed ({names}); whether after the shock can't "
                                       "be judged, and a removal never shows a shock (D-115)",
                                       evidence=tuple(e.event_id for e in seen), flags=_evidence_flags(exits))
    placement = _placement(ctx)
    if placement is None:
        return checks.partly_evaluable("R6", shock, "R5", "no paddle removal and no firm placement seen")
    return checks.partly_evaluable("R6", shock, "R5", f"paddles placed at {placement.start:g} s, no removal seen; "
                                   "whether they were removed after the shock can't be judged",
                                   evidence=(placement.event_id,), flags=_evidence_flags([placement]))


def _r3_inferred(ctx):
    """R3's Pass - Inferred (D-102): its first confirmed inference source, else None. R3 not configured -> None."""
    definition = next((r for r in ctx.config.rules if r.id == "R3"), None)
    sources = definition.parameters.get("inference_sources") if definition is not None else None
    if not isinstance(sources, list):
        return None
    return _inferred(ctx, "R3", sources, "paddles firmly on the chest")


def _removal_missing(ctx, shock):
    if _placement(ctx) is None and _r3_inferred(ctx) is None:   # R3 doesn't pass: placement unseen, not inferred
        return _blocked_by_placement("R6", "the paddles were removed after the shock")
    end = _recording_end(ctx)
    window = (shock.time, end) if end is not None and end >= shock.time else None
    weak = ctx.missing(REMOVAL, window)
    if LOW_CONFIDENCE_FLAG in weak.flags:
        return unable("R6", "no confident paddle removal, but a low-confidence one may have been seen",
                      evidence=weak.low_confidence_event_ids, uses=(shock, weak))
    zones = [ctx.missing(name, window) for name in PLACEMENTS]
    where = f"from the shock ({shock.time:g} s) to the end of the recording" + (f" ({end:g} s)" if end else "")
    if all(z.coverage.status == COVERED and z.outcome == "fail" for z in zones):
        return failed("R6", "missing", f"no paddle removal {where}, although both placement zones were visible "
                      "throughout (D-104)", evidence=(shock.event_id,), uses=(shock, *zones))
    statuses = ", ".join(f"{z.event_name.split('_')[0]} zone {z.coverage.status}" for z in zones)
    return unable("R6", f"no paddle removal seen {where}, but the placement zones were not visible throughout "
                  f"({statuses})", evidence=(shock.event_id,), uses=(shock, *zones))


# ---- R8 ---------------------------------------------------------------------------------------------

@rule("R8", requires=(APICAL, STERNAL, FIRST_PLACED, FIRST_TAKEN, SECOND_TAKEN, BOTH_PLACED),
      description="Apical paddle placed before the sternal paddle (D-013, D-116)")
def apical_before_sternal(ctx, definition, results):
    """R8 (P-015): which paddle was placed first, following diagram (f).

    1. Possible parallel placement (past the gate) -> Fail `simultaneous`, cause flag (D-091, D-098).
    2. Both placements observed -> direct comparison: apical first -> Pass; same time -> `simultaneous`;
       sternal first -> `wrong_order`.
    3. A zone counts as visible when it is covered over the placement phase (D-092, D-099). A paddle
       whose zone was visible but whose placement is missing -> Unable to Verify, `placement_missing`
       (D-058).
    4. One placement observed, the other zone not visible -> Unable to Verify, `one_zone_in_view`
       (D-116). There is no one-zone inference: first_paddle_placed is the apical placement under the
       team's labelling (A-027), so comparing the visible placement with it would be circular.
    5. Not determinable (no placement and no zone visible) -> Unable to Verify, or "assumed apical
       first" when assume_first_taken_is_apical is on (D-014, D-060).
    """
    parallel = _parallel(ctx, "R8")
    if parallel is not None:
        return parallel
    apical, sternal = ctx.anchor("apical_placement"), ctx.anchor("sternal_placement")
    if apical.present and sternal.present:
        return _direct(ctx, apical, sternal)
    window = _placement_phase(ctx)
    visible = {name: ctx.coverage.status(name, window).status == COVERED for name in PLACEMENTS}
    anchors = {APICAL: apical, STERNAL: sternal}
    seen = [name for name in PLACEMENTS if anchors[name].present]
    for name in PLACEMENTS:
        if not anchors[name].present and visible[name]:   # D-058: in view, yet no placement
            found = ctx.missing(name, window)
            if LOW_CONFIDENCE_FLAG in found.flags:
                return unable("R8", f"{_paddle(name)} placement may have been seen with low confidence",
                              evidence=found.low_confidence_event_ids, uses=(found,))
            return unable("R8", f"the {_paddle(name)} zone was in view during the placement phase, but no "
                          f"{_paddle(name)} placement was observed, so the order cannot be established (R3 reports "
                          "the missing placement, D-058)", flags=(PLACEMENT_MISSING,),
                          evidence=tuple(anchors[n].event_id for n in seen), uses=tuple(anchors[n] for n in seen))
    if len(seen) == 1:
        return _one_zone(ctx, seen[0], anchors[seen[0]])
    return _not_determinable(ctx)


def _paddle(name):
    return name.split("_")[0]


def _placement_phase(ctx):
    """(start, end) of the placement phase in seconds, or None (whole recording) (D-099).

    From the earliest take of either paddle (else the earliest placement) to paddles firmly on chest
    (else the later of the two takes, when both are known, else the latest placement). The takes are
    ordered by time, never by tag name (A-027, D-118).
    """
    order = ctx.paddle_order
    placements = [a.time for a in (ctx.anchor("first_placement"), ctx.anchor("apical_placement"),
                                   ctx.anchor("sternal_placement")) if a.present]
    takes = [e.start for e in order.taken.values() if e is not None]
    start = order.earliest_taken.start if order.earliest_taken is not None else None
    start = start if start is not None else (min(placements) if placements else None)
    both = ctx.named(BOTH_PLACED)
    end = both[0].start if both else (max(takes) if len(takes) == 2 else None)
    end = end if end is not None else (max(placements) if placements else None)
    if start is None or end is None or end < start:
        return None
    return (start, end)


def _direct(ctx, apical, sternal):
    events = [e for e in ctx.events if e.event_id in (apical.event_id, sternal.event_id)]
    flags = _evidence_flags(events)
    evidence = (apical.event_id, sternal.event_id)
    timestamps = {APICAL: apical.time, STERNAL: sternal.time}
    relation = checks.relation(apical.time, sternal.time, checks.simultaneous_window(ctx))
    if relation == checks.BEFORE:
        result = passed("R8", f"apical paddle placed at {apical.time:g} s, before the sternal at {sternal.time:g} s",
                        evidence, uses=(apical, sternal), flags=flags, timestamps=timestamps)
        # D-132: the sternal paddle was not placed earlier, from the start of the placement phase to the apical one
        phase = _placement_phase(ctx)
        window = (phase[0] if phase is not None and phase[0] <= apical.time else 0.0, apical.time)
        return _pass_needs("R8", result, [ctx.missing(STERNAL, window)], window, "an earlier sternal placement")
    if relation == checks.SIMULTANEOUS:
        return failed("R8", "simultaneous", f"apical ({apical.time:g} s) and sternal ({sternal.time:g} s) paddles "
                      "placed at the same time", evidence=evidence, uses=(apical, sternal), flags=flags,
                      timestamps=timestamps)
    # D-128: an earlier apical placement, from the start of the placement phase to the sternal one, may have been missed
    phase = _placement_phase(ctx)
    start = phase[0] if phase is not None and phase[0] <= sternal.time else 0.0
    window = (start, sternal.time)
    zone = [ctx.missing(APICAL, window), *_region_less(ctx, FIRST_PLACED, window)]
    return _wrong_place("R8", "wrong_order", zone, window,
                        f"sternal paddle placed at {sternal.time:g} s, before the apical at {apical.time:g} s",
                        evidence=evidence, uses=(apical, sternal), flags=flags, timestamps=timestamps)


def _one_zone(ctx, name, seen):
    """D-116: one placement seen and the other paddle's zone not in view: the order can't be established.

    The first-placement tag can't stand in for the other paddle: under the team's labelling (A-027) it
    is the apical placement, so with only the apical zone in view it would always "match" and give a
    false Pass - Inferred, even when the sternal paddle went first.
    """
    flags = (ONE_ZONE, *_evidence_flags([e for e in ctx.events if e.event_id == seen.event_id]))
    other = STERNAL if name == APICAL else APICAL
    return unable("R8", f"only the {_paddle(name)} zone was in view: its paddle was placed at {seen.time:g} s, but the "
                  f"{_paddle(other)} placement couldn't be seen, so the order can't be established (D-116)",
                  evidence=(seen.event_id,), flags=flags, uses=(seen,), timestamps={name: seen.time})


def _not_determinable(ctx):
    why = "no placement could be observed and no placement zone was in view"
    if ctx.config.engine.value("assume_first_taken_is_apical"):
        # D-014 under A-027: the takes say which paddle is which, so the paddle taken first is known by
        # time; the fallback assumes only that it was also placed first, and only when it is the apical one
        order = ctx.paddle_order
        if order.first_taken == "apical":
            return assumed("R8", f"assumed apical first (the apical paddle was taken first, at "
                           f"{order.taken['apical'].start:g} s, and is assumed to have been placed first): {why}; "
                           "to be checked by the evaluator (D-014, D-060, D-118)",
                           evidence=tuple(e.event_id for e in order.taken.values() if e is not None))
        return unable("R8", f"the order cannot be established: {why}; the apical-first fallback doesn't apply "
                      f"({order.reason}, D-014, D-118)")
    return unable("R8", f"the order cannot be established: {why}")
