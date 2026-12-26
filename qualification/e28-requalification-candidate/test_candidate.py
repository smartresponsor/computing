"""CPU-only, mocked CUDA ABI/lifecycle, no driver, process or telemetry access."""
import ctypes as C
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import json
import os
import struct

import candidate as c
import run

PCI="0000:01:00.0"


def assign(out,typ,value):
    C.cast(out,C.POINTER(typ))[0]=value


class Symbol:
    def __init__(self,owner,name):
        self.owner,self.name=owner,name
    def __call__(self,*args):
        return self.owner.call(self.name,*args)


class FakeDriver:
    """Independent host implementation of fake memory and CUDA functions.
    No dynamic library access. Mock handles never represent host addresses."""
    def __init__(self,fault=None):
        self.fault=fault
        self.calls=[]
        self.context=0
        self.next=0x10000
        self.mem={}
        self.functions={}
        for name in c.Driver.signatures:
            setattr(self,name,Symbol(self,name))
    def new(self):
        self.next+=0x10000
        return self.next
    def call(self,name,*a):
        self.calls.append(name)
        if self.fault==name:
            self.fault=None
            return 999
        if name=="cuCtxGetCurrent":
            assign(a[0],c.P,self.context)
        elif name=="cuDeviceGetByPCIBusId":
            assert a[1]==PCI.encode();assign(a[0],c.INT,0)
        elif name=="cuDeviceGetPCIBusId":
            C.memmove(a[0],PCI.encode()+b"\0",len(PCI)+1)
        elif name=="cuDeviceGetAttribute":
            assign(a[0],c.INT,{75:7,76:5}[a[1]])
        elif name=="cuCtxCreate_v2":
            self.context=self.new();assign(a[0],c.P,self.context)
        elif name=="cuCtxDestroy_v2":
            assert a[0].value==self.context;self.context=0;self.mem.clear()
        elif name=="cuModuleLoadDataEx":
            assert a[2]==4 and list(a[3])==[3,4,5,6]
            # Immediate numeric byte counts in void* slots, NOT addresses.
            assert a[4][1]==a[4][3]==c.LOG_BYTES
            assert a[4][0]!=a[4][2] and a[4][0]>c.LOG_BYTES and a[4][2]>c.LOG_BYTES
            assert C.string_at(a[1]).startswith(b"\n.version 8.5")
            # Prove actual buffers exist through the final allocated byte.
            C.memmove(a[4][0]+c.LOG_BYTES-1,b"\0",1)
            C.memmove(a[4][2]+c.LOG_BYTES-1,b"\0",1)
            assign(a[0],c.P,self.new())
        elif name=="cuModuleGetFunction":
            handle=self.new();self.functions[handle]=a[2].decode();assign(a[0],c.P,handle)
        elif name=="cuMemAlloc_v2":
            assert a[1]>0
            address=self.new();self.mem[address]=bytearray(a[1]);assign(a[0],c.D,address)
        elif name=="cuMemFree_v2":
            del self.mem[a[0].value]
        elif name=="cuMemcpyHtoD_v2":
            self.mem[a[0].value][:]=C.string_at(a[1],a[2])
        elif name=="cuMemcpyDtoH_v2":
            C.memmove(a[0],bytes(self.mem[a[1].value]),a[2])
        elif name=="cuLaunchKernel":
            assert a[1]>=1 and a[2:7]==(1,1,c.BLOCK,1,1) and a[7]==0
            params=a[9]
            xptr,wptr,yptr=[C.cast(params[i],C.POINTER(c.D))[0] for i in range(3)]
            b,m,k=[C.cast(params[i],C.POINTER(c.U))[0] for i in range(3,6)]
            x=list(self.mem.get(xptr,[]));raw=list(self.mem.get(wptr,[]))
            xv=[v if v<128 else v-256 for v in x]
            kernel=self.functions[a[0].value]
            if kernel.endswith("_unpacked"):
                weights=[v if v<128 else v-256 for v in raw]
            else:
                base,group,offset=(3,5,1) if kernel.endswith("ternary") else (5,3,2)
                stride=(k+group-1)//group
                weights=[(raw[row*stride+j//group]//base**(j%group))%base-offset for row in range(m) for j in range(k)]
            out=[sum(xv[i*k+j]*weights[l*k+j] for j in range(k)) for i in range(b) for l in range(m)]
            self.mem[yptr][:]=b"".join(struct.pack("<q",v) for v in out)
        return 0


class Offline(unittest.TestCase):
    def setUp(self):
        self.deny_c=patch.object(C,"CDLL",side_effect=AssertionError("real CUDA denied"))
        self.deny_p=patch.object(subprocess,"Popen",side_effect=AssertionError("subprocess denied"))
        self.deny_c.start();self.deny_p.start()
        self.addCleanup(self.deny_p.stop);self.addCleanup(self.deny_c.stop)

    def test_cpu_and_artifact_pins(self):
        self.assertEqual(run.cpu_only()["cases"],25)
        images=c.verified_images()
        self.assertEqual(c.digest(images["packed"]),c.ARTIFACTS["packed"][1])
        with tempfile.TemporaryDirectory() as root:
            p=Path(root)
            for key,(name,_sha) in c.ARTIFACTS.items(): (p/name).write_bytes(images[key])
            (p/c.ARTIFACTS["packed"][0]).write_bytes(b"modified")
            with self.assertRaisesRegex(c.QualificationError,"PTX_HASH_MISMATCH"):
                c.verified_images(p)
            (p/c.ARTIFACTS["packed"][0]).unlink()
            (p/c.ARTIFACTS["packed"][0]).symlink_to(c.ARCHIVE/c.ARTIFACTS["packed"][0])
            with self.assertRaises(OSError): c.verified_images(p)

    def test_abi_and_numerics(self):
        fake=FakeDriver();driver=c.Driver(fake)
        driver.open(PCI,c.verified_images())
        for value in c.fixtures():
            res=driver.run(value)
            self.assertEqual(res["output_sha256"],c.digest(c.oracle(value)))
            self.assertEqual(res["launches"],2 if value.b*value.m else 0)
            self.assertFalse(driver.allocations)
        self.assertEqual(driver.launches,46)
        self.assertEqual(fake.calls.count("cuModuleLoadDataEx"),2)
        self.assertEqual(driver.close(),[])
        self.assertEqual(fake.context,0)
        self.assertEqual(driver.close(),[])
        self.assertFalse(fake.mem)
        with self.assertRaisesRegex(c.QualificationError,"SESSION_POISONED"):
            driver.run(c.fixtures()[0])

    def test_shape_and_limits_no_cuda(self):
        for value,code in [
            (c.case("bad","ternary",[2],[2],1,1,1),"INVALID_WEIGHT"),
            (c.case("bad","pentary",[128],[2],1,1,1),"INVALID_ACTIVATION"),
            (c.case("bad","pentary",[],[],1,1,c.U32-1),"PTX_INDEX_BOUND"),
            (c.case("bad","ternary",[],[],1<<20,1<<20,0),"PTX_INDEX_BOUND"),
            (c.case("bad","ternary",[],[],1,1,1),"LENGTH_MISMATCH"),
        ]:
            with self.assertRaisesRegex(c.QualificationError,code): c.validate(value)
        fake=FakeDriver();driver=c.Driver(fake)
        driver.open(PCI,c.verified_images())
        with self.assertRaisesRegex(c.QualificationError,"RESOURCE_LIMIT"): driver.allocate(c.MAX_BYTES+1)
        self.assertNotIn("cuMemAlloc_v2",fake.calls)
        self.assertEqual(driver.close(),[])

    def test_partial_open_and_faults(self):
        for name in ("cuInit","cuCtxGetCurrent","cuDeviceGetByPCIBusId","cuDeviceGetPCIBusId",
                     "cuDeviceGetAttribute","cuCtxCreate_v2","cuModuleLoadDataEx","cuModuleGetFunction"):
            with self.subTest(name=name):
                fake=FakeDriver(name);driver=c.Driver(fake)
                with self.assertRaises(c.QualificationError): driver.open(PCI,c.verified_images())
                with self.assertRaisesRegex(c.QualificationError,"SESSION_POISONED"): driver.run(c.fixtures()[0])
                with self.assertRaisesRegex(c.QualificationError,"SESSION_POISONED"): driver.open(PCI,c.verified_images())
                driver.close()
                self.assertEqual(fake.context,0)
                self.assertNotIn("cuLaunchKernel",fake.calls)
        for name in ("cuMemAlloc_v2","cuMemcpyHtoD_v2","cuLaunchKernel","cuCtxSynchronize","cuMemcpyDtoH_v2","cuMemFree_v2"):
            with self.subTest(name=name):
                fake=FakeDriver();driver=c.Driver(fake);driver.open(PCI,c.verified_images());fake.fault=name
                with self.assertRaises(c.QualificationError): driver.run(c.fixtures()[0])
                launches=fake.calls.count("cuLaunchKernel")
                with self.assertRaisesRegex(c.QualificationError,"SESSION_POISONED"): driver.run(c.fixtures()[0])
                failure=driver.close()
                self.assertEqual(fake.calls.count("cuLaunchKernel"),launches)
                self.assertEqual(fake.context,0)
                if name=="cuMemFree_v2":
                    self.assertIn("CUDA_FREE_UNCONFIRMED",failure)
                    self.assertEqual(fake.calls.count("cuMemFree_v2"),3) # no retry of ambiguous pointer
        for name in ("cuModuleUnload","cuCtxDestroy_v2","cuCtxGetCurrent"):
            with self.subTest(name=name):
                fake=FakeDriver();driver=c.Driver(fake);driver.open(PCI,c.verified_images());fake.fault=name
                self.assertTrue(driver.close())

    def test_default_denial_and_output(self):
        with patch.object(run,"supervise",side_effect=AssertionError("no launch")):
            self.assertEqual(run.main([]),78)
            self.assertEqual(run.main(["--gpu"]),78)
            self.assertEqual(run.main(["--gpu","--owner-go","wrong","--pci",PCI,"--case","ternary_example","--output-root","/tmp"]),78)
            self.assertEqual(run.main(["--gpu","--owner-go",run.OWNER_ACK,"--pci",PCI,"--case","ternary_example","--output-root","/tmp"]),78)
            self.assertEqual(run.main(["--cpu-only"]),0)
        with tempfile.TemporaryDirectory() as root:
            parent=Path(root);a=run.fresh_output(parent);b=run.fresh_output(parent)
            self.assertNotEqual(a,b);self.assertEqual(a.stat().st_mode&0o777,0o700)
            run.write_receipt(a,{"status":"fixture"})
            with self.assertRaises(FileExistsError): run.write_receipt(a,{"status":"oops"})
            self.assertEqual(json.loads((a/"receipt.json").read_bytes()),{"status":"fixture"})
            os.chmod(parent,0o775)
            with self.assertRaisesRegex(c.QualificationError,"OUTPUT_ROOT_NOT_OWNER_PRIVATE"): run.fresh_output(parent)

    def test_telemetry_failure_and_supervisor(self):
        with patch.object(run.Telemetry,"boot_access"), patch.object(run,"bounded_command",side_effect=["00000000:01:00.0,7.5,50\n","NVRM: Xid test"]):
            with self.assertRaisesRegex(c.QualificationError,"HOST_KERNEL_EVENT_STOP"): run.Telemetry(PCI).check(1)
        with patch.object(run.Telemetry,"boot_access"), patch.object(run,"bounded_command",return_value="00000000:01:00.0,7.5,NaN\n"):
            with self.assertRaisesRegex(c.QualificationError,"TELEMETRY_IDENTITY_UNVERIFIED"): run.Telemetry(PCI).check(1)
        with patch.object(run.Telemetry,"boot_access"), patch.object(run,"bounded_command",return_value="00000000:01:00.0,7.5,75\n"):
            with self.assertRaisesRegex(c.QualificationError,"THERMAL_STOP"): run.Telemetry(PCI).check(1)
        with patch.object(run,"LIVE_QUALIFICATION_ENABLED",True), patch.object(run.Telemetry,"check",side_effect=c.QualificationError("TELEMETRY_UNAVAILABLE")), patch.object(run.multiprocessing,"get_context",side_effect=AssertionError("no worker")):
            result=run.supervise(PCI,c.verified_images(),c.fixtures()[0])
            self.assertFalse(result["worker_started"]);self.assertEqual(result["status"],"TELEMETRY_UNAVAILABLE")
        with patch.object(run.Telemetry,"check",side_effect=AssertionError("no telemetry on source hold")):
            result=run.supervise(PCI,c.verified_images(),c.fixtures()[0])
            self.assertEqual(result["status"],"E28_LIVE_SOURCE_HOLD");self.assertFalse(result["worker_started"])
        # Empty/denied log output cannot pass the positive boot-access witness.
        with patch.object(Path,"read_text",return_value="01234567-89ab-cdef-0123-456789abcdef"), patch.object(run,"bounded_command",return_value=""):
            with self.assertRaisesRegex(c.QualificationError,"KERNEL_JOURNAL_ACCESS_UNVERIFIED"):
                run.Telemetry(PCI).boot_access(1)
        record=json.dumps({"_TRANSPORT":"kernel","_BOOT_ID":"0123456789abcdef0123456789abcdef","__CURSOR":"fixture"})
        with patch.object(Path,"read_text",return_value="01234567-89ab-cdef-0123-456789abcdef"), patch.object(run,"bounded_command",return_value=record):
            meter=run.Telemetry(PCI);meter.boot_access(1);self.assertEqual(meter.boot_id,"0123456789abcdef0123456789abcdef")
        class Proc:
            def is_alive(self): return True
        class Conn:
            def poll(self,_): return False
        clock=iter([0,0,0.1,0.2,0.3])
        with self.assertRaisesRegex(c.QualificationError,"SUPERVISOR_DEADLINE"):
            run.wait_message(Conn(),Proc(),0.2,None,clock=lambda:next(clock))
        class Hung:
            def __init__(self): self.calls=[]
            def is_alive(self): return True
            def terminate(self):self.calls.append("term")
            def kill(self):self.calls.append("kill")
            def join(self,n):self.calls.append(n)
        h=Hung();self.assertFalse(run.stop_worker(h));self.assertEqual(h.calls,["term",1,"kill",1])


if __name__=="__main__":unittest.main()
