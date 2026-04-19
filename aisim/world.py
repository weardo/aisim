from __future__ import annotations

import atexit
import csv
import os
import shutil
import threading
import tempfile
from typing import TYPE_CHECKING, Callable

if TYPE_CHECKING:
    from aisim.engine.branch_manager import BranchManager

from aisim.calibration.coefficients import Coefficients
from aisim.analysis.anomaly import AnomalyDetector
from aisim.analysis.provenance import ProvenanceStore
from aisim.analysis.volatility import VolatilityTracker
from aisim.components.behavior import BehaviorProfile
from aisim.components.economy import Economy
from aisim.data.loader import (
    load_nations, load_profiles,
    load_military, load_demographics, load_technology,
    load_energy, load_climate, load_social, load_media, load_regulatory, load_finance,
    load_corporations, load_history,
    load_trade_edges, load_alliance_edges, load_history_edges,
)
from aisim.components.corporation import Corporation
from aisim.domains.economics import EconomicsDomain
from aisim.domains.geopolitics import GeopoliticsDomain
from aisim.domains.military import MilitaryDomain
from aisim.domains.demographics import DemographicsDomain
from aisim.domains.technology import TechnologyDomain
from aisim.domains.energy import EnergyDomain
from aisim.domains.climate import ClimateDomain
from aisim.domains.social import SocialDomain
from aisim.domains.media import MediaDomain
from aisim.domains.regulatory import RegulatoryDomain
from aisim.domains.finance import FinanceDomain
from aisim.domains.corporate import CorporateDomain
from aisim.components.military import Military
from aisim.engine.ecs import EntityRegistry, WorldState
from aisim.engine.event_bus import EventBus, SimEvent
from aisim.engine.event_stream import EventStream
from aisim.engine.checkpoint_writer import CheckpointWriter
from aisim.engine.graph_store import GraphStore
from aisim.engine.propagation import TickProcessor
from aisim.engine.scheduled_dispatcher import ScheduledEventDispatcher
from aisim.output import CSVRecorder
from aisim.scenario import Scenario


# Module-level cache of pre-built Kuzu graph snapshots, keyed by the scenario's
# base_data path. First World for a given data path builds the graph normally
# and snapshots the Kuzu DB directory; subsequent Worlds copytree from the
# snapshot instead of re-running load_trade_edges/load_alliance_edges/
# load_history_edges. Saves ~700ms per World init after the first one.
#
# Safe because: (a) graph loading is a pure function of the CSVs in base_data;
# (b) entity IDs are deterministic — EntityRegistry assigns them sequentially
# in the same order load_nations/corporations/shadow/history reads rows;
# (c) each World gets its own _graph_db_dir so per-World mutations are isolated.
# Each entry is a TemporaryDirectory object, not a path string. That way
# Python's built-in weakref.finalize on TemporaryDirectory cleans up the
# directory automatically if the interpreter exits without _cleanup_snapshot_cache
# running (e.g. atexit hooks skipped on os._exit). The atexit handler remains
# for deterministic cleanup on normal interpreter shutdown.
_KUZU_SNAPSHOT_CACHE: dict[str, tempfile.TemporaryDirectory] = {}
_KUZU_SNAPSHOT_LOCK = threading.Lock()


def _cleanup_snapshot_cache() -> None:
    """Remove all cached Kuzu snapshot dirs at process exit."""
    for snapshot_tmpdir in _KUZU_SNAPSHOT_CACHE.values():
        try:
            snapshot_tmpdir.cleanup()
        except Exception:
            pass
    _KUZU_SNAPSHOT_CACHE.clear()


atexit.register(_cleanup_snapshot_cache)


class World:
    """Data-driven simulation world loaded from a YAML scenario."""

    def __init__(self, scenario: Scenario, output_path: str | None = None,
                 parquet_dir: str | None = None,
                 coefficients: Coefficients | None = None,
                 *,
                 branch_manager: "BranchManager | None" = None,
                 branch_id: str | None = None) -> None:
        self.scenario = scenario
        self.registry = EntityRegistry()
        self.state = WorldState()
        if coefficients is not None:
            self.state.coefficients = coefficients
        self.stream = EventStream()
        self.dispatcher: ScheduledEventDispatcher | None = None  # set after domains
        self.bus = EventBus()

        # Phase 5: store branch binding (may be None for back-compat)
        self._branch_manager = branch_manager
        self._branch_id = branch_id

        if branch_manager is not None and branch_id is not None:
            # Branch-owned dirs: World binds its graph and checkpoint dirs to
            # the branch's persistent directories instead of creating fresh
            # TemporaryDirectory instances. The tmpdirs are None — we don't own
            # them; branch cleanup is handled by BranchManager.
            branch = branch_manager.get_branch(branch_id)
            self._graph_dir: str = branch.graph_dir
            self._checkpoint_dir: str = branch.checkpoint_dir
            self._graph_tmpdir = None
            self._checkpoint_tmpdir = None
            # graph_db_dir kept in sync for snapshot-cache helpers
            self._graph_db_dir = self._graph_dir
            self._graph_db_path = os.path.join(self._graph_db_dir, "graph.db")
            self._graph_from_cache = False   # branch dirs are not in the module cache
            self.graph = GraphStore(self._graph_dir)
        else:
            # Back-compat: self-owning temp dirs (Phase 4 behavior).
            # GraphStore is Kuzu-backed; each World gets an isolated DB file so
            # multiple worlds (e.g. sensitivity runs) can coexist. Using
            # TemporaryDirectory (not mkdtemp) so that if a caller forgets
            # to call cleanup()/close(), Python still removes the directory
            # on GC of the World (via TemporaryDirectory's internal
            # weakref.finalize) or at interpreter exit.
            self._graph_tmpdir = tempfile.TemporaryDirectory(prefix="aisim_graph_")
            self._graph_db_dir = self._graph_tmpdir.name
            self._graph_dir = self._graph_db_dir
            self._graph_db_path = os.path.join(self._graph_db_dir, "world.kuzu")
            # True when the Kuzu DB was restored from a module-level cache — in
            # that case load_trade_edges / load_alliance_edges / load_history_edges
            # are skipped in _load_data because the edges are already present.
            self._graph_from_cache: bool = self._try_restore_graph_from_cache()
            self.graph = GraphStore(self._graph_db_path)

            # Phase 4: checkpoint directory for temporal reconstruction.
            # Own TemporaryDirectory (not mkdtemp) so cleanup happens even if
            # caller forgets .close() or if the process exits mid-run.
            self._checkpoint_tmpdir = tempfile.TemporaryDirectory(
                prefix="aisim_ckpt_"
            )
            self._checkpoint_dir = self._checkpoint_tmpdir.name

        self._checkpoint_interval_ticks: float = 30.0
        self._next_checkpoint_tick: float = 30.0

        self.economics = EconomicsDomain()
        self.geopolitics = GeopoliticsDomain()
        self.military = MilitaryDomain()
        self.demographics = DemographicsDomain()
        self.technology = TechnologyDomain()
        self.energy = EnergyDomain()
        self.climate = ClimateDomain()
        self.social = SocialDomain()
        self.media = MediaDomain()
        self.regulatory = RegulatoryDomain()
        self.finance = FinanceDomain()
        self.corporate = CorporateDomain()
        self.domains = [
            self.economics, self.geopolitics, self.military, self.demographics, self.technology,
            self.energy, self.climate, self.social, self.media, self.regulatory, self.finance,
            self.corporate,
        ]
        self.dispatcher = ScheduledEventDispatcher(self.domains)

        self._recorder: CSVRecorder | None = None
        if output_path is not None:
            self._recorder = CSVRecorder(output_path)

        self.provenance = ProvenanceStore(memory_depth=100_000, parquet_dir=parquet_dir, flush_threshold=500)
        self.anomaly_detector = AnomalyDetector()
        self.volatility = VolatilityTracker()
        self.quiet = False

        self._event_persist_buffer: list[dict] = []
        self._event_persist_flush_threshold: int = 50

        # Optional per-run sink called for every SimEvent pulled from the
        # stream before dispatch.  Set by the API server simulate endpoint
        # to persist rows into the session_events DuckDB table.
        # Signature: (SimEvent) -> None.  Exceptions are silently swallowed
        # so a bad sink can never break the simulation.
        self._event_sink: "Callable[[SimEvent], None] | None" = None

        # Track which entity names are nations (not trade/alliance entities)
        self._nation_names: list[str] = []

        self._load_data()
        self._apply_overrides()
        self._schedule_events()
        self._register_recurring_events()
        self._load_gdelt_archive()   # NEW: Phase 6

        # Phase 5: if this is a forked scenario, hydrate ECS from the nearest
        # component checkpoint and shift simulation time to fork_tick.
        if self.scenario.fork_from is not None:
            from aisim.engine import ecs_snapshot
            from aisim.engine.checkpoint_writer import CheckpointManager
            mgr = CheckpointManager(self._checkpoint_dir)
            fork_tick = float(self.scenario.fork_from)
            nearest = mgr.nearest_before(fork_tick)
            if nearest is not None and mgr.has_components(nearest):
                ecs_snapshot.load(mgr.components_path_for(nearest), self.state)
            self._prune_events_before(fork_tick)
            self.stream._now = fork_tick
            self._next_checkpoint_tick = max(
                self._next_checkpoint_tick,
                fork_tick + self._checkpoint_interval_ticks,
            )

        # Phase 4: write a tick-0 checkpoint so state_at(tick < 30) has a
        # base to reconstruct from. Bootstrap edges logged their creation
        # as "create" Mutation rows that don't record full property values
        # (only existence) — without this snapshot, pre-first-checkpoint
        # reconstruction would see empty/default-valued edges.
        CheckpointWriter(self._checkpoint_dir).write(
            self.graph, tick=0.0, world_state=self.state,
        )

        from aisim.engine.consequence_engine import ConsequenceEngine

        # Close over `registry` (a local), NOT `self`. Using `self` would
        # create a cycle: World -> ConsequenceEngine -> entity_name_lookup
        # -> cell(self) -> World, preventing refcount-based cleanup and
        # causing TemporaryDirectory.__del__ to fire only on cycle-GC.
        _registry = self.registry
        def _name_of(eid: int, _reg=_registry) -> str:
            try:
                return _reg.name_of(eid)
            except Exception:
                return "?"

        # min_weight=1e-10 because TRADES_WITH edges carry weight =
        # dependency_score / 3650 (daily attenuation of yearly impact),
        # which makes real weights O(1e-7). The default spec-value of
        # 0.05 would filter out every trade edge. edge_type_filter in
        # ConsequenceEngine already prevents ALLIED_WITH explosion, so
        # we don't need min_weight as a structural-explosion guard.
        # max_depth=3 keeps path count bounded on the real graph
        # (~3,400 paths from russia at depth 3 on a baseline scenario).
        self.consequence_engine = ConsequenceEngine(
            domains=self.domains,
            entity_name_lookup=_name_of,
            max_depth=3,
            min_weight=1e-10,
            confidence_floor=0.0,
        )

        from aisim.evolution.structural_mutator import StructuralMutator
        structural_mutator = StructuralMutator()
        self.processor = TickProcessor(
            world=self.state,
            graph=self.graph,
            bus=self.bus,
            domains=self.domains,
            consequence_engine=self.consequence_engine,
            structural_mutator=structural_mutator,
        )

        from aisim.engine.rules import RuleEngine

        db_path = "data/simulation.duckdb"
        if os.path.exists(db_path):
            self.rule_engine = RuleEngine(db_path)
        else:
            self.rule_engine = None

        # Pass to processor
        self.processor.rule_engine = self.rule_engine

    @classmethod
    def from_scenario(cls, path: str, output_path: str | None = None,
                      parquet_dir: str | None = None,
                      coefficients: Coefficients | None = None,
                      *,
                      branch_manager: "BranchManager | None" = None,
                      branch_id: str | None = None) -> "World":
        scenario = Scenario.load(path)
        return cls(scenario, output_path=output_path, parquet_dir=parquet_dir,
                   coefficients=coefficients,
                   branch_manager=branch_manager,
                   branch_id=branch_id)

    @property
    def nation_names(self) -> list[str]:
        return list(self._nation_names)

    # ------------------------------------------------------------------
    # Kuzu snapshot cache
    # ------------------------------------------------------------------

    def _try_restore_graph_from_cache(self) -> bool:
        """If a cached Kuzu snapshot exists for this scenario's base_data,
        copy it into this World's graph_db_dir and return True. Otherwise
        return False so __init__ / _load_data builds the graph fresh.
        """
        base_key = os.path.abspath(self.scenario.base_data)
        with _KUZU_SNAPSHOT_LOCK:
            snapshot_tmpdir = _KUZU_SNAPSHOT_CACHE.get(base_key)
        if snapshot_tmpdir is None:
            return False
        snapshot_path = snapshot_tmpdir.name
        if not os.path.isdir(snapshot_path):
            return False
        # Copy every file in the snapshot dir into our graph_db_dir.
        # Kuzu uses "<name>.kuzu" (main) and "<name>.kuzu.wal" (WAL) files;
        # copying both preserves exact state.
        for fname in os.listdir(snapshot_path):
            src = os.path.join(snapshot_path, fname)
            dst = os.path.join(self._graph_db_dir, fname)
            if os.path.isfile(src):
                shutil.copyfile(src, dst)
        return True

    def _snapshot_graph_to_cache(self) -> None:
        """Snapshot this World's Kuzu DB into the module cache so subsequent
        Worlds with the same base_data can skip graph build. Called once
        per distinct base_data path.
        """
        base_key = os.path.abspath(self.scenario.base_data)
        with _KUZU_SNAPSHOT_LOCK:
            if base_key in _KUZU_SNAPSHOT_CACHE:
                return  # another World already built the cache
            # Force Kuzu to checkpoint the WAL into the main file so the
            # snapshot captures all committed data. Reopen the connection
            # after so _load_data's remaining edits (if any) still work.
            self.graph._conn.execute("CHECKPOINT;")
            snapshot_tmpdir = tempfile.TemporaryDirectory(prefix="aisim_kuzu_snap_")
            for fname in os.listdir(self._graph_db_dir):
                src = os.path.join(self._graph_db_dir, fname)
                dst = os.path.join(snapshot_tmpdir.name, fname)
                if os.path.isfile(src):
                    shutil.copyfile(src, dst)
            # Store the TemporaryDirectory object so its own finalize +
            # our atexit handler both keep the directory alive. Holding
            # the object here (not just the path) is what lets Python
            # clean up the directory reliably on GC / exit.
            _KUZU_SNAPSHOT_CACHE[base_key] = snapshot_tmpdir

    def _load_data(self) -> None:
        base = self.scenario.base_data

        tf_path = os.path.join(base, "..", "transfer_functions.yaml")
        if os.path.exists(tf_path):
            from aisim.engine.transfer_functions import load_transfer_functions_from_config
            load_transfer_functions_from_config(tf_path)

        nations_path = os.path.join(base, "nations.csv")
        load_nations(nations_path, self.registry, self.state)

        # Record nation names before loading trade/alliance entities
        with open(nations_path) as f:
            for row in csv.DictReader(f):
                self._nation_names.append(row["name"])

        # Sync nation entities into Kuzu before any edges are added. This is
        # idempotent — if we restored the graph from cache, the nodes are
        # already there and this is a no-op.
        self.graph.sync_entities(self.registry, entity_type="nation")

        trade_path = os.path.join(base, "trade.csv")
        if os.path.exists(trade_path) and not self._graph_from_cache:
            load_trade_edges(trade_path, self.registry, self.graph)

        alliances_path = os.path.join(base, "alliances.csv")
        if os.path.exists(alliances_path) and not self._graph_from_cache:
            load_alliance_edges(alliances_path, self.registry, self.graph)

        profiles_path = os.path.join(base, "profiles.csv")
        load_profiles(profiles_path, self.registry, self.state)

        military_path = os.path.join(base, "military.csv")
        if os.path.exists(military_path):
            load_military(military_path, self.registry, self.state)

        demographics_path = os.path.join(base, "demographics.csv")
        if os.path.exists(demographics_path):
            load_demographics(demographics_path, self.registry, self.state)

        technology_path = os.path.join(base, "technology.csv")
        if os.path.exists(technology_path):
            load_technology(technology_path, self.registry, self.state)

        corps_path = os.path.join(base, "corporations.csv")
        if os.path.exists(corps_path):
            load_corporations(corps_path, self.registry, self.state)
            self.graph.sync_entities(self.registry, entity_type="corporation")

        shadow_path = os.path.join(base, "shadow_entities.csv")
        if os.path.exists(shadow_path):
            load_corporations(shadow_path, self.registry, self.state)
            self.graph.sync_entities(self.registry, entity_type="shadow")

        history_path = os.path.join(base, "history.csv")
        if os.path.exists(history_path):
            load_history(history_path, self.registry, self.state)
            if not self._graph_from_cache:
                load_history_edges(history_path, self.registry, self.graph)

        energy_path = os.path.join(base, "energy.csv")
        if os.path.exists(energy_path):
            load_energy(energy_path, self.registry, self.state)

        climate_path = os.path.join(base, "climate.csv")
        if os.path.exists(climate_path):
            load_climate(climate_path, self.registry, self.state)

        social_path = os.path.join(base, "social.csv")
        if os.path.exists(social_path):
            load_social(social_path, self.registry, self.state)

        media_path = os.path.join(base, "media.csv")
        if os.path.exists(media_path):
            load_media(media_path, self.registry, self.state)

        regulatory_path = os.path.join(base, "regulatory.csv")
        if os.path.exists(regulatory_path):
            load_regulatory(regulatory_path, self.registry, self.state)

        finance_path = os.path.join(base, "finance.csv")
        if os.path.exists(finance_path):
            load_finance(finance_path, self.registry, self.state)

        # If we built the graph fresh, snapshot it into the module cache so
        # subsequent Worlds for this base_data can restore instead of rebuild.
        if not self._graph_from_cache:
            self._snapshot_graph_to_cache()

    def _apply_overrides(self) -> None:
        for entity_name, fields in self.scenario.overrides.items():
            eid = self.registry.id_of(entity_name)
            for dotted_field, value in fields.items():
                component_name, field_name = dotted_field.split(".", 1)
                component_map = {
                    "economy": Economy,
                    "behavior": BehaviorProfile,
                }
                comp_type = component_map.get(component_name.lower())
                if comp_type is None:
                    continue
                comp = self.state.get_component(eid, comp_type)
                if comp is not None:
                    setattr(comp, field_name, value)

    def _schedule_events(self) -> None:
        for event_def in self.scenario.events:
            source_id = self.registry.id_of(event_def["source"])
            raw_target = event_def.get("target")
            target_id = self.registry.id_of(raw_target) if raw_target is not None else None
            tick = float(event_def["tick"])
            event = SimEvent(
                time=tick, priority=1,
                event_type=event_def["type"],
                source=source_id, target=target_id,
                payload=event_def.get("payload", {}),
                caused_by=[],
                origin="scenario",
            )
            self.stream.enqueue(event)

        # Load events from event database if specified
        if self.scenario.event_database and os.path.isdir(self.scenario.event_database):
            from aisim.data.events import load_event_timeline, validate_event_names

            raw_events = load_event_timeline(
                self.scenario.event_database,
                start_date=self.scenario.start_date,
            )

            # Validate names against registry
            known_names = set(self.registry._name_to_id.keys())
            resolved, unresolved = validate_event_names(raw_events, known_names)

            if unresolved:
                import warnings
                warnings.warn(f"Unresolved entity names in events: {unresolved}")

            # Schedule resolved events
            for event_def in resolved:
                source_id = self.registry.id_of(event_def["source"])
                raw_target = event_def.get("target")
                target_id = self.registry.id_of(raw_target) if raw_target else None
                tick = float(event_def["tick"])

                event = SimEvent(
                    time=tick, priority=event_def.get("priority", 1),
                    event_type=event_def["type"],
                    source=source_id, target=target_id,
                    payload=event_def.get("payload", {}),
                    caused_by=[],
                    origin="gdelt",
                )
                self.stream.enqueue(event)

    def _register_recurring_events(self) -> None:
        """Register all domain heartbeats as recurring events on the stream.

        Each domain's update_continuous is represented by a specific
        event_type. ScheduledEventDispatcher routes those events to the
        right domain with the right dt. Keep in sync with SCHEDULED_ROUTES
        in aisim/engine/scheduled_dispatcher.py.
        """
        # (event_type, start_tick, interval)
        schedule: list[tuple[str, float, float]] = [
            ("economic_daily_update",      1.0,  1.0),
            ("geopolitical_weekly_review", 7.0,  7.0),
            ("military_weekly_assessment", 7.0,  7.0),
            ("demographic_monthly_report", 30.0, 30.0),
            ("technology_monthly_review",  15.0, 30.0),  # offset by 15 days
            ("energy_weekly_update",       3.0,  7.0),   # offset by 3
            ("climate_quarterly_update",   90.0, 90.0),
            ("social_biweekly_pulse",      14.0, 14.0),
            ("media_biweekly_cycle",       14.0, 14.0),
            ("regulatory_monthly_review",  30.0, 30.0),
            ("finance_weekly_update",      7.0,  7.0),
            ("corporate_monthly_report",   30.0, 30.0),
        ]
        for event_type, start, interval in schedule:
            self.stream.schedule_recurring(
                event_type=event_type,
                source_eid=0,
                interval_ticks=interval,
                start_tick=start,
            )

    def _load_gdelt_archive(self) -> None:
        """Phase 6: if scenario.event_archive is set, enqueue archive events."""
        if self.scenario.event_archive is None:
            return
        from datetime import date
        from aisim.evolution.gdelt_archive import GDELTArchive
        from aisim.engine.event_bus import SimEvent

        archive = GDELTArchive(self.scenario.event_archive)
        start = date.fromisoformat(self.scenario.start_date)

        if self.scenario.date_range is not None:
            date_start = date.fromisoformat(self.scenario.date_range[0])
            date_end = date.fromisoformat(self.scenario.date_range[1])
        else:
            dates = archive.list_dates()
            if not dates:
                return
            date_start = dates[0]
            date_end = dates[-1]

        for archived in archive.read(date_start, date_end):
            if archived.source_eid is None:
                continue
            tick = (archived.date - start).days
            if tick < 0:
                continue
            event = SimEvent(
                time=float(tick), priority=3,
                event_type=archived.aisim_event_type,
                source=archived.source_eid,
                target=archived.target_eid,
                payload={
                    "goldstein_scale": archived.goldstein,
                    "num_mentions": archived.num_mentions,
                    "cameo_code": archived.cameo_code,
                    "gdelt_source": True,
                    "gdelt_event_id": archived.event_id,
                },
                caused_by=[],
                origin="gdelt",
            )
            self.stream.enqueue(event)

    def _record_analysis(self, changes, current_time: float) -> None:
        self.provenance.record_many(changes)
        for c in changes:
            if isinstance(c.old_value, (int, float)) and isinstance(c.new_value, (int, float)):
                self.anomaly_detector.record_delta(c.entity_id, c.field, c.new_value - c.old_value)
                self.volatility.record_change(c.entity_id, current_time)
        self.volatility.update(current_time)

    def _print_changes(self, time: float, changes, event: SimEvent | None = None) -> None:
        if event:
            source_name = self.registry.name_of(event.source)
            target_name = (self.registry.name_of(event.target)
                           if event.target is not None else "global")
            print(f"\n[Day {time:.0f}] EVENT: {event.event_type} | "
                  f"{source_name} -> {target_name}")
            print(f"  Payload: {event.payload}")

        for c in changes:
            try:
                entity_name = self.registry.name_of(c.entity_id)
            except KeyError:
                entity_name = str(c.entity_id)
            if isinstance(c.old_value, float) and isinstance(c.new_value, float):
                delta = c.new_value - c.old_value
                direction = "+" if delta > 0 else ""
                if abs(c.old_value) > 1e6:
                    print(f"  {entity_name}.{c.component}.{c.field}: "
                          f"{c.old_value:.2e} -> {c.new_value:.2e} "
                          f"({direction}{delta:.2e}) [{c.trigger}]")
                else:
                    print(f"  {entity_name}.{c.component}.{c.field}: "
                          f"{c.old_value:.4f} -> {c.new_value:.4f} "
                          f"({direction}{delta:.4f}) [{c.trigger}]")
            else:
                print(f"  {entity_name}.{c.component}.{c.field}: "
                      f"{c.old_value} -> {c.new_value} [{c.trigger}]")

    def run(self) -> None:
        self.run_to(float(self.scenario.duration_ticks))
        if self._recorder is not None:
            self._recorder.close()

    def run_to(self, until_tick: float) -> None:
        """Drain the event stream up to and including ``until_tick``.

        Non-scheduled events (scenario, GDELT, cascade, threshold,
        hypothetical) are persisted as Kuzu Event nodes BEFORE dispatch
        so ConsequenceEngine can write AFFECTS edges pointing from them.
        Scheduled events (heartbeat replacements) continue to use the
        batched persistence path for performance.

        Triggered (threshold) events collected by the processor are
        drained but not re-enqueued onto the stream — matching Phase 2
        behavior. Phase 6 will route them somewhere useful.
        """
        from aisim.engine.graph_cache import GraphCache

        while self.stream.peek() <= until_tick:
            event = self.stream.next()
            if event is None:
                break

            # Phase 4: Trigger periodic checkpoints when the NEXT event's
            # tick is strictly past the next scheduled checkpoint. At that
            # point all events at ckpt_tick and earlier have been fully
            # dispatched, so the snapshot reflects POST-tick state. This
            # pairs with the temporal_view replay filter `m.tick > ckpt`,
            # which expects the checkpoint to already include tick-ckpt
            # mutations.
            while event.time > self._next_checkpoint_tick:
                CheckpointWriter(self._checkpoint_dir).write(
                    self.graph, tick=self._next_checkpoint_tick,
                    world_state=self.state,
                )
                self._next_checkpoint_tick += self._checkpoint_interval_ticks

            if event.origin != "scheduled":
                # Persist immediately and assign event_id so
                # ConsequenceEngine can attach AFFECTS edges.
                event.event_id = self.graph.create_event(
                    event_type=event.event_type,
                    tick=float(event.time),
                    severity=str(event.payload.get("severity", "")),
                    source_eid=int(event.source) if event.source else 0,
                    target_eid=event.target,
                    origin=event.origin,
                    payload=self._serialize_payload(event.payload),
                )
                # Optional external sink — called after event_id is assigned so
                # the sink sees the Kuzu-generated integer ID on the event object.
                if self._event_sink is not None:
                    try:
                        self._event_sink(event)
                    except Exception:
                        pass
                # Apply relationship mutations after sink so handlers see
                # the fully-dispatched event with its assigned event_id.
                from aisim.engine.relationship_mutations import apply_mutation
                apply_mutation(event, self)
            else:
                # Scheduled events: batched persistence path for performance.
                self._event_persist_buffer.append({
                    "event_type": event.event_type,
                    "tick": float(event.time),
                    "severity": str(event.payload.get("severity", "")),
                    "source_eid": int(event.source) if event.source else 0,
                    "target_eid": event.target,
                    "origin": event.origin,
                    "payload": self._serialize_payload(event.payload),
                })
                if len(self._event_persist_buffer) >= self._event_persist_flush_threshold:
                    self._flush_event_buffer()

            graph_view = GraphCache(self.graph)
            changes = self.processor.process_event(
                event=event,
                graph_view=graph_view,
                dispatcher=self.dispatcher,
                current_time=event.time,
            )

            if self._recorder is not None:
                self._recorder.record_many(changes)
            self._record_analysis(changes, current_time=event.time)

            if not self.quiet:
                # Only print with event context for non-scheduled events; for
                # scheduled events only print if changes are interesting.
                if event.origin == "scheduled":
                    if changes:
                        self._print_changes(event.time, changes)
                else:
                    self._print_changes(event.time, changes, event=event)

            # Drain-and-drop triggered events (Phase 2 semantics preserved;
            # Phase 6 will route them somewhere useful).
            self.processor.take_pending_triggered()

        # Flush remaining buffered scheduled events at loop end.
        self._flush_event_buffer()

        # Phase 4: flush pending checkpoints out to `until_tick`. The
        # in-loop checkpoint only fires when a later event arrives past
        # the boundary, so runs that end exactly on (or just past) a
        # checkpoint boundary would otherwise miss their final snapshot.
        while self._next_checkpoint_tick <= until_tick:
            CheckpointWriter(self._checkpoint_dir).write(
                self.graph, tick=self._next_checkpoint_tick,
                world_state=self.state,
            )
            self._next_checkpoint_tick += self._checkpoint_interval_ticks

        # Phase 5: update branch last_tick on the BranchManager.
        if self._branch_manager is not None and self._branch_id is not None:
            self._branch_manager.update_last_tick(
                self._branch_id, float(until_tick),
            )

    def _prune_events_before(self, fork_tick: float) -> None:
        """Drop events in the stream whose time <= fork_tick, so a forked
        World doesn't re-dispatch events that already happened on the parent."""
        import heapq
        kept = [item for item in self.stream._queue if item[0] > fork_tick]
        heapq.heapify(kept)
        self.stream._queue = kept

    def _flush_event_buffer(self) -> None:
        if not self._event_persist_buffer:
            return
        self.graph.bulk_create_events(self._event_persist_buffer)
        self._event_persist_buffer = []

    @staticmethod
    def _serialize_payload(payload: dict) -> str:
        import json
        try:
            return json.dumps(payload, default=str)
        except Exception:
            return "{}"

    def cleanup(self) -> None:
        """Clean up resources. Call after extracting results from calibration runs."""
        self.close()
        # Clean up esper world context to prevent memory leaks
        try:
            import esper
            esper.switch_world(self.state._world_name)
            esper._entities.clear()
        except Exception:
            pass

    def close(self) -> None:
        self.provenance.close()
        # Release the Kuzu graph database first, then its temp dir.
        try:
            self.graph.close()
        except Exception:
            pass
        # Phase 5: _graph_tmpdir is None when dirs are branch-owned.
        if self._graph_tmpdir is not None:
            try:
                self._graph_tmpdir.cleanup()
            except Exception:
                pass
        # Phase 4: clean up checkpoint tmpdir.
        # Phase 5: _checkpoint_tmpdir is None when dirs are branch-owned.
        if self._checkpoint_tmpdir is not None:
            try:
                self._checkpoint_tmpdir.cleanup()
            except Exception:
                pass
