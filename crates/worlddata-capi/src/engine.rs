// SPDX-License-Identifier: MIT OR Apache-2.0
//! `wd_engine_t` implementation:
//! - `WD_MODE_DEMO`: ZERO network threads, ZERO sockets constructed, 100%
//!   deterministic outputs seeded by `(seed, demo_epoch_unix, tick)`.
//! - `WD_MODE_LIVE`: Bounded background Rust worker thread pool polling
//!   subscribed channels via `SourceRegistry::builtin()` + 1 Hz real OS
//!   telemetry via `worlddata_sources::metrics::Metrics`, publishing immutable
//!   `Arc` snapshots and invoking `on_wake(on_wake_user)`.

use crate::archives::acquire_archive_snapshot;
use crate::catalog::catalog;
use crate::snapshot_model::{SnapshotBuilder, WdSnapshot};
use crate::snapshots::{
    acquire_demo_or_local_snapshot, fill_host_metrics, normalize_upstream_snapshot,
};
use crate::types::*;
use std::collections::{BTreeMap, BTreeSet, HashMap, VecDeque};
use std::ffi::c_void;
use std::sync::atomic::{AtomicBool, AtomicU8, AtomicU32, Ordering};
use std::sync::{Arc, Condvar, Mutex};
use std::thread::{self, JoinHandle};
use std::time::{Duration, Instant};
use worlddata_catalog::{SourceKind, channel_by_key};
use worlddata_sources::metrics::Metrics;
use worlddata_sources::registry::SourceRegistry;
use worlddata_sources::snapshot::Snapshot;
use worlddata_sources::{FetchContext, SourcePayload};

const LIVE_WORKER_COUNT: usize = 4;
const MAX_QUEUE_LEN: usize = 256;

#[derive(Clone)]
struct WakeHook {
    cb: WdWakeFn,
    user_addr: usize,
}

impl WakeHook {
    fn fire(&self) {
        if let Some(f) = self.cb {
            unsafe { f(self.user_addr as *mut c_void) };
        }
    }
}

#[derive(Clone)]
struct LiveCached {
    snapshot: Arc<Snapshot>,
    fetched_at: Instant,
    next_poll: Instant,
}

struct SharedState {
    subscriptions: BTreeMap<String, i32>,
    live_cache: HashMap<(String, i32), LiveCached>,
    live_errors: HashMap<String, String>,
    live_host: Option<Arc<Snapshot>>,
    dirty_indices: BTreeSet<u32>,
}

struct WorkQueue {
    jobs: VecDeque<(String, i32)>,
    in_flight: BTreeSet<(String, i32)>,
    stop: bool,
}

struct LiveRuntime {
    stop_flag: Arc<AtomicBool>,
    queue: Arc<(Mutex<WorkQueue>, Condvar)>,
    handles: Vec<JoinHandle<()>>,
}

impl LiveRuntime {
    fn shutdown(self) {
        self.stop_flag.store(true, Ordering::SeqCst);
        if let Ok(mut q) = self.queue.0.lock() {
            q.stop = true;
        }
        self.queue.1.notify_all();
        for h in self.handles {
            let _ = h.join();
        }
    }
}

pub struct WdEngine {
    mode: AtomicU32,
    commercial_only: Arc<AtomicU8>,
    seed: u64,
    demo_epoch_unix: u64,
    wake: WakeHook,
    shared: Arc<Mutex<SharedState>>,
    runtime: Mutex<Option<LiveRuntime>>,
}

impl WdEngine {
    pub fn new(cfg: Option<WdConfig>) -> Self {
        let (mode, seed, epoch, comm, cb, user) = match cfg {
            Some(c) => (
                if c.mode == WD_MODE_LIVE {
                    WD_MODE_LIVE
                } else {
                    WD_MODE_DEMO
                },
                if c.seed == 0 {
                    0x98C7_BE98_2026_0001
                } else {
                    c.seed
                },
                if c.demo_epoch_unix == 0 {
                    1_798_574_400
                } else {
                    c.demo_epoch_unix
                },
                u8::from(c.commercial_only != 0),
                c.on_wake,
                c.on_wake_user as usize,
            ),
            None => (
                WD_MODE_DEMO,
                0x98C7_BE98_2026_0001,
                1_798_574_400,
                0,
                None,
                0,
            ),
        };

        let engine = Self {
            mode: AtomicU32::new(WD_MODE_DEMO),
            commercial_only: Arc::new(AtomicU8::new(comm)),
            seed,
            demo_epoch_unix: epoch,
            wake: WakeHook {
                cb,
                user_addr: user,
            },
            shared: Arc::new(Mutex::new(SharedState {
                subscriptions: BTreeMap::new(),
                live_cache: HashMap::new(),
                live_errors: HashMap::new(),
                live_host: None,
                dirty_indices: BTreeSet::new(),
            })),
            runtime: Mutex::new(None),
        };
        if mode == WD_MODE_LIVE {
            engine.set_mode(WD_MODE_LIVE);
        }
        engine
    }

    pub fn mode(&self) -> u32 {
        self.mode.load(Ordering::Acquire)
    }

    pub fn commercial_only(&self) -> bool {
        self.commercial_only.load(Ordering::Acquire) != 0
    }

    pub fn set_commercial_only(&self, enabled: bool) {
        self.commercial_only
            .store(u8::from(enabled), Ordering::Release);
        if self.mode() == WD_MODE_LIVE {
            self.enqueue_all_subscriptions();
        }
    }

    pub fn set_mode(&self, new_mode: u32) {
        let target = if new_mode == WD_MODE_LIVE {
            WD_MODE_LIVE
        } else {
            WD_MODE_DEMO
        };
        let prev = self.mode.swap(target, Ordering::AcqRel);
        if target == WD_MODE_LIVE && prev != WD_MODE_LIVE {
            self.start_live_runtime();
            self.enqueue_all_subscriptions();
        } else if target == WD_MODE_DEMO
            && let Ok(mut guard) = self.runtime.lock()
            && let Some(rt) = guard.take()
        {
            rt.shutdown();
        }
    }

    pub fn subscribe(&self, channel_key: &str, place_index: i32) {
        if channel_by_key(channel_key).is_none() {
            return;
        }
        if let Ok(mut guard) = self.shared.lock() {
            guard
                .subscriptions
                .insert(channel_key.to_string(), place_index.max(0));
            if let Some(idx) = catalog().channel_find(channel_key) {
                guard.dirty_indices.insert(idx);
            }
        }
        if self.mode() == WD_MODE_LIVE {
            self.enqueue_poll(channel_key, place_index.max(0));
        }
    }

    pub fn unsubscribe_all(&self) {
        if let Ok(mut guard) = self.shared.lock() {
            guard.subscriptions.clear();
        }
    }

    pub fn request_poll(&self, channel_key: &str) {
        let place = self
            .shared
            .lock()
            .ok()
            .and_then(|g| g.subscriptions.get(channel_key).copied())
            .unwrap_or(0);
        if self.mode() == WD_MODE_LIVE {
            self.enqueue_poll(channel_key, place);
        } else if let Ok(mut g) = self.shared.lock()
            && let Some(idx) = catalog().channel_find(channel_key)
        {
            g.dirty_indices.insert(idx);
        }
    }

    pub fn poll_dirty(&self, out_indices: &mut [u32]) -> u32 {
        let Ok(mut guard) = self.shared.lock() else {
            return 0;
        };
        let mut written = 0usize;
        while written < out_indices.len() {
            let Some(first) = guard.dirty_indices.pop_first() else {
                break;
            };
            out_indices[written] = first;
            written += 1;
        }
        written as u32
    }

    pub fn host_metrics(&self, tick: u64, out: &mut WdHostMetrics) -> i32 {
        if self.mode() == WD_MODE_LIVE
            && let Ok(guard) = self.shared.lock()
            && let Some(live_snap) = &guard.live_host
            && let Some(host) = &live_snap.host
        {
            fill_host_metrics(host, out);
            return WD_OK;
        }
        let snap = worlddata_sources::metrics::demo::snapshot(
            self.seed,
            self.demo_epoch_unix.wrapping_add(tick),
        );
        if let Some(host) = &snap.host {
            fill_host_metrics(host, out);
            WD_OK
        } else {
            WD_ERR
        }
    }

    pub fn acquire_snapshot(
        &self,
        channel_key: &str,
        place_idx: i32,
        tick: u64,
    ) -> Option<WdSnapshot> {
        let meta = channel_by_key(channel_key)?;
        let norm_place = place_idx.max(0);
        let comm_only = self.commercial_only();

        // Commercial guardrail check
        if comm_only && !meta.is_commercial_ready() {
            let prov = meta.provider_for(true);
            let mut b = SnapshotBuilder::new(channel_key, meta.title, "ERR");
            b.observed_unix = self.demo_epoch_unix.wrapping_add(tick);
            b.error_msg = format!(
                "Blocked in commercial_only mode ({}): {}",
                prov.commercial_tier, prov.commercial_note
            );
            b.push_line(b.error_msg.clone());
            b.push_series_y("Commercial Policy Guardrail", "blocked", vec![0.0, 0.0]);
            return Some(b.finish());
        }

        // Pure Archive channels read directly from WorldData fixtures
        if meta.source == SourceKind::Archive
            && let Some(arch) = acquire_archive_snapshot(channel_key, norm_place)
        {
            return Some(arch);
        }

        // In LIVE mode, check cached live poll result first
        let mut live_host_arc = None;
        if self.mode() == WD_MODE_LIVE {
            let cached_snap = if let Ok(guard) = self.shared.lock() {
                live_host_arc = guard.live_host.clone();
                guard
                    .live_cache
                    .get(&(channel_key.to_string(), norm_place))
                    .or_else(|| guard.live_cache.get(&(channel_key.to_string(), 0)))
                    .cloned()
            } else {
                None
            };
            if let Some(entry) = cached_snap {
                let badge = if entry.fetched_at.elapsed() > Duration::from_secs(600) {
                    "STALE"
                } else if meta.source == SourceKind::Local {
                    "LOCAL"
                } else {
                    "LIVE"
                };
                return Some(normalize_upstream_snapshot(
                    channel_key,
                    badge,
                    &entry.snapshot,
                    self.demo_epoch_unix.wrapping_add(tick),
                ));
            }
            // Trigger background poll while serving immediate graceful fallback
            self.enqueue_poll(channel_key, norm_place);
        }

        Some(acquire_demo_or_local_snapshot(
            channel_key,
            norm_place,
            self.seed,
            self.demo_epoch_unix,
            tick,
            live_host_arc.as_ref(),
        ))
    }

    fn enqueue_all_subscriptions(&self) {
        let subs: Vec<(String, i32)> = self
            .shared
            .lock()
            .map(|g| {
                g.subscriptions
                    .iter()
                    .map(|(k, &v)| (k.clone(), v))
                    .collect()
            })
            .unwrap_or_default();
        for (key, place) in subs {
            self.enqueue_poll(&key, place);
        }
    }

    fn enqueue_poll(&self, channel_key: &str, place_idx: i32) {
        let Some(meta) = channel_by_key(channel_key) else {
            return;
        };
        if matches!(
            meta.source,
            SourceKind::Archive | SourceKind::Visual | SourceKind::Reference
        ) || matches!(
            channel_key,
            "globe" | "moon" | "system" | "transfers" | "trees"
        ) {
            return;
        }
        let Ok(rt_guard) = self.runtime.lock() else {
            return;
        };
        let Some(rt) = rt_guard.as_ref() else {
            return;
        };
        let job = (channel_key.to_string(), place_idx.max(0));
        if let Ok(mut q) = rt.queue.0.lock()
            && !q.stop
            && q.jobs.len() < MAX_QUEUE_LEN
            && !q.in_flight.contains(&job)
            && !q.jobs.contains(&job)
        {
            q.jobs.push_back(job);
            rt.queue.1.notify_one();
        }
    }

    fn start_live_runtime(&self) {
        let Ok(mut guard) = self.runtime.lock() else {
            return;
        };
        if guard.is_some() {
            return;
        }

        let stop_flag = Arc::new(AtomicBool::new(false));
        let queue = Arc::new((
            Mutex::new(WorkQueue {
                jobs: VecDeque::new(),
                in_flight: BTreeSet::new(),
                stop: false,
            }),
            Condvar::new(),
        ));
        let registry = Arc::new(SourceRegistry::builtin());
        let mut handles = Vec::with_capacity(LIVE_WORKER_COUNT + 2);

        // 1. Dedicated 1 Hz real OS host metrics sampler thread
        {
            let stop = Arc::clone(&stop_flag);
            let shared = Arc::clone(&self.shared);
            let wake = self.wake.clone();
            handles.push(thread::spawn(move || {
                let mut metrics = Metrics::new();
                // Initial baseline + quick 80ms delta sample so CPU % is populated immediately
                let initial = Arc::new(metrics.sample_with_tasks(true));
                if let Ok(mut g) = shared.lock() {
                    g.live_host = Some(initial);
                }
                for _ in 0..8 {
                    if stop.load(Ordering::Relaxed) {
                        return;
                    }
                    thread::sleep(Duration::from_millis(10));
                }
                while !stop.load(Ordering::Relaxed) {
                    let snap = Arc::new(metrics.sample_with_tasks(true));
                    let mut notify = false;
                    if let Ok(mut g) = shared.lock() {
                        g.live_host = Some(snap);
                        for key in ["system", "transfers", "trees"] {
                            if g.subscriptions.contains_key(key)
                                && let Some(idx) = catalog().channel_find(key)
                            {
                                g.dirty_indices.insert(idx);
                                notify = true;
                            }
                        }
                    }
                    if notify {
                        wake.fire();
                    }
                    for _ in 0..20 {
                        if stop.load(Ordering::Relaxed) {
                            return;
                        }
                        thread::sleep(Duration::from_millis(50));
                    }
                }
            }));
        }

        // 2. Periodic subscription scheduler thread
        {
            let stop = Arc::clone(&stop_flag);
            let shared = Arc::clone(&self.shared);
            let q_pair = Arc::clone(&queue);
            handles.push(thread::spawn(move || {
                while !stop.load(Ordering::Relaxed) {
                    for _ in 0..40 {
                        if stop.load(Ordering::Relaxed) {
                            return;
                        }
                        thread::sleep(Duration::from_millis(50));
                    }
                    let now_inst = Instant::now();
                    let due: Vec<(String, i32)> = if let Ok(g) = shared.lock() {
                        g.subscriptions
                            .iter()
                            .filter(|(k, p)| {
                                g.live_cache
                                    .get(&(k.as_str().to_string(), **p))
                                    .is_none_or(|c| now_inst >= c.next_poll)
                            })
                            .map(|(k, &p)| (k.clone(), p))
                            .collect()
                    } else {
                        Vec::new()
                    };
                    if !due.is_empty()
                        && let Ok(mut q) = q_pair.0.lock()
                        && !q.stop
                    {
                        for job in due {
                            if q.jobs.len() < MAX_QUEUE_LEN
                                && !q.in_flight.contains(&job)
                                && !q.jobs.contains(&job)
                            {
                                q.jobs.push_back(job);
                            }
                        }
                        q_pair.1.notify_all();
                    }
                }
            }));
        }

        // 3. Bounded worker pool polling `SourceRegistry::builtin()`
        for _ in 0..LIVE_WORKER_COUNT {
            let stop = Arc::clone(&stop_flag);
            let q_pair = Arc::clone(&queue);
            let reg = Arc::clone(&registry);
            let shared = Arc::clone(&self.shared);
            let comm = Arc::clone(&self.commercial_only);
            let wake = self.wake.clone();

            handles.push(thread::spawn(move || {
                let agent = worlddata_sources::providers::http::shared_agent();
                while !stop.load(Ordering::Relaxed) {
                    let job = {
                        let Ok(mut q) = q_pair.0.lock() else {
                            return;
                        };
                        while q.jobs.is_empty() && !q.stop {
                            let Ok(next_q) = q_pair.1.wait(q) else {
                                return;
                            };
                            q = next_q;
                        }
                        if q.stop {
                            return;
                        }
                        let Some(j) = q.jobs.pop_front() else {
                            continue;
                        };
                        q.in_flight.insert(j.clone());
                        j
                    };

                    if reg.get(&job.0).is_some() {
                        let place_u = job.1.max(0) as usize;
                        let ctx = FetchContext {
                            config: crate::snapshots::default_source_config(place_u),
                            place: place_u,
                            commercial_only: comm.load(Ordering::Acquire) != 0,
                            ..FetchContext::default()
                        };
                        match reg.poll(&job.0, agent, &ctx) {
                            Ok(acq) => {
                                if let SourcePayload::Snapshot(box_snap) = acq.payload {
                                    let delay = acq.retry_after.unwrap_or(60).clamp(15, 900);
                                    let now_i = Instant::now();
                                    if let Ok(mut g) = shared.lock() {
                                        g.live_errors.remove(&job.0);
                                        g.live_cache.insert(
                                            job.clone(),
                                            LiveCached {
                                                snapshot: Arc::new(*box_snap),
                                                fetched_at: now_i,
                                                next_poll: now_i + Duration::from_secs(delay),
                                            },
                                        );
                                        if let Some(idx) = catalog().channel_find(&job.0) {
                                            g.dirty_indices.insert(idx);
                                        }
                                    }
                                    wake.fire();
                                }
                            }
                            Err(err) => {
                                if let Ok(mut g) = shared.lock() {
                                    g.live_errors.insert(job.0.clone(), err.message);
                                }
                            }
                        }
                    }

                    if let Ok(mut q) = q_pair.0.lock() {
                        q.in_flight.remove(&job);
                    }
                }
            }));
        }

        *guard = Some(LiveRuntime {
            stop_flag,
            queue,
            handles,
        });
    }
}

impl Drop for WdEngine {
    fn drop(&mut self) {
        if let Ok(mut guard) = self.runtime.lock()
            && let Some(rt) = guard.take()
        {
            rt.shutdown();
        }
    }
}
