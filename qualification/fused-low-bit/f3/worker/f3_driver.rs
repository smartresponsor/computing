//! F3-only extension of the existing CUDA context and guard lifecycle.
use super::{
    c_void, fault, module_function, ptr, Api, ContextState, DeviceMem, Error, GuardedOutput,
    Instant, OutputLayout, Phase, PtxLoader, BLOCK, LAUNCH_LIMIT,
};
use crate::{PreparedF3, TimedPair, TimedStep, TimingSnapshot};
use computing_oracle::backend::sha256;
const IMAGE: &[u8] = include_bytes!("../f3-assets/f3-sm75.cubin");
const PIN: [u8; 32] = [
    0xf4, 0x3b, 0x63, 0xf3, 0xb0, 0x6a, 0x92, 0x13, 0x1c, 0x4e, 0x3f, 0x53, 0x92, 0xcc, 0x54, 0xb2,
    0x78, 0x3a, 0xd5, 0x7e, 0xe4, 0x98, 0xfd, 0x14, 0x67, 0xc0, 0x72, 0x01, 0x0e, 0x47, 0xb2, 0xd6,
];
/// Off by default; explicit candidate build still requires the native role and a sealed GO.
pub const F3_LIVE_ENABLED: bool = cfg!(feature = "f3-native-pair");
fn entry(arm: u8) -> Result<&'static [u8], Error> {
    match arm {
        0 => Ok(b"f3_group22\0"),
        1 => Ok(b"f3_group19\0"),
        2 => Ok(b"f3_blocks8\0"),
        3 => Ok(b"f3_predecoded\0"),
        _ => Err(fault("F3 arm")),
    }
}
fn load_image(api: &Api, arm: u8) -> Result<(*mut c_void, *mut c_void, *mut c_void), Error> {
    if IMAGE.len() != 27560 || sha256(IMAGE) != PIN {
        return Err(fault("F3 cubin pin"));
    }
    let mut module = ptr::null_mut();
    // SAFETY: immutable embedded ELF, complete lifetime through synchronous load.
    // Zero JIT options for an actual sm_75 cubin, not PTX.
    let rc = unsafe {
        (api.module_load)(
            &raw mut module,
            IMAGE.as_ptr().cast(),
            0,
            ptr::null_mut(),
            ptr::null_mut(),
        )
    };
    api.check(rc, "F3 cubin load")?;
    if module.is_null() {
        return Err(fault("F3 null module"));
    }
    let f = module_function(api, module, entry(arm)?)?;
    if f.is_null() {
        return Err(fault("F3 null function"));
    }
    Ok((module, f, f))
}
#[derive(Clone, Copy)]
struct F3Args {
    w: u64,
    s: u64,
    x: u64,
    y: u64,
    m: u32,
    k: u32,
    b: u32,
}
fn launch_f3(state: &ContextState, mut a: F3Args) -> Result<(), Error> {
    if !matches!((a.m, a.k), (576, 1536) | (1536, 576))
        || !matches!(a.b, 1 | 4)
        || [a.w, a.s, a.x, a.y].contains(&0)
        || !a.s.is_multiple_of(8)
        || !a.y.is_multiple_of(8)
    {
        return Err(fault("F3 launch bounds"));
    }
    state.admit_work()?;
    let mut params = [
        std::ptr::addr_of_mut!(a.w).cast::<c_void>(),
        std::ptr::addr_of_mut!(a.s).cast(),
        std::ptr::addr_of_mut!(a.x).cast(),
        std::ptr::addr_of_mut!(a.y).cast(),
        std::ptr::addr_of_mut!(a.m).cast(),
        std::ptr::addr_of_mut!(a.k).cast(),
        std::ptr::addr_of_mut!(a.b).cast(),
    ];
    let start = Instant::now();
    // SAFETY: selected F3 entry; four u64 device pointers plus M,K,B u32
    // values, all locals live through launch. Exact admitted grid/block.
    state.measured(Phase::LaunchSync, 0, || {
        state.within_context(|| {
            let rc = unsafe {
                (state.api.launch)(
                    state.ternary,
                    a.m,
                    a.b,
                    1,
                    BLOCK,
                    1,
                    1,
                    0,
                    ptr::null_mut(),
                    params.as_mut_ptr(),
                    ptr::null_mut(),
                )
            };
            state.checked_call(rc, "F3 cuLaunchKernel")?;
            let rc = unsafe { (state.api.sync)() };
            state.checked_call(rc, "F3 cuCtxSynchronize")?;
            if start.elapsed() > LAUNCH_LIMIT {
                state.poisoned.set(true);
                return Err(fault("F3 launch deadline"));
            }
            state.admit_work()?;
            state.launches.set(
                state
                    .launches
                    .get()
                    .checked_add(1)
                    .ok_or_else(|| fault("F3 launch count"))?,
            );
            Ok(())
        })
    })
}
/// Fresh context for one precisely admitted F3 cold/warm pair.
pub struct F3Loader {
    inner: PtxLoader,
    arm: u8,
}
impl F3Loader {
    /// Static refusal until a separate reviewed owner-authorized profile exists.
    /// # Errors
    /// Hold, identity, module, context or driver fault.
    pub fn open(input: &PreparedF3) -> Result<Self, Error> {
        if !F3_LIVE_ENABLED || !PtxLoader::e28_native_stage2_role_context() {
            return Err(fault("F3 LIVE HOLD"));
        }
        let arm = input.fixture.arm;
        let inner = PtxLoader::open_inner_with_module(true, true, |api| load_image(api, arm))?;
        Ok(Self { inner, arm })
    }
    fn compute(&self, input: &PreparedF3) -> Result<Vec<i64>, Error> {
        if self.arm != input.fixture.arm || self.inner.state.launches.get() >= 2 {
            return Err(fault("F3 binding/count"));
        }
        let state = &self.inner.state;
        let key = (10 + self.arm, sha256(&input.combined));
        let weight_ptr = {
            let mut cache = self
                .inner
                .cache
                .try_borrow_mut()
                .map_err(|_| fault("F3 cache"))?;
            if let Some(mem) = cache.get(&key) {
                mem.ptr
            } else {
                if !cache.is_empty() {
                    return Err(fault("F3 rebind"));
                }
                let mem = DeviceMem::upload(state, &input.combined)?;
                let weight_ptr = mem.ptr;
                state.weight_allocs.set(1);
                cache.insert(key, mem);
                weight_ptr
            }
        };
        let scale_ptr = weight_ptr
            .checked_add(u64::try_from(input.fixture.weight.len()).map_err(|_| fault("F3 offset"))?)
            .ok_or_else(|| fault("F3 scale pointer"))?;
        let activations = DeviceMem::upload(state, input.fixture.x)?;
        let out = GuardedOutput::new(state, OutputLayout::new(input.expected.len())?)?;
        let args = F3Args {
            w: weight_ptr,
            s: scale_ptr,
            x: activations.ptr,
            y: out.payload_ptr,
            m: u32::try_from(input.fixture.m).map_err(|_| fault("M"))?,
            k: u32::try_from(input.fixture.k).map_err(|_| fault("K"))?,
            b: u32::try_from(input.fixture.b).map_err(|_| fault("B"))?,
        };
        let result = launch_f3(state, args).and_then(|()| out.read());
        let released_x = activations.free();
        let released_y = out.free();
        released_x?;
        released_y?;
        let values = result?;
        state.output_guard_checks.set(
            state
                .output_guard_checks
                .get()
                .checked_add(1)
                .ok_or_else(|| fault("F3 guard count"))?,
        );
        Ok(values)
    }
    /// Close an otherwise unused held loader; no partial success claim.
    /// # Errors
    /// Context cleanup faults.
    pub fn close(self) -> Result<(), Error> {
        self.inner.close()
    }
}
fn elapsed(t: Instant) -> Result<u64, &'static str> {
    let n = u64::try_from(t.elapsed().as_nanos()).map_err(|_| "CLOCK")?;
    if n == 0 || n > 5_000_000_000 {
        Err("F3_DEADLINE")
    } else {
        Ok(n)
    }
}
#[derive(Clone, Copy)]
struct Observed {
    timing: TimingSnapshot,
    launches: u32,
    guards: u32,
    uploads: u32,
    live: u64,
}
trait PairSession {
    fn observe(&self) -> Option<Observed>;
    fn compute(&self, input: &PreparedF3) -> Result<Vec<i64>, Error>;
    fn release(&self) -> Result<(), Error>;
    fn close(self) -> Result<(), Error>;
}
impl PairSession for F3Loader {
    fn observe(&self) -> Option<Observed> {
        Some(Observed {
            timing: self.inner.timing_snapshot()?,
            launches: self.inner.launches(),
            guards: self.inner.output_guard_checks(),
            uploads: self.inner.weight_allocs(),
            live: self.inner.live_bytes(),
        })
    }
    fn compute(&self, i: &PreparedF3) -> Result<Vec<i64>, Error> {
        self.compute(i)
    }
    fn release(&self) -> Result<(), Error> {
        self.inner.release_weights()
    }
    fn close(self) -> Result<(), Error> {
        self.close()
    }
}
fn step(
    session: &impl PairSession,
    input: &PreparedF3,
    cold: bool,
) -> Result<TimedStep, &'static str> {
    let w = u64::try_from(input.combined.len()).map_err(|_| "SIZE")?;
    let transient =
        u64::try_from(input.fixture.x.len() + input.fixture.y.len() + 64).map_err(|_| "SIZE")?;
    let guarded = u64::try_from(input.fixture.y.len() + 64).map_err(|_| "SIZE")?;
    let before = session.observe().ok_or("F3_OBSERVE")?;
    let t = Instant::now();
    let output = session.compute(input).map_err(|_| "F3_COMPUTE")?;
    let wall = elapsed(t)?;
    if output != input.expected {
        return Err("F3_NUMERICAL");
    }
    let after = session.observe().ok_or("F3_OBSERVE")?;
    let d = after.timing.delta_since(before.timing).ok_or("F3_DELTA")?;
    let (calls, bytes, count) = if cold {
        (3, transient + w, 1)
    } else {
        (2, transient, 2)
    };
    for (p, c, b) in [
        (d.alloc, calls, bytes),
        (d.h2d, calls, bytes),
        (d.launch_sync, 1, 0),
        (d.d2h, 1, guarded),
        (d.free, 2, transient),
    ] {
        if p.calls != c || p.bytes != b || p.ns == 0 {
            return Err("F3_PHASE_COUNTS");
        }
    }
    let sum = [d.alloc.ns, d.h2d.ns, d.launch_sync.ns, d.d2h.ns, d.free.ns]
        .into_iter()
        .try_fold(0_u64, u64::checked_add)
        .ok_or("F3_OVERFLOW")?;
    if sum > wall
        || after.launches != count
        || after.guards != count
        || after.uploads != 1
        || after.live != w
    {
        return Err("F3_REUSE");
    }
    Ok(TimedStep {
        output,
        api_wall_ns: wall,
        phases: d,
        launches: after.launches,
        guard_checks: after.guards,
        weight_uploads: after.uploads,
        retained_bytes: after.live,
    })
}
fn execute_pair(session: impl PairSession, input: &PreparedF3) -> Result<TimedPair, &'static str> {
    let start = Instant::now();
    let result = (|| {
        let o = session.observe().ok_or("F3_OBSERVE")?;
        if o.timing != TimingSnapshot::default()
            || o.launches != 0
            || o.guards != 0
            || o.uploads != 0
            || o.live != 0
        {
            return Err("F3_NOT_FRESH");
        }
        let a = step(&session, input, true)?;
        elapsed(start)?;
        let b = step(&session, input, false)?;
        Ok(([a, b], session.observe().ok_or("F3_OBSERVE")?))
    })();
    let t = Instant::now();
    let release = session.release();
    let rns = elapsed(t);
    let after = session.observe();
    let t = Instant::now();
    let close = session.close();
    let cns = elapsed(t);
    release.map_err(|_| "F3_RELEASE")?;
    close.map_err(|_| "F3_CLOSE")?;
    let (steps, before) = result?;
    let after = after.ok_or("F3_OBSERVE")?;
    let d = after.timing.delta_since(before.timing).ok_or("F3_DELTA")?;
    if after.live != 0
        || after.launches != 2
        || after.guards != 2
        || after.uploads != 1
        || d.free.calls != 1
        || d.free.bytes != u64::try_from(input.combined.len()).map_err(|_| "SIZE")?
        || d.free.ns == 0
        || d.alloc.calls != 0
        || d.h2d.calls != 0
        || d.d2h.calls != 0
        || d.launch_sync.calls != 0
    {
        return Err("F3_FINAL_RELEASE");
    }
    let rns = rns?;
    let cns = cns?;
    let wall = elapsed(start)?;
    let sum = steps[0]
        .api_wall_ns
        .checked_add(steps[1].api_wall_ns)
        .and_then(|v| v.checked_add(rns))
        .and_then(|v| v.checked_add(cns))
        .ok_or("F3_OVERFLOW")?;
    if d.free.ns > rns || sum > wall {
        return Err("F3_PHASE_OVERLAP");
    }
    Ok(TimedPair {
        steps,
        release_weights_ns: rns,
        close_ns: cns,
        execution_pair_wall_ns: wall,
        release_count: 1,
        final_live_bytes: 0,
    })
}
/// Run exactly two launches and return actual data only after cleanup.
/// # Errors
/// Any numerical, lifecycle, timing, resource or cleanup fault.
pub fn measure_f3_pair(loader: F3Loader, input: &PreparedF3) -> Result<TimedPair, &'static str> {
    execute_pair(loader, input)
}

#[cfg(test)]
mod tests {
    use super::{
        c_void, execute_pair, fault, launch_f3, Error, F3Args, F3Loader, Observed, PairSession,
        Phase, PreparedF3, TimingSnapshot,
    };
    use crate::Fixture;
    use std::{
        cell::{Cell, RefCell},
        rc::Rc,
        time::Duration,
    };
    unsafe extern "C" fn mock_launch(
        function: *mut c_void,
        gx: u32,
        gy: u32,
        gz: u32,
        bx: u32,
        by: u32,
        bz: u32,
        shared: u32,
        stream: *mut c_void,
        params: *mut *mut c_void,
        extra: *mut *mut c_void,
    ) -> i32 {
        if function as usize != 43
            || (gx, gy, gz, bx, by, bz, shared) != (576, 4, 1, 32, 1, 1, 0)
            || !stream.is_null()
            || !extra.is_null()
            || params.is_null()
        {
            return 999;
        }
        // SAFETY: launch_f3 promises seven live local argument pointers with the exact ABI.
        let p = unsafe { std::slice::from_raw_parts(params, 7) };
        let actual = unsafe {
            (
                [
                    *p[0].cast::<u64>(),
                    *p[1].cast::<u64>(),
                    *p[2].cast::<u64>(),
                    *p[3].cast::<u64>(),
                ],
                [
                    *p[4].cast::<u32>(),
                    *p[5].cast::<u32>(),
                    *p[6].cast::<u32>(),
                ],
            )
        };
        if actual == ([1024, 2048, 3072, 4096], [576, 1536, 4]) {
            0
        } else {
            999
        }
    }
    unsafe extern "C" fn sync() -> i32 {
        0
    }
    #[test]
    fn exact_seven_parameter_abi_and_guard() {
        let mut s = super::super::mock_contract::state();
        s.api.launch = mock_launch;
        s.api.sync = sync;
        let args = F3Args {
            w: 1024,
            s: 2048,
            x: 3072,
            y: 4096,
            m: 576,
            k: 1536,
            b: 4,
        };
        assert!(launch_f3(&s, args).is_ok());
        assert_eq!(s.launches.get(), 1);
        assert!(launch_f3(&s, F3Args { b: 3, ..args }).is_err());
        assert!(launch_f3(&s, F3Args { s: 2049, ..args }).is_err());
        assert_eq!(s.launches.get(), 1);
        assert!(launch_f3(&s, F3Args { x: 999, ..args }).is_err());
        assert!(s.poisoned.get());
    }
    fn sample() -> PreparedF3 {
        PreparedF3 {
            fixture: Fixture {
                id: "synthetic",
                arm: 0,
                m: 576,
                k: 1536,
                b: 1,
                weight: &[0; 8],
                scale: &[0; 8],
                x: &[0; 16],
                y: &[0; 8],
                w_sha: "",
                s_sha: "",
                packed_sha: "",
                x_sha: "",
                y_sha: "",
            },
            combined: vec![0; 16],
            expected: vec![7],
        }
    }
    struct Mock {
        obs: Cell<Observed>,
        calls: Rc<RefCell<Vec<&'static str>>>,
        fault: &'static str,
    }
    impl Mock {
        fn update(&self, name: &'static str) {
            self.calls.borrow_mut().push(name);
            std::thread::sleep(Duration::from_micros(100));
        }
    }
    impl PairSession for Mock {
        fn observe(&self) -> Option<Observed> {
            Some(self.obs.get())
        }
        fn compute(&self, i: &PreparedF3) -> Result<Vec<i64>, Error> {
            self.update("compute");
            let mut o = self.obs.get();
            let cold = o.launches == 0;
            if self.fault == "compute" || (!cold && self.fault == "warm") {
                return Err(fault("mock fault"));
            }
            let bytes = if cold { 104 } else { 88 };
            let n = if cold { 3 } else { 2 };
            for (p, count, sz) in [
                (Phase::Alloc, n, bytes),
                (Phase::H2d, n, bytes),
                (Phase::LaunchSync, 1, 0),
                (Phase::D2h, 1, 72),
                (Phase::Free, 2, 88),
            ] {
                for j in 0..count {
                    o.timing = o.timing.record(p, 1, if j == 0 { sz } else { 0 }).unwrap();
                }
            }
            o.launches += 1;
            o.guards += 1;
            o.uploads = 1;
            o.live = 16;
            if self.fault == "guard" {
                o.guards = 0;
            }
            if self.fault == "retained" {
                o.live = 17;
            }
            self.obs.set(o);
            if self.fault == "numerical" {
                Ok(vec![8])
            } else {
                Ok(i.expected.clone())
            }
        }
        fn release(&self) -> Result<(), Error> {
            self.update("release");
            if self.fault == "release" {
                return Err(fault("mock release"));
            }
            let mut o = self.obs.get();
            o.live = 0;
            o.timing = o.timing.record(Phase::Free, 1, 16).unwrap();
            if self.fault == "leak" {
                o.live = 16;
            }
            self.obs.set(o);
            Ok(())
        }
        fn close(self) -> Result<(), Error> {
            self.update("close");
            if self.fault == "close" {
                Err(fault("mock close"))
            } else {
                Ok(())
            }
        }
    }
    #[test]
    fn paired_cleanup_and_fail_closed() {
        let input = sample();
        assert!(F3Loader::open(&input).is_err());
        for failure in [
            "",
            "compute",
            "warm",
            "numerical",
            "guard",
            "retained",
            "release",
            "close",
            "leak",
            "stale",
        ] {
            let log = Rc::new(RefCell::new(Vec::new()));
            let o = Observed {
                timing: TimingSnapshot::default(),
                launches: u32::from(failure == "stale"),
                guards: 0,
                uploads: 0,
                live: 0,
            };
            let session = Mock {
                obs: Cell::new(o),
                calls: Rc::clone(&log),
                fault: failure,
            };
            let result = execute_pair(session, &input);
            assert_eq!(result.is_ok(), failure.is_empty(), "{failure}");
            if let Ok(pair) = result {
                assert_eq!(pair.steps[0].output, [7]);
                assert_eq!(pair.steps[1].output, [7]);
                assert_eq!(pair.final_live_bytes, 0);
            }
            let v = log.borrow();
            assert_eq!(&v[v.len() - 2..], ["release", "close"]);
            if failure == "compute"
                || failure == "numerical"
                || failure == "guard"
                || failure == "retained"
            {
                assert_eq!(v.len(), 3);
            }
        }
    }
}
