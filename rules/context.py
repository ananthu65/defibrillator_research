"""Procedure context: facts every rule needs, computed once per timeline.

The context never judges the learner and never guesses: when a fact cannot be established
(no shock, two shocks, a command too close to the shock), it is left absent and flagged, and
each rule decides what that means for its own result.

Shock time (D-093, D-115): only from shock_delivered_on_screen. No shock on screen means no shock
time. A paddle removal is never taken as evidence of a shock or of its time.

Event time rule: all times are event `start` times (see docs/rule_engine/anomalies.md).
"""
from dataclasses import dataclass, field, replace
from rules.checks import time_bounds
from rules.coverage import Coverage, LOW_CONFIDENCE_FLAG, MissingOutcome
from rules.paddle_timing import APICAL, PADDLES, STERNAL, other, paddle_timing
from rules.prepare import SHOCK_EVENT
from rules.vocabulary import SOURCE_LABEL_KEY

# Context flags (listed in docs/rule_engine/anomalies.md)
NO_SHOCK = "no_shock"
MULTIPLE_SHOCKS = "multiple_shocks"
MULTIPLE_CANDIDATES = "multiple_candidates"
COMMAND_NEAR_SHOCK = "command_near_shock"
NO_SHOCK_TIME = "no_shock_time"
UNRESOLVED_COMMANDS = "unresolved_commands"
START_BEFORE_SHOCK = "start_command_before_shock"
FLAGS = (NO_SHOCK, MULTIPLE_SHOCKS, MULTIPLE_CANDIDATES, COMMAND_NEAR_SHOCK, NO_SHOCK_TIME, UNRESOLVED_COMMANDS,
         START_BEFORE_SHOCK)

START_EVENT = "start_compressions_command"
ANCHOR_EVENTS = {  # anchor -> canonical event (earliest occurrence is used)
    "first_placement": "first_paddle_placed",
    "apical_placement": "apical_paddle_placed",
    "sternal_placement": "sternal_paddle_placed",
    "continue_compressions": "continue_compressions_command",
    "stop_compressions": "stop_compressions_command",
    # the other audio commands (D-120): A1, A3 (shock_command: no rule since D-135)
    "oxygen_away": "oxygen_away_command",
    "stand_clear": "stand_clear_command",
    "shock_command": "shock_command",
}  # start_compressions: earliest start command not certainly before the shock (D-025, D-125), see _start_anchor


@dataclass(frozen=True)
class Anchor:
    """A key time in the procedure. time is None when it could not be established."""
    name: str
    time: float | None
    event_id: str | None = None
    event_name: str | None = None
    candidates: tuple[str, ...] = ()   # every event ID that could have been the anchor
    flags: tuple[str, ...] = ()
    reason: str = ""
    ineligible: tuple[str, ...] = ()   # do not count, and are a mistake for a rule to report (start before shock)
    ambiguous: tuple[str, ...] = ()    # do not count, but are NOT a mistake: their timing is unknown (D-053)

    @property
    def present(self):
        return self.time is not None


@dataclass(frozen=True)
class CommandResolution:
    """How one ambiguous command (e.g. resume_compressions_command) was classified."""
    event_id: str
    label: str
    time: float
    resolved_to: str | None            # canonical name, or None when left unresolved
    flags: tuple[str, ...] = ()


@dataclass(frozen=True)
class Elapsed:
    """Time from one anchor to another; seconds is None when either anchor is absent."""
    start: Anchor
    end: Anchor
    seconds: float | None
    flags: tuple[str, ...] = ()


@dataclass(frozen=True)
class ProcedureContext:
    prepared: object
    coverage: Coverage
    events: tuple                      # prepared events with ambiguous commands resolved where possible
    anchors: dict[str, Anchor]
    resolutions: tuple[CommandResolution, ...]
    zone_visibility: dict[str, object] = field(default_factory=dict)  # region -> CoverageStatus
    paddle_order: object = None        # PaddleOrder (D-118): which paddle came first, from event times

    @property
    def shock(self):
        return self.anchors["shock"]

    def anchor(self, name):
        return self.anchors[name]

    def named(self, event_name):
        """Usable events with this canonical name (after command resolution), in time order."""
        return [e for e in self.events if e.event_name == event_name]

    def phase_of(self, time):
        """before_shock / at_shock / after_shock, or None when there is no shock time."""
        if not self.shock.present:
            return None
        return "before_shock" if time < self.shock.time else "after_shock" if time > self.shock.time else "at_shock"

    def elapsed(self, start, end):
        """Seconds from anchor `start` to anchor `end`; carries both anchors' flags."""
        a, b = self.anchors[start], self.anchors[end]
        flags = tuple(dict.fromkeys(a.flags + b.flags))
        return Elapsed(a, b, b.time - a.time if a.present and b.present else None, flags)

    def missing(self, event_name, window=None):
        """Coverage.missing, plus low-confidence ambiguous commands that could have been this event."""
        outcome = self.coverage.missing(event_name, window)
        low = [e.event_id for e in self.prepared.excluded if self._could_be(e, event_name)]
        if not low or LOW_CONFIDENCE_FLAG in outcome.flags:
            return outcome
        return MissingOutcome(event_name, "unable_to_verify", outcome.coverage, "low confidence is not absence",
                              (LOW_CONFIDENCE_FLAG,), tuple(low))

    def _could_be(self, excluded, event_name):
        resolution = self.coverage.config.vocabulary.resolution(excluded.source, excluded.event_name)
        if resolution is None or event_name not in resolution:
            return False
        resolved, _ = _resolve(resolution, excluded, self.shock, self.config)
        return resolved in (None, event_name)  # unresolvable: it could have been either

    @property
    def config(self):
        return self.coverage.config

    @property
    def _window(self):
        return self.config.engine.value("simultaneous_window_seconds")


def build_context(prepared, config, header=None):
    coverage = Coverage(prepared, config, header)
    window = config.engine.value("simultaneous_window_seconds")
    shock = _shock_anchor(prepared)
    events, resolutions = [], []
    for event in prepared.events:
        resolution = config.vocabulary.resolution(event.source, event.metadata.get(SOURCE_LABEL_KEY, event.event_name))
        if resolution is None or event.event_name in config.vocabulary.events:
            events.append(event)
            continue
        resolved, flags = _resolve(resolution, event, shock, config)
        resolutions.append(CommandResolution(event.event_id, event.event_name, event.start, resolved, flags))
        if resolved is None:
            events.append(event)
        else:
            metadata = {**event.metadata, "resolved_by": "position relative to shock", "shock_time": shock.time}
            events.append(replace(event, event_name=resolved, metadata=metadata))
    events.sort(key=lambda e: (e.start, e.end, e.event_id))
    unresolved = tuple(r for r in resolutions if r.resolved_to is None)
    anchors = {"shock": shock}
    for name, event_name in ANCHOR_EVENTS.items():
        anchors[name] = _earliest(name, event_name, events, prepared)
    anchors["start_compressions"] = _start_anchor(events, shock, prepared, config)
    for name in ("continue_compressions", "start_compressions"):
        if unresolved:  # an unresolved command might have been this one: do not pretend the anchor is complete
            anchors[name] = replace(anchors[name], flags=anchors[name].flags + (UNRESOLVED_COMMANDS,))
    zones = {region: coverage.status(events_in_region[0]) if events_in_region else coverage.region_status(region)
             for region, events_in_region in config.engine.regions.items()}
    return ProcedureContext(prepared, coverage, tuple(events), anchors, tuple(resolutions), zones,
                            paddle_order(events, window))


# Paddle tags under the team's working definition (A-027): first_paddle_* is the apical paddle and
# second_paddle_* the sternal one. The names give identity only; time order comes from the event times
# (rules/paddle_timing.py, D-118).
PADDLE_TAKEN = {APICAL: "first_paddle_taken", STERNAL: "second_paddle_taken"}
# firm placement: for the apical paddle the annotators' tag (first_paddle_placed) wins, else its per-paddle
# placement; the sternal paddle has no tag, so only its per-paddle placement
PADDLE_PLACED = {APICAL: ("first_paddle_placed", "apical_paddle_placed"), STERNAL: ("sternal_paddle_placed",)}


@dataclass(frozen=True)
class PaddleOrder:
    """D-118: the paddle-order facts as events. The times go through the shared, dependency-free
    paddle_timing (Step 9d uses the same function in frames), so no rule reads order from the names.

    taken / placed: paddle ("apical", "sternal") -> its earliest taken / firm-placement event, or None.
    first_taken: the paddle taken first (an exact tie counts as apical; a paddle placed before the other
        was taken counts as first even without its take, take_deduced), or None when that can't be established.
    earliest_placement: the earliest known firm placement of either paddle, or None.
    earliest_certain: False when the other paddle's placement is unknown and could have been earlier.
    unknown_from: when not certain, the earliest time that unknown placement could be (its take, else 0).
    """
    taken: dict
    placed: dict
    first_taken: str | None
    earliest_placement: object
    earliest_certain: bool
    unknown_from: float | None
    reason: str
    take_deduced: bool = False
    earliest_taken: object = None

    @property
    def gel_phase_end(self):
        """The event ending the gel phase (R1; Step 9d computes the same in frames): the earliest firm
        placement of either paddle, else the earliest paddle taken, else None (the end of the recording)."""
        return self.earliest_placement if self.earliest_placement is not None else self.earliest_taken


def paddle_order(events, window):
    """The shared paddle-order facts (D-118) from the context's events."""
    def earliest(names):
        found = [e for e in events if e.event_name in names]
        return min(found, key=lambda e: (e.start, e.event_id)) if found else None
    taken = {p: earliest((name,)) for p, name in PADDLE_TAKEN.items()}
    placed = {p: next((e for e in (earliest((name,)) for name in names) if e is not None), None)
              for p, names in PADDLE_PLACED.items()}
    timing = paddle_timing({p: e.start if e is not None else None for p, e in taken.items()},
                           {p: e.start if e is not None else None for p, e in placed.items()}, window)
    missing = [p for p in PADDLES if taken[p] is None]
    if timing.take_deduced:
        gap = timing.first_taken
        reason = (f"the {gap} paddle was taken first: its take isn't tagged, but it was placed before the "
                  f"{other(gap)} paddle was taken")
    elif missing:
        reason = f"no confident take of the {' and '.join(missing)} paddle"
    else:   # an exact tie counts as apical first; either way the other was taken before any placement
        reason = f"the {timing.first_taken} paddle was taken first"
    return PaddleOrder(taken, placed, timing.first_taken,
                       placed[timing.earliest_placed] if timing.earliest_placed is not None else None,
                       timing.earliest_certain, timing.unknown_from, reason, timing.take_deduced,
                       taken[timing.earliest_taken] if timing.earliest_taken is not None else None)


def _shock_anchor(prepared):
    """The shock time comes only from the shock on screen (D-093, D-115); it is never inferred."""
    if prepared.has_anomaly(MULTIPLE_SHOCKS):
        ids = prepared.anomaly(MULTIPLE_SHOCKS).event_ids
        return Anchor("shock", None, candidates=ids, flags=(MULTIPLE_SHOCKS,),
                      reason="more than one shock indication; shock time not established")
    shocks = prepared.named(SHOCK_EVENT)
    if shocks:
        return Anchor("shock", shocks[0].start, shocks[0].event_id, SHOCK_EVENT, (shocks[0].event_id,))
    return Anchor("shock", None, flags=(NO_SHOCK,),
                  reason="no shock seen on the screen; the shock time is never inferred (D-093)")


def _resolve(resolution, event, shock, config):
    """(canonical name or None, flags) for an ambiguous command, by its position relative to the shock.

    D-125: a command event carries its Whisper segment, so it may lie anywhere in it. It is resolved only
    when the whole segment is certainly before (or after) the shock on the screen, beyond the window:
    cross_modal_tolerance_seconds for an audio event against the screen, else simultaneous_window_seconds.
    Otherwise it stays unresolved (command_near_shock): never guessed.
    """
    if not shock.present:
        return None, (NO_SHOCK_TIME,)
    window = config.engine.value("cross_modal_tolerance_seconds" if event.source == "audio"
                                 else "simultaneous_window_seconds")
    first, last = time_bounds(event)
    before, after = resolution
    if last < shock.time - window:
        return before, ()
    if first > shock.time + window:
        return after, ()
    return None, (COMMAND_NEAR_SHOCK,)


def _start_anchor(events, shock, prepared, config):
    """D-025: the restart is the earliest start command not certainly before the shock; earlier ones do not count.

    The one restart picker, shared by R7/A6 and A8 so they always judge the same command. D-125: a command
    event carries its Whisper segment, so a start is "before the shock" only when its whole segment is
    certainly before it, beyond the window (cross_modal_tolerance_seconds for an audio event against the
    screen, as in _resolve); a segment overlapping the shock, or within the window, is a tie and counts.
    Each start command is checked on its own, so a later one can still be the restart. Start commands
    certainly before the shock do not count and are a sequence mistake. D-054: with no shock time at all,
    every start command is timing-ambiguous (not counted, not a mistake).
    """
    starts = [e for e in events if e.event_name == START_EVENT]
    if not shock.present:
        return Anchor("start_compressions", None, flags=(NO_SHOCK_TIME,) + shock.flags,
                      reason="no shock time, so the restart command cannot be identified",
                      ambiguous=tuple(e.event_id for e in starts))
    def certainly_before(event):
        window = config.engine.value("cross_modal_tolerance_seconds" if event.source == "audio"
                                     else "simultaneous_window_seconds")
        return time_bounds(event)[1] < shock.time - window

    after = [e for e in starts if not certainly_before(e)]
    before = tuple(e.event_id for e in starts if certainly_before(e))
    flags, ambiguous = ((START_BEFORE_SHOCK,) if before else ()), ()
    if not after:
        low = (LOW_CONFIDENCE_FLAG,) if prepared.excluded_named(START_EVENT) else ()
        return Anchor("start_compressions", None, flags=flags + low,
                      reason=f"no confident {START_EVENT} event after the shock",
                      ineligible=before, ambiguous=ambiguous)
    many = (MULTIPLE_CANDIDATES,) if len(after) > 1 else ()
    return Anchor("start_compressions", after[0].start, after[0].event_id, START_EVENT,
                  tuple(e.event_id for e in after), flags + many, ineligible=before, ambiguous=ambiguous)


def _earliest(anchor, event_name, events, prepared):
    found = [e for e in events if e.event_name == event_name]
    if not found:
        flags = (LOW_CONFIDENCE_FLAG,) if prepared.excluded_named(event_name) else ()
        return Anchor(anchor, None, flags=flags, reason=f"no confident {event_name} event")
    ids = tuple(e.event_id for e in found)
    flags = (MULTIPLE_CANDIDATES,) if len(found) > 1 else ()
    return Anchor(anchor, found[0].start, found[0].event_id, event_name, ids, flags)
