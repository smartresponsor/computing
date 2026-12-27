//! CUDA Driver API loader for the qualified packed `sm_75` PTX.
//!
//! This is the only module that contains unsafe code. The safe
//! `computing-oracle` crate does not link CUDA and does not call this module.
//! `libcuda.so.1` is opened at runtime with `dlopen` (`RTLD_NOW`). Those
//! symbols are resolved from `libc`, which this host already links; the
//! unversioned `libdl.so` linker name is not passed.
//!
//! # FFI
//!
//! Driver API v2 entry signatures follow CUDA's C ABI. JIT numeric options
//! pass integer values as void*, not addresses of size variables. Kernel parameters
//! are pointers to host copies of the device pointers and the `u32` shape
//! `B`, `M`, `K`. The copies stay live until `cuLaunchKernel` returns.
//! `cuMemcpyHtoD_v2` and `cuMemcpyDtoH_v2` are synchronous. A null device
//! pointer is used for a zero-byte buffer, and `cuMemAlloc_v2` is not called
//! with a zero size.
//!
//! # Ownership
//!
//! `PtxLoader` owns an `Rc` context. Device allocations hold another `Rc`,
//! so dropping the loader facade while a `DeviceMem` still exists keeps the
//! context alive. Each operation pushes/pops the owned CUDA context and
//! verifies restoration of the previous context. Explicit release reports
//! errors; destruction is best effort and relies on context ownership of
//! modules/allocations. The loader is !Send and !Sync, and any execution
//! or restoration failure poisons it.
//!
//! # Prepared weights
//!
//! Host [`PreparedWeights`] stay in the safe crate with `device_bytes == 0`
//! and `uploaded == false`. This loader does not mutate that handle. It
//! copies the packed payload to the device and owns that copy in a cache
//! keyed by kind and payload SHA-256. Dropping the host handle does not free
//! the device copy. `release_weights` or dropping the loader does. A second
//! execute of the same payload reuses the copy. `X` and `Y` are allocated for
//! the launch and freed before `execute` returns.
//!
//! Initial absence is [`Error::BackendUnavailable`]. Execution or cleanup
//! errors are [`Error::BackendFault`], never eligible for CPU fallback. Length and shape failures
//! stay typed. This module never invents an output vector. `PRODUCTION_READY`
//! stays false.
//!
//! [`PreparedWeights`]: computing_oracle::backend::PreparedWeights
//! [`Error::BackendUnavailable`]: computing_oracle::Error::BackendUnavailable
//! [`Error::BackendFault`]: computing_oracle::Error::BackendFault

#![allow(unsafe_code)]

use std::cell::{Cell, RefCell};
use std::collections::HashMap;
use std::ffi::c_void;
use std::marker::PhantomData;
use std::ptr;
use std::time::{Duration, Instant};

use computing_oracle::backend::{
    enforce_device_budget, packed_index_bound, PackedGpu, PreparedWeights, MAX_DEVICE_BYTES,
    PTX_PACKED_SM75_V1,
};
use computing_oracle::{Activations, Error};

const RTLD_NOW: i32 = 2;
const BLOCK: u32 = 32;
const SESSION_LIMIT: Duration = Duration::from_secs(60);
const LAUNCH_LIMIT: Duration = Duration::from_secs(5);
const JIT_INFO_LOG_BUFFER: i32 = 3;
const JIT_INFO_LOG_BUFFER_SIZE_BYTES: i32 = 4;
const JIT_ERROR_LOG_BUFFER: i32 = 5;
const JIT_ERROR_LOG_BUFFER_SIZE_BYTES: i32 = 6;
const ATTR_MAJOR: i32 = 75;
const ATTR_MINOR: i32 = 76;
const LOG_BYTES: usize = 16 * 1024;

extern "C" {
    fn dlopen(filename: *const i8, flags: i32) -> *mut c_void;
    fn dlsym(handle: *mut c_void, symbol: *const i8) -> *mut c_void;
    fn dlclose(handle: *mut c_void) -> i32;
    fn dlerror() -> *mut i8;
}

type CuInit = unsafe extern "C" fn(u32) -> i32;
type CuDeviceGetCount = unsafe extern "C" fn(*mut i32) -> i32;
type CuDeviceGet = unsafe extern "C" fn(*mut i32, i32) -> i32;
type CuDeviceGetPciBusId = unsafe extern "C" fn(*mut i8, i32, i32) -> i32;
type CuDeviceGetAttribute = unsafe extern "C" fn(*mut i32, i32, i32) -> i32;
type CuDriverGetVersion = unsafe extern "C" fn(*mut i32) -> i32;
type CuCtxCreate = unsafe extern "C" fn(*mut *mut c_void, u32, i32) -> i32;
type CuCtxDestroy = unsafe extern "C" fn(*mut c_void) -> i32;
type CuCtxGetCurrent = unsafe extern "C" fn(*mut *mut c_void) -> i32;
type CuCtxPushCurrent = unsafe extern "C" fn(*mut c_void) -> i32;
type CuCtxPopCurrent = unsafe extern "C" fn(*mut *mut c_void) -> i32;
type CuMemAlloc = unsafe extern "C" fn(*mut u64, usize) -> i32;
type CuMemFree = unsafe extern "C" fn(u64) -> i32;
type CuMemcpyHtoD = unsafe extern "C" fn(u64, *const c_void, usize) -> i32;
type CuMemcpyDtoH = unsafe extern "C" fn(*mut c_void, u64, usize) -> i32;
type CuSync = unsafe extern "C" fn() -> i32;
type CuModuleLoad =
    unsafe extern "C" fn(*mut *mut c_void, *const c_void, u32, *mut i32, *mut *mut c_void) -> i32;
type CuModuleGetFunction = unsafe extern "C" fn(*mut *mut c_void, *mut c_void, *const i8) -> i32;
type CuLaunchKernel = unsafe extern "C" fn(
    *mut c_void,
    u32,
    u32,
    u32,
    u32,
    u32,
    u32,
    u32,
    *mut c_void,
    *mut *mut c_void,
    *mut *mut c_void,
) -> i32;
type CuGetErrorString = unsafe extern "C" fn(i32, *mut *const i8) -> i32;

struct LibHandle(*mut c_void);

impl Drop for LibHandle {
    fn drop(&mut self) {
        if self.0.is_null() {
            return;
        }
        let handle = self.0;
        self.0 = ptr::null_mut();
        // SAFETY: `handle` is an open dlopen result owned by this guard.
        unsafe { dlclose(handle) };
    }
}

struct Api {
    handle: *mut c_void,
    init: CuInit,
    device_count: CuDeviceGetCount,
    device_get: CuDeviceGet,
    device_attr: CuDeviceGetAttribute,
    device_pci: CuDeviceGetPciBusId,
    driver_version: CuDriverGetVersion,
    ctx_create: CuCtxCreate,
    ctx_destroy: CuCtxDestroy,
    ctx_get_current: CuCtxGetCurrent,
    ctx_push_current: CuCtxPushCurrent,
    ctx_pop_current: CuCtxPopCurrent,
    mem_alloc: CuMemAlloc,
    mem_free: CuMemFree,
    hto_d: CuMemcpyHtoD,
    d_to_h: CuMemcpyDtoH,
    sync: CuSync,
    module_load: CuModuleLoad,
    module_function: CuModuleGetFunction,
    launch: CuLaunchKernel,
    error_string: Option<CuGetErrorString>,
}

impl Drop for Api {
    fn drop(&mut self) {
        if self.handle.is_null() {
            return;
        }
        let handle = self.handle;
        self.handle = ptr::null_mut();
        // SAFETY: `handle` is the dlopen result for this Api, moved exactly once.
        unsafe { dlclose(handle) };
    }
}

impl Api {
    fn load(name: &'static [u8]) -> Result<Self, Error> {
        // SAFETY: `name` is a NUL-terminated library name. RTLD_NOW makes
        // dlopen resolve Driver API symbols before returning.
        let mut guard = LibHandle(unsafe { dlopen(name.as_ptr().cast(), RTLD_NOW) });
        if guard.0.is_null() {
            return Err(unavailable("libcuda.so.1 is not available"));
        }
        let handle = guard.0;
        let init = load_fn(handle, b"cuInit\0")?;
        let device_count = load_fn(handle, b"cuDeviceGetCount\0")?;
        let device_get = load_fn(handle, b"cuDeviceGet\0")?;
        let device_attr = load_fn(handle, b"cuDeviceGetAttribute\0")?;
        let device_pci = load_fn(handle, b"cuDeviceGetPCIBusId\0")?;
        let driver_version = load_fn(handle, b"cuDriverGetVersion\0")?;
        let ctx_create = load_fn(handle, b"cuCtxCreate_v2\0")?;
        let ctx_destroy = load_fn(handle, b"cuCtxDestroy_v2\0")?;
        let ctx_get_current = load_fn(handle, b"cuCtxGetCurrent\0")?;
        let ctx_push_current = load_fn(handle, b"cuCtxPushCurrent_v2\0")?;
        let ctx_pop_current = load_fn(handle, b"cuCtxPopCurrent_v2\0")?;
        let mem_alloc = load_fn(handle, b"cuMemAlloc_v2\0")?;
        let mem_free = load_fn(handle, b"cuMemFree_v2\0")?;
        let hto_d = load_fn(handle, b"cuMemcpyHtoD_v2\0")?;
        let d_to_h = load_fn(handle, b"cuMemcpyDtoH_v2\0")?;
        let sync = load_fn(handle, b"cuCtxSynchronize\0")?;
        let module_load = load_fn(handle, b"cuModuleLoadDataEx\0")?;
        let module_function = load_fn(handle, b"cuModuleGetFunction\0")?;
        let launch = load_fn(handle, b"cuLaunchKernel\0")?;
        let error_string = load_optional(handle, b"cuGetErrorString\0");
        guard.0 = ptr::null_mut();
        Ok(Self {
            handle,
            init,
            device_count,
            device_get,
            device_attr,
            device_pci,
            driver_version,
            ctx_create,
            ctx_destroy,
            ctx_get_current,
            ctx_push_current,
            ctx_pop_current,
            mem_alloc,
            mem_free,
            hto_d,
            d_to_h,
            sync,
            module_load,
            module_function,
            launch,
            error_string,
        })
    }

    fn check(&self, rc: i32, reason: &'static str) -> Result<(), Error> {
        if rc == 0 {
            return Ok(());
        }
        if let Some(describe) = self.error_string {
            let mut text: *const i8 = ptr::null();
            // SAFETY: `describe` is cuGetErrorString. `text` is an out pointer
            // the driver either leaves null or points at a static string.
            let _ = unsafe { describe(rc, &raw mut text) };
        }
        Err(unavailable(reason))
    }
}

fn load_fn<T: Copy>(handle: *mut c_void, name: &'static [u8]) -> Result<T, Error> {
    assert_eq!(std::mem::size_of::<T>(), std::mem::size_of::<*mut c_void>());
    // SAFETY: clearing dlerror, then resolving `name`, which includes a trailing NUL.
    unsafe { dlerror() };
    // SAFETY: `handle` is an open libcuda handle. `name` is a Driver API symbol.
    let symbol = unsafe { dlsym(handle, name.as_ptr().cast()) };
    if symbol.is_null() {
        return Err(unavailable("required libcuda symbol is missing"));
    }
    // SAFETY: `T` is a function pointer the same size as `*mut c_void`, and
    // `symbol` is the non-null address of the named Driver API entry.
    let function = unsafe { std::mem::transmute_copy::<*mut c_void, T>(&symbol) };
    Ok(function)
}

fn load_optional<T: Copy>(handle: *mut c_void, name: &'static [u8]) -> Option<T> {
    if std::mem::size_of::<T>() != std::mem::size_of::<*mut c_void>() {
        return None;
    }
    // SAFETY: clear the dlerror state before dlsym. `name` is NUL-terminated.
    unsafe { dlerror() };
    // SAFETY: `handle` is an open libcuda handle. A null result means the
    // optional symbol is absent.
    let symbol = unsafe { dlsym(handle, name.as_ptr().cast()) };
    if symbol.is_null() {
        return None;
    }
    // SAFETY: `T` matches the size of a function pointer and `symbol` is the
    // non-null address of that optional Driver API entry.
    Some(unsafe { std::mem::transmute_copy::<*mut c_void, T>(&symbol) })
}

struct OpenGuard {
    api: std::mem::ManuallyDrop<Api>,
    ctx: *mut c_void,
    live: bool,
    previous: *mut c_void,
    pushed: bool,
}

impl Drop for OpenGuard {
    fn drop(&mut self) {
        if !self.live {
            return;
        }
        self.live = false;
        if !self.ctx.is_null() {
            if self.pushed && get_current(&self.api) == Ok(self.ctx) {
                let _ = pop_expected(&self.api, self.ctx, self.previous);
            }
            // Owned context destruction owns module cleanup, including partial open.
            let rc = unsafe { (self.api.ctx_destroy)(self.ctx) };
            self.ctx = ptr::null_mut();
            if rc != 0 {
                self.api.handle = ptr::null_mut();
            }
        }
        unsafe { std::mem::ManuallyDrop::drop(&mut self.api) };
    }
}

impl OpenGuard {
    fn into_context(
        mut self,
        ternary: *mut c_void,
        pentary: *mut c_void,
        started: Instant,
    ) -> std::rc::Rc<ContextState> {
        self.live = false;
        // SAFETY: `live` is false, so Drop will not touch `api`. This is the
        // only move out of the ManuallyDrop.
        let api = unsafe { std::mem::ManuallyDrop::take(&mut self.api) };
        let ctx = self.ctx;
        self.ctx = ptr::null_mut();
        std::rc::Rc::new(ContextState {
            api,
            ctx,
            ternary,
            pentary,
            live: Cell::new(0),
            launches: Cell::new(0),
            output_guard_checks: Cell::new(0),
            weight_allocs: Cell::new(0),
            started,
            poisoned: Cell::new(false),
            _thread: PhantomData,
        })
    }
}

struct ContextState {
    api: Api,
    ctx: *mut c_void,
    ternary: *mut c_void,
    pentary: *mut c_void,
    live: Cell<u64>,
    launches: Cell<u32>,
    output_guard_checks: Cell<u32>,
    weight_allocs: Cell<u32>,
    started: Instant,
    poisoned: Cell<bool>,
    _thread: PhantomData<*mut u8>,
}

// Bind only for the duration of an operation. Never replace a foreign
// current context with cuCtxSetCurrent.
fn get_current(api: &Api) -> Result<*mut c_void, Error> {
    let mut current = ptr::null_mut();
    let rc = unsafe { (api.ctx_get_current)(&raw mut current) };
    if rc == 0 {
        Ok(current)
    } else {
        Err(fault("cuCtxGetCurrent failed"))
    }
}

fn pop_expected(api: &Api, expected: *mut c_void, previous: *mut c_void) -> Result<(), Error> {
    if get_current(api)? != expected {
        return Err(fault("current CUDA context changed"));
    }
    let mut popped = ptr::null_mut();
    let rc = unsafe { (api.ctx_pop_current)(&raw mut popped) };
    if rc != 0 || popped != expected || get_current(api)? != previous {
        return Err(fault("CUDA context restore failed"));
    }
    Ok(())
}

struct ContextGuard<'a> {
    state: &'a ContextState,
    previous: *mut c_void,
    active: bool,
}
impl ContextGuard<'_> {
    fn finish(mut self) -> Result<(), Error> {
        self.active = false;
        let result = pop_expected(&self.state.api, self.state.ctx, self.previous);
        if result.is_err() {
            self.state.poisoned.set(true);
        }
        result
    }
}
impl Drop for ContextGuard<'_> {
    fn drop(&mut self) {
        if self.active && pop_expected(&self.state.api, self.state.ctx, self.previous).is_err() {
            self.state.poisoned.set(true);
        }
    }
}

impl Drop for ContextState {
    fn drop(&mut self) {
        if self.ctx.is_null() {
            return;
        }
        // Context owns its modules and allocations. Never unload a module
        // under an unverified current context. Best effort only in Drop.
        let _ = self.destroy_checked();
    }
}

#[derive(Clone, Copy)]
struct LaunchDims {
    batch: u32,
    rows: u32,
    cols: u32,
}

impl ContextState {
    fn destroy_checked(&mut self) -> Result<(), Error> {
        if self.ctx.is_null() {
            return Ok(());
        }
        let owned = self.ctx;
        let previous = get_current(&self.api);
        self.ctx = ptr::null_mut(); // no ambiguous double-destroy
        let rc = unsafe { (self.api.ctx_destroy)(owned) };
        if rc != 0 {
            // Keep the library loaded if destruction is uncertain. Only a
            // supervised separate process can safely reconcile this fault.
            self.api.handle = ptr::null_mut();
            return Err(fault("cuCtxDestroy_v2 failed"));
        }
        match previous {
            Ok(ctx) if ctx != owned && get_current(&self.api) == Ok(ctx) => Ok(()),
            _ => Err(fault("CUDA teardown context restore unverified")),
        }
    }
    fn admit_work(&self) -> Result<(), Error> {
        if self.poisoned.get() {
            return Err(fault("CUDA context is poisoned"));
        }
        if self.started.elapsed() > SESSION_LIMIT {
            self.poisoned.set(true);
            return Err(fault("gpu session exceeded 60s"));
        }
        Ok(())
    }

    fn bind(&self) -> Result<ContextGuard<'_>, Error> {
        let previous = match get_current(&self.api) {
            Ok(previous) => previous,
            Err(err) => {
                self.poisoned.set(true);
                return Err(err);
            }
        };
        let rc = unsafe { (self.api.ctx_push_current)(self.ctx) };
        if rc != 0 {
            self.poisoned.set(true);
            return Err(fault("cuCtxPushCurrent failed"));
        }
        Ok(ContextGuard {
            state: self,
            previous,
            active: true,
        })
    }

    fn checked_call(&self, rc: i32, reason: &'static str) -> Result<(), Error> {
        if rc == 0 {
            Ok(())
        } else {
            self.poisoned.set(true);
            Err(fault(reason))
        }
    }

    fn within_context<T>(&self, f: impl FnOnce() -> Result<T, Error>) -> Result<T, Error> {
        let guard = self.bind()?;
        let result = f();
        guard.finish()?;
        result
    }

    fn account(&self, nbytes: u64) -> Result<u64, Error> {
        if nbytes == 0 {
            return Ok(self.live.get());
        }
        let requested = self
            .live
            .get()
            .checked_add(nbytes)
            .ok_or(Error::ResourceLimit {
                requested: u64::MAX,
                cap: MAX_DEVICE_BYTES,
            })?;
        if requested > MAX_DEVICE_BYTES {
            return Err(Error::ResourceLimit {
                requested,
                cap: MAX_DEVICE_BYTES,
            });
        }
        Ok(requested)
    }

    fn alloc_raw(&self, nbytes: usize) -> Result<u64, Error> {
        let width = u64::try_from(nbytes).map_err(|_| Error::ShapeOverflow {
            rows: nbytes,
            cols: 1,
        })?;
        let next = self.account(width)?;
        self.admit_work()?;
        let mut ptr = 0_u64;
        // SAFETY: the context is current, `nbytes` is non-zero, and `ptr` is
        // an out parameter of cuMemAlloc_v2.
        self.within_context(|| {
            let rc = unsafe { (self.api.mem_alloc)(&raw mut ptr, nbytes) };
            self.checked_call(rc, "cuMemAlloc_v2 failed")?;
            self.live.set(next);
            Ok(ptr)
        })
    }

    fn copy_to_device(&self, dst: u64, src: &[u8]) -> Result<(), Error> {
        if src.is_empty() {
            return Ok(());
        }
        self.admit_work()?;
        // SAFETY: `src` stays borrowed for this synchronous HtoD. `dst` is a
        // live allocation of at least `src.len()` bytes in the current context.
        self.within_context(|| {
            let rc = unsafe { (self.api.hto_d)(dst, src.as_ptr().cast(), src.len()) };
            self.checked_call(rc, "cuMemcpyHtoD_v2 failed")
        })
    }

    fn copy_to_host(&self, src: u64, dst: &mut [u8]) -> Result<(), Error> {
        if dst.is_empty() {
            return Ok(());
        }
        self.admit_work()?;
        // SAFETY: `dst` is writable for its length. `src` addresses that many
        // live device bytes. DtoH completes before it returns.
        self.within_context(|| {
            let rc = unsafe { (self.api.d_to_h)(dst.as_mut_ptr().cast(), src, dst.len()) };
            self.checked_call(rc, "cuMemcpyDtoH_v2 failed")
        })
    }

    fn release(&self, ptr: u64, bytes: u64) -> Result<(), Error> {
        if ptr == 0 || bytes == 0 {
            return Ok(());
        }
        // Cleanup remains possible for poisoned/expired contexts; failure
        // stays charged and context destruction releases remaining allocations.
        self.within_context(|| {
            let rc = unsafe { (self.api.mem_free)(ptr) };
            self.checked_call(rc, "cuMemFree_v2 failed")?;
            self.live.set(self.live.get().saturating_sub(bytes));
            Ok(())
        })
    }

    fn launch(
        &self,
        kind: u8,
        x_ptr: u64,
        w_ptr: u64,
        y_ptr: u64,
        dims: LaunchDims,
    ) -> Result<(), Error> {
        let LaunchDims { batch, rows, cols } = dims;
        let nout = batch.checked_mul(rows).ok_or(Error::ShapeOverflow {
            rows: usize::try_from(batch).unwrap_or(usize::MAX),
            cols: usize::try_from(rows).unwrap_or(usize::MAX),
        })?;
        let grid = grid_blocks(nout).ok_or(Error::ShapeOverflow {
            rows: usize::try_from(batch).unwrap_or(usize::MAX),
            cols: usize::try_from(rows).unwrap_or(usize::MAX),
        })?;
        let function = if kind == 1 {
            self.ternary
        } else {
            self.pentary
        };
        self.admit_work()?;
        let mut x_arg = x_ptr;
        let mut w_arg = w_ptr;
        let mut y_arg = y_ptr;
        let mut batch_arg = batch;
        let mut rows_arg = rows;
        let mut cols_arg = cols;
        let mut params = [
            std::ptr::addr_of_mut!(x_arg).cast::<c_void>(),
            std::ptr::addr_of_mut!(w_arg).cast::<c_void>(),
            std::ptr::addr_of_mut!(y_arg).cast::<c_void>(),
            std::ptr::addr_of_mut!(batch_arg).cast::<c_void>(),
            std::ptr::addr_of_mut!(rows_arg).cast::<c_void>(),
            std::ptr::addr_of_mut!(cols_arg).cast::<c_void>(),
        ];
        let started = Instant::now();
        // SAFETY: `function` is a loaded entry. The six parameter pointers
        // address the locals above and remain valid for the call. Grid and
        // block sizes are non-zero. The stream is the null default stream.
        self.within_context(|| {
            let rc = unsafe {
                (self.api.launch)(
                    function,
                    grid,
                    1,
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
            self.checked_call(rc, "cuLaunchKernel failed")?;
            // SAFETY: synchronizes the same current context that launched.
            let rc = unsafe { (self.api.sync)() };
            self.checked_call(rc, "cuCtxSynchronize failed")?;
            if started.elapsed() > LAUNCH_LIMIT {
                self.poisoned.set(true);
                return Err(fault("gpu launch exceeded 5s"));
            }
            self.admit_work()?;
            self.launches.set(self.launches.get().saturating_add(1));
            Ok(())
        })
    }
}

struct DeviceMem {
    state: std::rc::Rc<ContextState>,
    ptr: u64,
    bytes: u64,
}

impl Drop for DeviceMem {
    fn drop(&mut self) {
        let ptr = self.ptr;
        let bytes = self.bytes;
        self.ptr = 0;
        self.bytes = 0;
        let _ = self.state.release(ptr, bytes);
    }
}

impl DeviceMem {
    fn empty(state: &std::rc::Rc<ContextState>) -> Self {
        Self {
            state: std::rc::Rc::clone(state),
            ptr: 0,
            bytes: 0,
        }
    }

    fn alloc(state: &std::rc::Rc<ContextState>, nbytes: usize) -> Result<Self, Error> {
        if nbytes == 0 {
            return Ok(Self::empty(state));
        }
        let bytes = u64::try_from(nbytes).map_err(|_| Error::ShapeOverflow {
            rows: nbytes,
            cols: 1,
        })?;
        let ptr = state.alloc_raw(nbytes)?;
        Ok(Self {
            state: std::rc::Rc::clone(state),
            ptr,
            bytes,
        })
    }

    fn upload(state: &std::rc::Rc<ContextState>, bytes: &[u8]) -> Result<Self, Error> {
        let mem = Self::alloc(state, bytes.len())?;
        state.copy_to_device(mem.ptr, bytes)?;
        Ok(mem)
    }

    fn free(mut self) -> Result<(), Error> {
        let ptr = self.ptr;
        let bytes = self.bytes;
        self.ptr = 0;
        self.bytes = 0;
        self.state.release(ptr, bytes)
    }
}

// Keep the result address 8-byte aligned and reserve distinguishable guards.
const Y_GUARD_BYTES: usize = 32;
const Y_PREFIX: u8 = 0xa5;
const Y_SUFFIX: u8 = 0x5a;
const Y_UNWRITTEN: u8 = 0xcd;

struct OutputLayout {
    payload_bytes: usize,
    total_bytes: usize,
}

impl OutputLayout {
    fn new(count: usize) -> Result<Self, Error> {
        let shape = Error::ShapeOverflow {
            rows: count,
            cols: 8,
        };
        let payload_bytes = count.checked_mul(8).ok_or(shape.clone())?;
        let total_bytes = payload_bytes.checked_add(2 * Y_GUARD_BYTES).ok_or(shape)?;
        Ok(Self {
            payload_bytes,
            total_bytes,
        })
    }

    fn payload_ptr(&self, base: u64) -> Result<u64, Error> {
        let total = u64::try_from(self.total_bytes)
            .map_err(|_| fault("output device pointer size overflow"))?;
        if base == 0 || !base.is_multiple_of(8) || base.checked_add(total).is_none() {
            return Err(fault("invalid output device address"));
        }
        base.checked_add(u64::try_from(Y_GUARD_BYTES).expect("fixed guard length"))
            .ok_or_else(|| fault("output device pointer overflow"))
    }

    fn initialized_bytes(&self) -> Vec<u8> {
        let mut raw = vec![Y_UNWRITTEN; self.total_bytes];
        raw[..Y_GUARD_BYTES].fill(Y_PREFIX);
        raw[Y_GUARD_BYTES + self.payload_bytes..].fill(Y_SUFFIX);
        raw
    }

    fn decode(&self, raw: &[u8]) -> Result<Vec<i64>, Error> {
        if raw.len() != self.total_bytes {
            return Err(fault("guarded output download size mismatch"));
        }
        let end = Y_GUARD_BYTES + self.payload_bytes;
        if raw[..Y_GUARD_BYTES].iter().any(|&byte| byte != Y_PREFIX)
            || raw[end..].iter().any(|&byte| byte != Y_SUFFIX)
        {
            return Err(fault("output buffer guard corrupted"));
        }
        let (chunks, rest) = raw[Y_GUARD_BYTES..end].as_chunks::<8>();
        if !rest.is_empty() {
            return Err(fault("guarded output alignment mismatch"));
        }
        Ok(chunks.iter().copied().map(i64::from_le_bytes).collect())
    }
}

struct GuardedOutput {
    mem: DeviceMem,
    layout: OutputLayout,
    payload_ptr: u64,
}

impl GuardedOutput {
    fn new(state: &std::rc::Rc<ContextState>, layout: OutputLayout) -> Result<Self, Error> {
        // Check live aggregate budget before allocating the host initialization buffer.
        let charged =
            u64::try_from(layout.total_bytes).map_err(|_| fault("guarded output size overflow"))?;
        state.account(charged)?;
        state.admit_work()?;
        let mem = DeviceMem::upload(state, &layout.initialized_bytes())?;
        let payload_ptr = match layout.payload_ptr(mem.ptr) {
            Ok(ptr) => ptr,
            Err(err) => {
                state.poisoned.set(true);
                return Err(err);
            }
        };
        Ok(Self {
            mem,
            layout,
            payload_ptr,
        })
    }

    fn read(&self) -> Result<Vec<i64>, Error> {
        let mut raw = vec![0_u8; self.layout.total_bytes];
        self.mem.state.copy_to_host(self.mem.ptr, &mut raw)?;
        let result = self.layout.decode(&raw);
        if result.is_err() {
            self.mem.state.poisoned.set(true);
        }
        result
    }

    fn free(self) -> Result<(), Error> {
        self.mem.free()
    }
}

/// Runtime loader for `ptx-packed-sm75-v1`.
///
/// Construction fails closed when `libcuda.so.1`, an `sm_75` device, or the
/// packed module is unavailable. Dropping this value frees cached weights,
/// destroys the owning context (which releases its modules), and closes the library.
pub struct PtxLoader {
    cache: RefCell<HashMap<(u8, [u8; 32]), DeviceMem>>,
    state: std::rc::Rc<ContextState>,
}

impl PtxLoader {
    /// Load `libcuda.so.1`, require `sm_75`, and JIT the embedded packed PTX.
    ///
    /// # Errors
    ///
    /// Returns [`Error::BackendUnavailable`] for missing library or device; [`Error::BackendFault`]
    /// for blocked qualification, execution or context restoration. Shape and length errors are returned by
    /// [`PackedGpu::execute`].
    ///
    /// [`PackedGpu::execute`]: computing_oracle::backend::PackedGpu::execute
    pub fn open() -> Result<Self, Error> {
        Self::open_inner(false, false)
    }

    /// E28 Ubuntu Gold only: independently identify the selected CUDA device
    /// as the fixed PCI function before creating any context or JIT module.
    ///
    /// # Errors
    /// Returns an error for a closed live gate, unavailable device, identity
    /// mismatch, or any loader failure. No fallback to another ordinal.
    pub fn open_e28_gold() -> Result<Self, Error> {
        Self::open_inner(true, false)
    }

    /// Opt-in experiment-only entry for the separately pinned owner Stage 1 worker.
    /// Default and production entry points remain held. Not a public released API.
    /// # Errors
    /// Refuses absent or mismatched device identity and any driver/loader fault.
    #[cfg(feature = "e28-owner-stage1")]
    pub fn open_e28_owner_stage1() -> Result<Self, Error> {
        Self::open_inner(true, true)
    }

    /// The separately installed Stage2 worker role is required before any driver access.
    #[cfg(feature = "e28-owner-stage2")]
    #[must_use]
    pub fn e28_native_stage2_role_context() -> bool {
        let Ok(status) = std::fs::read_to_string("/proc/self/status") else {
            return false;
        };
        let Some(uid) = status.lines().find_map(|line| line.strip_prefix("Uid:")) else {
            return false;
        };
        // Ubuntu Gold dedicated worker service identity, verified during the
        // three-role native CPU proof. Never accept caller UID 1000.
        if uid.split_whitespace().collect::<Vec<_>>() != ["987"; 4] {
            return false;
        }
        let Ok(group) = std::fs::read_to_string("/proc/self/cgroup") else {
            return false;
        };
        let Some(path) = group
            .strip_prefix("0::/system.slice/")
            .and_then(|v| v.strip_suffix('\n'))
        else {
            return false;
        };
        let Some(unit) = path.rsplit('/').next() else {
            return false;
        };
        if !unit.starts_with("aeqh-e28-gpu-worker@") || !unit.ends_with(".service") {
            return false;
        }
        std::env::var("INVOCATION_ID").is_ok_and(|v| {
            v.len() == 32
                && v != "00000000000000000000000000000000"
                && v.bytes()
                    .all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
        })
    }

    /// Stage2 qualification candidate, restricted to the native worker role.
    /// # Errors
    /// Refuses any other execution identity before loading a CUDA library.
    #[cfg(feature = "e28-owner-stage2")]
    pub fn open_e28_native_stage2() -> Result<Self, Error> {
        if !Self::e28_native_stage2_role_context() {
            return Err(fault("Stage2 native worker role required"));
        }
        Self::open_inner(true, true)
    }

    fn open_inner(require_gold: bool, owner_stage1: bool) -> Result<Self, Error> {
        if !(crate::LIVE_QUALIFICATION_ENABLED
            || (owner_stage1
                && require_gold
                && cfg!(any(
                    feature = "e28-owner-stage1",
                    feature = "e28-owner-stage2"
                ))))
        {
            return Err(fault("live qualification supervisor not verified"));
        }
        let started = Instant::now();
        let api = Api::load(b"libcuda.so.1\0")?;
        // SAFETY: `init` is cuInit. Flag 0 is the documented default.
        let rc = unsafe { (api.init)(0) };
        api.check(rc, "cuInit failed")?;
        let mut count = 0_i32;
        // SAFETY: `count` is the out parameter of cuDeviceGetCount.
        let rc = unsafe { (api.device_count)(&raw mut count) };
        api.check(rc, "cuDeviceGetCount failed")?;
        if count < 1 {
            return Err(unavailable("no CUDA device"));
        }
        let mut device = 0_i32;
        // SAFETY: ordinal 0 is in range because the count is at least 1.
        let rc = unsafe { (api.device_get)(&raw mut device, 0) };
        api.check(rc, "cuDeviceGet failed")?;
        if require_gold {
            verify_gold_pci(&api, device)?;
        }
        let major = attribute(&api, device, ATTR_MAJOR)?;
        let minor = attribute(&api, device, ATTR_MINOR)?;
        if (major, minor) != (7, 5) {
            return Err(unavailable("device is not sm_75"));
        }
        let mut version = 0_i32;
        // SAFETY: `version` is the out parameter of cuDriverGetVersion.
        let rc = unsafe { (api.driver_version)(&raw mut version) };
        api.check(rc, "cuDriverGetVersion failed")?;
        let _ = version;
        let previous = get_current(&api)?;
        let mut guard = OpenGuard {
            api: std::mem::ManuallyDrop::new(api),
            ctx: ptr::null_mut(),
            live: true,
            previous,
            pushed: false,
        };
        let mut ctx = ptr::null_mut();
        // SAFETY: creates a context on the sm_75 device just checked. Flags 0.
        let rc = unsafe { (guard.api.ctx_create)(&raw mut ctx, 0, device) };
        if rc != 0 {
            return Err(fault("cuCtxCreate_v2 failed"));
        }
        guard.ctx = ctx;
        guard.pushed = true;
        let (_module, ternary, pentary) = load_packed_module(&guard.api)?;
        pop_expected(&guard.api, ctx, previous)?;
        guard.pushed = false;
        if started.elapsed() > SESSION_LIMIT {
            return Err(fault("gpu initialization exceeded 60s"));
        }
        Ok(Self {
            cache: RefCell::new(HashMap::new()),
            state: guard.into_context(ternary, pentary, started),
        })
    }

    /// Bytes charged to the device allocation budget.
    #[must_use]
    pub fn live_bytes(&self) -> u64 {
        self.state.live.get()
    }

    /// Successfully synchronized launch count.
    #[must_use]
    pub fn launches(&self) -> u32 {
        self.state.launches.get()
    }

    /// Successful guarded output readbacks after explicit X/Y cleanup.
    #[must_use]
    pub fn output_guard_checks(&self) -> u32 {
        self.state.output_guard_checks.get()
    }

    /// Uploaded nonempty cached weight count.
    #[must_use]
    pub fn weight_allocs(&self) -> u32 {
        self.state.weight_allocs.get()
    }

    /// Release all cached device weights; report cleanup failure.
    ///
    /// # Errors
    /// Returns [`Error::BackendFault`] if any explicit cleanup failed.
    pub fn release_weights(&self) -> Result<(), Error> {
        let mut cache = self
            .cache
            .try_borrow_mut()
            .map_err(|_| fault("loader is already executing"))?;
        let mut result = Ok(());
        for (_, mem) in cache.drain() {
            if let Err(err) = mem.free() {
                result = Err(err);
            }
        }
        result
    }

    /// Explicitly release cached weights and destroy the owned CUDA context.
    ///
    /// # Errors
    /// Reports cleanup or context-restoration failure; Drop is best effort.
    pub fn close(self) -> Result<(), Error> {
        let released = self.release_weights();
        let mut state = std::rc::Rc::try_unwrap(self.state)
            .map_err(|_| fault("CUDA context still has allocations"))?;
        let destroyed = state.destroy_checked();
        released.and(destroyed)
    }

    fn weight_ptr(&self, prepared: &PreparedWeights) -> Result<u64, Error> {
        let kind = kind_tag(prepared.kind())?;
        let key = (kind, prepared.payload_sha256());
        let mut cache = self
            .cache
            .try_borrow_mut()
            .map_err(|_| fault("loader is already executing"))?;
        if let Some(mem) = cache.get(&key) {
            return Ok(mem.ptr);
        }
        let mem = DeviceMem::upload(&self.state, prepared.payload())?;
        if mem.bytes > 0 {
            self.state
                .weight_allocs
                .set(self.state.weight_allocs.get().saturating_add(1));
        }
        let ptr = mem.ptr;
        cache.insert(key, mem);
        Ok(ptr)
    }

    fn run(
        &self,
        prepared: &PreparedWeights,
        activations: &[i8],
        batch: usize,
    ) -> Result<Vec<i64>, Error> {
        self.state.admit_work()?;
        let rows = prepared.rows();
        let cols = prepared.cols();
        let kind = kind_tag(prepared.kind())?;
        packed_index_bound(batch, rows, cols)?;
        let _checked = Activations::new(activations, batch, cols)?;
        if batch == 0 || rows == 0 {
            return Ok(Vec::new());
        }
        let y_len = batch.checked_mul(rows).ok_or(Error::ShapeOverflow {
            rows: batch,
            cols: rows,
        })?;
        let y_layout = OutputLayout::new(y_len)?;
        let x_bytes = u64::try_from(activations.len())
            .map_err(|_| Error::ShapeOverflow { rows: batch, cols })?;
        let w_bytes = u64::try_from(prepared.payload().len())
            .map_err(|_| Error::ShapeOverflow { rows, cols })?;
        let y_budget = u64::try_from(y_layout.total_bytes).map_err(|_| Error::ShapeOverflow {
            rows: batch,
            cols: rows,
        })?;
        enforce_device_budget(x_bytes, w_bytes, y_budget)?;
        let batch_u32 =
            u32::try_from(batch).map_err(|_| Error::ShapeOverflow { rows: batch, cols })?;
        let rows_u32 = u32::try_from(rows).map_err(|_| Error::ShapeOverflow { rows, cols })?;
        let cols_u32 = u32::try_from(cols).map_err(|_| Error::ShapeOverflow { rows, cols })?;
        let w_ptr = self.weight_ptr(prepared)?;
        let host_x: Vec<u8> = activations
            .iter()
            .flat_map(|value| value.to_ne_bytes())
            .collect();
        let x = DeviceMem::upload(&self.state, &host_x)?;
        let y = GuardedOutput::new(&self.state, y_layout)?;
        let result = self
            .state
            .launch(
                kind,
                x.ptr,
                w_ptr,
                y.payload_ptr,
                LaunchDims {
                    batch: batch_u32,
                    rows: rows_u32,
                    cols: cols_u32,
                },
            )
            .and_then(|()| y.read());
        let y_release = y.free();
        let x_release = x.free();
        y_release?;
        x_release?;
        let result = result?;
        self.state.admit_work()?;
        self.state
            .output_guard_checks
            .set(self.state.output_guard_checks.get().saturating_add(1));
        Ok(result)
    }
}

impl PackedGpu for PtxLoader {
    fn execute(
        &self,
        prepared: &PreparedWeights,
        activations: &[i8],
        batch: usize,
    ) -> Result<Vec<i64>, Error> {
        self.run(prepared, activations, batch)
    }
}

fn fault(reason: &'static str) -> Error {
    Error::BackendFault {
        id: PTX_PACKED_SM75_V1,
        reason,
    }
}
fn unavailable(reason: &'static str) -> Error {
    Error::BackendUnavailable {
        id: PTX_PACKED_SM75_V1,
        reason,
    }
}

fn kind_tag(kind: &str) -> Result<u8, Error> {
    match kind {
        "ternary" => Ok(1),
        "pentary" => Ok(2),
        _ => Err(Error::UnknownFormat),
    }
}

fn grid_blocks(nout: u32) -> Option<u32> {
    nout.checked_add(BLOCK - 1).map(|sum| sum / BLOCK)
}

fn verify_gold_pci(api: &Api, device: i32) -> Result<(), Error> {
    // CUDA Driver API: cuDeviceGetPCIBusId(char *pciBusId, int len, CUdevice dev).
    // A 32-byte caller-owned buffer exceeds the documented 13-byte minimum.
    let mut bytes = [0xff_u8; 32];
    // SAFETY: bytes is writable for exactly the passed size and device is
    // the driver-selected valid ordinal. No pointer is retained.
    let rc = unsafe { (api.device_pci)(bytes.as_mut_ptr().cast(), 32, device) };
    if rc != 0 || !gold_pci_bytes(&bytes) {
        return Err(fault("E28 CUDA PCI identity mismatch"));
    }
    Ok(())
}

fn gold_pci_bytes(bytes: &[u8]) -> bool {
    let Some(nul) = bytes.iter().position(|b| *b == 0) else {
        return false;
    };
    matches!(&bytes[..nul], b"0000:01:00.0" | b"00000000:01:00.0")
}

fn attribute(api: &Api, device: i32, attrib: i32) -> Result<i32, Error> {
    let mut value = 0_i32;
    // SAFETY: `value` is the out parameter. `device` is a live ordinal.
    let rc = unsafe { (api.device_attr)(&raw mut value, attrib, device) };
    api.check(rc, "cuDeviceGetAttribute failed")?;
    Ok(value)
}

fn load_packed_module(api: &Api) -> Result<(*mut c_void, *mut c_void, *mut c_void), Error> {
    let mut image = crate::PTX.as_bytes().to_vec();
    image.push(0);
    let mut info = vec![0_u8; 16 * 1024];
    let mut err = vec![0_u8; info.len()];
    let mut options = [
        JIT_INFO_LOG_BUFFER,
        JIT_INFO_LOG_BUFFER_SIZE_BYTES,
        JIT_ERROR_LOG_BUFFER,
        JIT_ERROR_LOG_BUFFER_SIZE_BYTES,
    ];
    let mut values = [
        info.as_mut_ptr().cast::<c_void>(),
        LOG_BYTES as *mut c_void,
        err.as_mut_ptr().cast::<c_void>(),
        LOG_BYTES as *mut c_void,
    ];
    let mut module = ptr::null_mut();
    // SAFETY: `image` is NUL-terminated PTX and stays live for the call.
    // The JIT log buffers stay live; numeric sizes are void* values, never addresses. Options
    // 3, 4, 5, and 6 are the info and error log buffer options.
    let rc = unsafe {
        (api.module_load)(
            &raw mut module,
            image.as_ptr().cast(),
            4,
            options.as_mut_ptr(),
            values.as_mut_ptr(),
        )
    };
    if rc != 0 {
        return Err(fault("cuModuleLoadDataEx failed"));
    }
    let ternary = module_function(api, module, b"gemm_i64_packed_ternary\0")?;
    let pentary = module_function(api, module, b"gemm_i64_packed_pentary\0")?;
    Ok((module, ternary, pentary))
}

fn module_function(
    api: &Api,
    module: *mut c_void,
    name: &'static [u8],
) -> Result<*mut c_void, Error> {
    let mut function = ptr::null_mut();
    // SAFETY: `module` is the module just loaded. `name` is a NUL-terminated
    // entry exported by the embedded PTX.
    let rc = unsafe { (api.module_function)(&raw mut function, module, name.as_ptr().cast()) };
    if rc != 0 {
        return Err(fault("cuModuleGetFunction failed"));
    }
    Ok(function)
}

#[cfg(test)]
mod tests {
    use super::{grid_blocks, PackedGpu, PtxLoader};
    use computing_oracle::backend::{
        execute, prepare_ternary, prepare_ternary_bytes, BackendId, ExecuteRequest, PreparedWeights,
    };
    use computing_oracle::{Error, Ternary};
    use std::process::Command;

    #[test]
    fn admitted_grid_fits_in_u32() {
        let nout = u32::MAX - 32;
        assert_eq!(grid_blocks(nout), Some((u32::MAX - 1) / 32));
        assert_eq!(grid_blocks(0), Some(0));
        assert_eq!(grid_blocks(1), Some(1));
        assert_eq!(grid_blocks(32), Some(1));
        assert_eq!(grid_blocks(33), Some(2));
    }

    fn ternary(values: &[i8]) -> Vec<Ternary> {
        values
            .iter()
            .map(|value| Ternary::try_from(*value).unwrap())
            .collect()
    }

    fn cpu_y(prepared: &PreparedWeights, activations: &[i8], batch: usize) -> Vec<i64> {
        execute(
            ExecuteRequest {
                backend: BackendId::CpuOracle,
                cpu_fallback: false,
                activations,
                batch,
                prepared,
            },
            None,
        )
        .unwrap()
        .y
    }

    fn gpu(
        loader: &PtxLoader,
        prepared: &PreparedWeights,
        activations: &[i8],
        batch: usize,
    ) -> computing_oracle::backend::Executed {
        execute(
            ExecuteRequest {
                backend: BackendId::PtxPackedSm75V1,
                cpu_fallback: false,
                activations,
                batch,
                prepared,
            },
            Some(loader),
        )
        .unwrap()
    }

    fn temperature() -> f64 {
        let out = Command::new("nvidia-smi")
            .args([
                "--query-gpu=temperature.gpu",
                "--format=csv,noheader,nounits",
            ])
            .output()
            .expect("nvidia-smi");
        assert!(out.status.success(), "nvidia-smi telemetry missing");
        let text = String::from_utf8(out.stdout).expect("temperature.gpu");
        let token = text
            .split_whitespace()
            .next()
            .expect("temperature.gpu missing");
        token.parse::<f64>().expect("temperature.gpu parse")
    }

    fn stamp() -> String {
        let out = Command::new("date")
            .arg("+%Y-%m-%d %H:%M:%S")
            .output()
            .expect("date");
        assert!(out.status.success(), "date failed");
        String::from_utf8(out.stdout)
            .expect("date")
            .trim()
            .to_string()
    }

    fn journal_bad(since: &str) -> String {
        let out = Command::new("journalctl")
            .args(["-k", "--no-pager", "-o", "short-iso", "--since", since])
            .output()
            .expect("journalctl");
        assert!(out.status.success(), "kernel telemetry unavailable");
        assert_eq!(out.stderr, b"", "kernel telemetry unavailable");
        let text = String::from_utf8_lossy(&out.stdout);
        let mut bad = String::new();
        for line in text.lines() {
            let lower = line.to_ascii_lowercase();
            if lower.contains("xid")
                || lower.contains("aer")
                || lower.contains("pcie bus error")
                || lower.contains("acpi error")
                || lower.contains("fallen off")
                || lower.contains("nvrm")
            {
                bad.push_str(line);
                bad.push('\n');
            }
        }
        bad
    }

    #[test]
    #[ignore = "real sm_75 launch; set COMPUTING_PTX_GPU=1"]
    // Runtime refusal. A const assert of the hold would reject this crate while it stays false.
    #[allow(clippy::assertions_on_constants)]
    fn gpu_matches_the_cpu_oracle() {
        assert_eq!(
            std::env::var("COMPUTING_PTX_GPU").ok().as_deref(),
            Some("1"),
            "set COMPUTING_PTX_GPU=1 to run the real loader"
        );
        const {
            assert!(!crate::PRODUCTION_READY);
        }
        assert!(
            crate::LIVE_QUALIFICATION_ENABLED,
            "live qualification blocked: independent hard deadline and telemetry supervisor not qualified"
        );
        let before = temperature();
        assert!(before < 75.0, "temperature {before}");
        let since = stamp();
        let before_log = journal_bad(&since);
        assert_eq!(before_log, "", "kernel log before launch");
        let loader = PtxLoader::open().unwrap();
        assert!(matches!(
            prepare_ternary_bytes(&[243], 1, 5).unwrap_err(),
            Error::InvalidCode { code: 243, .. }
        ));
        assert!(matches!(
            prepare_ternary_bytes(&[65], 1, 4).unwrap_err(),
            Error::NonCanonicalTail { .. }
        ));
        assert_eq!(loader.weight_allocs(), 0);
        assert_eq!(loader.launches(), 0);

        let weights = ternary(&[1, -1, 0, 1, -1, -1, 1, 0]);
        let prepared = prepare_ternary(&weights, 2, 4).unwrap();
        let first = [10_i8, -20, 30, 127];
        let gpu_first = gpu(&loader, &prepared, &first, 1);
        assert!(gpu_first.gpu_output_attached);
        assert_eq!(gpu_first.backend_id, BackendId::PtxPackedSm75V1);
        assert_eq!(gpu_first.y, cpu_y(&prepared, &first, 1));
        assert_eq!(gpu_first.y, vec![157, 40]);
        assert_eq!(loader.weight_allocs(), 1);
        assert!(!prepared.uploaded());
        assert_eq!(prepared.device_bytes(), 0);

        let second = [-128_i8, 127, -5, 9];
        let gpu_second = gpu(&loader, &prepared, &second, 1);
        assert_eq!(gpu_second.y, vec![-246, -4]);
        assert_eq!(gpu_second.y, cpu_y(&prepared, &second, 1));
        assert!(gpu_second.gpu_output_attached);
        assert_eq!(loader.weight_allocs(), 1);

        let pentary_weights = [-2_i8, 2, 2, -2]
            .iter()
            .map(|value| computing_oracle::Pentary::try_from(*value).unwrap())
            .collect::<Vec<_>>();
        let pentary_prepared =
            computing_oracle::backend::prepare_pentary(&pentary_weights, 1, 4).unwrap();
        let extreme = [-128_i8, 127, -1, 1];
        let gpu_extreme = gpu(&loader, &pentary_prepared, &extreme, 1);
        assert_eq!(gpu_extreme.y, vec![506]);
        assert_eq!(gpu_extreme.y, cpu_y(&pentary_prepared, &extreme, 1));
        assert!(gpu_extreme.gpu_output_attached);
        assert_eq!(loader.weight_allocs(), 2);

        let zero_k = prepare_ternary(&[], 1, 0).unwrap();
        let launches = loader.launches();
        let gpu_zero = gpu(&loader, &zero_k, &[], 1);
        assert_eq!(gpu_zero.y, vec![0]);
        assert_eq!(gpu_zero.y, cpu_y(&zero_k, &[], 1));
        assert!(gpu_zero.gpu_output_attached);
        assert_eq!(loader.launches(), launches + 1);
        assert_eq!(loader.weight_allocs(), 2);

        let row = prepare_ternary(&ternary(&[1, 0, -1, 1]), 1, 4).unwrap();
        let launches = loader.launches();
        let empty = gpu(&loader, &row, &[], 0);
        assert_eq!(empty.y, [] as [i64; 0]);
        assert!(!empty.gpu_output_attached);
        assert_eq!(loader.launches(), launches);
        let direct = PackedGpu::execute(&loader, &row, &[], 0).unwrap();
        assert_eq!(direct, [] as [i64; 0]);
        assert_eq!(loader.launches(), launches);

        loader.release_weights().unwrap();
        assert_eq!(loader.live_bytes(), 0);
        let after = temperature();
        assert!(after < 75.0, "temperature {after}");
        let after_log = journal_bad(&since);
        assert_eq!(after_log, "", "kernel log after launch");
        loader.close().unwrap();
    }
}

#[cfg(test)]
mod mock_contract {
    use super::*;

    thread_local! {
        static STACK: RefCell<Vec<usize>> = RefCell::new(vec![11]);
        static FAIL_POP: Cell<bool> = const { Cell::new(false) };
        static DESTROYED: Cell<usize> = const { Cell::new(0) };
    }
    fn handle(value: usize) -> *mut c_void {
        value as *mut c_void
    }
    macro_rules! stub {
        ($name:ident($($kind:ty),* $(,)?)) => {
            unsafe extern "C" fn $name($(_: $kind),*) -> i32 {
                999
            }
        };
    }
    stub!(init(u32));
    stub!(count(*mut i32));
    stub!(device(*mut i32, i32));
    stub!(attr(*mut i32, i32, i32));
    unsafe extern "C" fn gold_pci(out: *mut i8, len: i32, device: i32) -> i32 {
        let bytes = b"0000:01:00.0\0";
        if len < 13 || device != 0 {
            return 999;
        }
        // SAFETY: the caller supplies a writable length-checked buffer.
        unsafe { std::ptr::copy_nonoverlapping(bytes.as_ptr(), out.cast(), bytes.len()) };
        0
    }
    stub!(create(*mut *mut c_void, u32, i32));
    stub!(alloc(*mut u64, usize));
    stub!(free(u64));
    stub!(htod(u64, *const c_void, usize));
    stub!(dtoh(*mut c_void, u64, usize));
    stub!(sync());
    stub!(
        launch(
            *mut c_void,
            u32,
            u32,
            u32,
            u32,
            u32,
            u32,
            u32,
            *mut c_void,
            *mut *mut c_void,
            *mut *mut c_void,
        )
    );

    unsafe extern "C" fn get(out: *mut *mut c_void) -> i32 {
        let current = STACK.with(|s| s.borrow().last().copied().unwrap_or(0));
        unsafe { *out = handle(current) };
        0
    }
    unsafe extern "C" fn push(ctx: *mut c_void) -> i32 {
        STACK.with(|s| s.borrow_mut().push(ctx as usize));
        0
    }
    unsafe extern "C" fn pop(out: *mut *mut c_void) -> i32 {
        if FAIL_POP.with(Cell::get) {
            return 999;
        }
        let value = STACK.with(|s| s.borrow_mut().pop().unwrap_or(0));
        unsafe { *out = handle(value) };
        0
    }
    unsafe extern "C" fn destroy(ctx: *mut c_void) -> i32 {
        DESTROYED.with(|x| x.set(ctx as usize));
        STACK.with(|s| s.borrow_mut().retain(|v| *v != ctx as usize));
        0
    }
    unsafe extern "C" fn jit(
        out: *mut *mut c_void,
        _: *const c_void,
        n: u32,
        opts: *mut i32,
        values: *mut *mut c_void,
    ) -> i32 {
        if n != 4 {
            return 999;
        }
        let options = unsafe { std::slice::from_raw_parts(opts, 4) };
        let args = unsafe { std::slice::from_raw_parts(values, 4) };
        if options != [3, 4, 5, 6]
            || args[1] as usize != LOG_BYTES
            || args[3] as usize != LOG_BYTES
            || args[0].is_null()
            || args[2].is_null()
        {
            return 999;
        }
        // Only after exact size checks, touch last byte in each buffer.
        unsafe {
            *args[0].cast::<u8>().add(LOG_BYTES - 1) = 0;
            *args[2].cast::<u8>().add(LOG_BYTES - 1) = 0;
            *out = handle(42);
        }
        0
    }
    unsafe extern "C" fn function(out: *mut *mut c_void, module: *mut c_void, _: *const i8) -> i32 {
        if module != handle(42) {
            return 999;
        }
        unsafe { *out = handle(43) };
        0
    }
    fn api() -> Api {
        Api {
            handle: ptr::null_mut(),
            init,
            device_count: count,
            device_get: device,
            device_attr: attr,
            device_pci: gold_pci,
            driver_version: count,
            ctx_create: create,
            ctx_destroy: destroy,
            ctx_get_current: get,
            ctx_push_current: push,
            ctx_pop_current: pop,
            mem_alloc: alloc,
            mem_free: free,
            hto_d: htod,
            d_to_h: dtoh,
            sync,
            module_load: jit,
            module_function: function,
            launch,
            error_string: None,
        }
    }
    fn state() -> ContextState {
        STACK.with(|s| *s.borrow_mut() = vec![11]);
        FAIL_POP.with(|v| v.set(false));
        DESTROYED.with(|v| v.set(0));
        ContextState {
            api: api(),
            ctx: handle(22),
            ternary: handle(43),
            pentary: handle(43),
            live: Cell::new(0),
            launches: Cell::new(0),
            output_guard_checks: Cell::new(0),
            weight_allocs: Cell::new(0),
            started: Instant::now(),
            poisoned: Cell::new(false),
            _thread: PhantomData,
        }
    }
    #[test]
    fn mock_jit_abi_numeric_lengths() {
        let (module, _, _) = load_packed_module(&api()).unwrap();
        assert_eq!(module, handle(42));
    }
    #[test]
    fn mock_context_restores_foreign_stack_on_success_and_fault() {
        let s = state();
        s.within_context(|| {
            assert_eq!(get_current(&s.api)?, handle(22));
            Ok(())
        })
        .unwrap();
        assert_eq!(get_current(&s.api).unwrap(), handle(11));
        assert!(matches!(
            s.within_context(|| s.checked_call(999, "mock fault")),
            Err(Error::BackendFault { .. })
        ));
        assert_eq!(get_current(&s.api).unwrap(), handle(11));
        assert!(matches!(s.admit_work(), Err(Error::BackendFault { .. })));
        drop(s);
        assert_eq!(DESTROYED.with(Cell::get), 22);
        assert_eq!(STACK.with(|x| x.borrow().clone()), vec![11]);
    }
    #[test]
    fn mock_failed_pop_poisons_and_does_not_destroy_foreign_context() {
        let s = state();
        assert!(matches!(
            s.within_context(|| {
                FAIL_POP.with(|v| v.set(true));
                Ok(())
            }),
            Err(Error::BackendFault { .. })
        ));
        assert!(s.poisoned.get());
        drop(s);
        assert_eq!(DESTROYED.with(Cell::get), 22);
        assert_eq!(STACK.with(|x| x.borrow().clone()), vec![11]);
    }
    #[test]
    fn mock_failed_free_retains_charge_and_restores_context() {
        let s = state();
        s.live.set(16);
        assert!(matches!(
            s.release(123, 16),
            Err(Error::BackendFault { .. })
        ));
        assert!(s.poisoned.get());
        assert_eq!(s.live.get(), 16);
        assert_eq!(get_current(&s.api).unwrap(), handle(11));
    }
    #[test]
    fn mock_live_open_stays_blocked_before_dlopen() {
        assert!(matches!(PtxLoader::open(), Err(Error::BackendFault { .. })));
        assert!(matches!(
            PtxLoader::open_e28_gold(),
            Err(Error::BackendFault { .. })
        ));
    }

    #[test]
    fn mock_gold_pci_identity_is_exact() {
        assert!(verify_gold_pci(&api(), 0).is_ok());
        assert!(matches!(
            verify_gold_pci(&api(), 1),
            Err(Error::BackendFault { .. })
        ));
        assert!(gold_pci_bytes(b"00000000:01:00.0\0"));
        for bad in [
            b"0000:01:00.1\0".as_slice(),
            b"0000:01:00.0",
            b"0000:02:00.0\0",
            b"",
        ] {
            assert!(!gold_pci_bytes(bad));
        }
    }
    // Single-buffer Driver API mocks: no CUDA library, driver, or device.
    thread_local! {
        static OUTPUT_MEM: RefCell<Vec<u8>> = const { RefCell::new(Vec::new()) };
    }
    const MOCK_BASE: u64 = 0x1000;

    unsafe extern "C" fn output_alloc(out: *mut u64, size: usize) -> i32 {
        let ok = OUTPUT_MEM.with(|m| {
            let mut mem = m.borrow_mut();
            if !mem.is_empty() || size == 0 || size > 1024 {
                return false;
            }
            mem.resize(size, 0);
            true
        });
        if !ok {
            return 999;
        }
        // SAFETY: allocator caller provides a valid u64 out pointer.
        unsafe { *out = MOCK_BASE };
        0
    }
    unsafe extern "C" fn output_free(address: u64) -> i32 {
        if address != MOCK_BASE {
            return 999;
        }
        OUTPUT_MEM.with(|m| {
            let mut mem = m.borrow_mut();
            if mem.is_empty() {
                return 999;
            }
            mem.clear();
            0
        })
    }
    unsafe extern "C" fn output_upload(address: u64, src: *const c_void, size: usize) -> i32 {
        if address != MOCK_BASE || src.is_null() {
            return 999;
        }
        OUTPUT_MEM.with(|m| {
            let mut mem = m.borrow_mut();
            if mem.len() != size {
                return 999;
            }
            // SAFETY: the exact guarded allocation size has been checked,
            // and the synchronous caller supplies a source slice of that size.
            let bytes = unsafe { std::slice::from_raw_parts(src.cast::<u8>(), size) };
            mem.copy_from_slice(bytes);
            0
        })
    }
    unsafe extern "C" fn output_download(dst: *mut c_void, address: u64, size: usize) -> i32 {
        if address != MOCK_BASE || dst.is_null() {
            return 999;
        }
        OUTPUT_MEM.with(|m| {
            let mem = m.borrow();
            if mem.len() != size {
                return 999;
            }
            // SAFETY: the exact guarded allocation size has been checked,
            // and the synchronous caller provides a writable buffer of that size.
            let bytes = unsafe { std::slice::from_raw_parts_mut(dst.cast::<u8>(), size) };
            bytes.copy_from_slice(&mem);
            0
        })
    }

    fn output_state() -> std::rc::Rc<ContextState> {
        let mut s = state();
        OUTPUT_MEM.with(|m| m.borrow_mut().clear());
        s.api.mem_alloc = output_alloc;
        s.api.mem_free = output_free;
        s.api.hto_d = output_upload;
        s.api.d_to_h = output_download;
        std::rc::Rc::new(s)
    }

    #[test]
    fn guarded_output_layout_checks_overflow_and_budget() {
        let layout = OutputLayout::new(2).unwrap();
        assert_eq!(layout.total_bytes, 80);
        assert_eq!(layout.payload_ptr(MOCK_BASE).unwrap(), MOCK_BASE + 32);
        for address in [0, MOCK_BASE + 1, u64::MAX - 7] {
            assert!(matches!(
                layout.payload_ptr(address),
                Err(Error::BackendFault { .. })
            ));
        }
        assert!(matches!(
            OutputLayout::new(usize::MAX),
            Err(Error::ShapeOverflow { .. })
        ));
        let full = OutputLayout::new(usize::try_from(MAX_DEVICE_BYTES / 8).unwrap()).unwrap();
        assert!(matches!(
            enforce_device_budget(0, 0, u64::try_from(full.total_bytes).unwrap()),
            Err(Error::ResourceLimit { .. })
        ));
        let s = output_state();
        s.live.set(MAX_DEVICE_BYTES - 63);
        assert!(matches!(
            GuardedOutput::new(&s, layout),
            Err(Error::ResourceLimit { .. })
        ));
        assert!(OUTPUT_MEM.with(|m| m.borrow().is_empty()));
    }

    #[test]
    fn guarded_output_mock_reads_exact_payload_and_releases_base() {
        let s = output_state();
        let y = GuardedOutput::new(&s, OutputLayout::new(2).unwrap()).unwrap();
        assert_eq!(s.live.get(), 80);
        assert_eq!(y.payload_ptr, MOCK_BASE + 32);
        OUTPUT_MEM.with(|m| {
            let mut bytes = m.borrow_mut();
            assert_eq!(&bytes[..32], &[Y_PREFIX; 32]);
            assert_eq!(&bytes[32..48], &[Y_UNWRITTEN; 16]);
            assert_eq!(&bytes[48..], &[Y_SUFFIX; 32]);
            bytes[32..40].copy_from_slice(&157_i64.to_le_bytes());
            bytes[40..48].copy_from_slice(&(-128_i64).to_le_bytes());
        });
        assert_eq!(y.read().unwrap(), [157, -128]);
        assert!(!s.poisoned.get());
        y.free().unwrap();
        assert_eq!(s.live.get(), 0);
        assert!(OUTPUT_MEM.with(|m| m.borrow().is_empty()));
    }

    #[test]
    fn guarded_output_mock_refuses_prefix_or_suffix_damage_and_reaps() {
        // One byte at either end, or immediately adjoining the logical output.
        for index in [0, 31, 48, 79] {
            let s = output_state();
            let y = GuardedOutput::new(&s, OutputLayout::new(2).unwrap()).unwrap();
            OUTPUT_MEM.with(|m| m.borrow_mut()[index] ^= 1);
            assert!(matches!(y.read(), Err(Error::BackendFault { .. })));
            assert!(s.poisoned.get());
            assert!(matches!(s.admit_work(), Err(Error::BackendFault { .. })));
            y.free().unwrap();
            assert_eq!(s.live.get(), 0);
            assert!(OUTPUT_MEM.with(|m| m.borrow().is_empty()));
        }
    }
}
