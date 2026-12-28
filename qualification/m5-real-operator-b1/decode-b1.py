import ctypes,hashlib,json,math,pathlib,struct,sys
D=pathlib.Path(sys.argv[1]).resolve(); K=2560;M=6912;B=1
def sha(b):return hashlib.sha256(b).hexdigest()
def f32(x):return struct.unpack('<f',struct.pack('<f',x))[0]
w=(D/'weight.i2s').read_bytes(); assert len(w)==M*K//4+32
payload=w[:-32];scale=struct.unpack_from('<f',w,len(payload))[0]
assert sha(payload)=='c59c2cc277044d0fe208211e2712ad8c5f0cbbd8fa21c480bd58fe11fcf13016'
assert math.isfinite(scale) and scale>0
# I2_S planar code order (each 32-byte block holds four groups of 32).
# Each 2-bit code 0/1/2 maps to -1/0/+1. Reject reserved 3.
decoded=bytearray(); tables=[bytes((((i>>shift)&3)-1)&255 for i in range(256)) for shift in (6,4,2,0)]
for start in range(0,len(payload),32):
    block=payload[start:start+32]
    for table in tables:decoded.extend(block.translate(table))
assert len(decoded)==M*K and set(decoded)<={0,1,255}
x=(D/'input.f32le').read_bytes();assert len(x)==B*K*4
values=struct.unpack('<'+'f'*(B*K),x); assert all(math.isfinite(v) for v in values)
lib=ctypes.CDLL(str((D.parent.parent/'build-original/3rdparty/llama.cpp/ggml/src/libggml.so').resolve()))
q=lib.quantize_row_i8_s;q.argtypes=[ctypes.POINTER(ctypes.c_float),ctypes.c_void_p,ctypes.c_int64,ctypes.POINTER(ctypes.c_float),ctypes.POINTER(ctypes.c_int32)];q.restype=None
out=bytearray();scales=[]
for b in range(B):
    row=values[b*K:(b+1)*K]; s=f32(127.0/max(0.00001,max(abs(v) for v in row)))
    qi=[max(-128,min(127,round(f32(v*s)))) for v in row];expected=bytes(v&255 for v in qi)
    c=(ctypes.c_float*K)(*row);dst=(ctypes.c_int8*K)();ns=ctypes.c_float();n_sum=ctypes.c_int32()
    q(c,dst,K,ctypes.byref(ns),ctypes.byref(n_sum))
    assert bytes(dst)==expected and struct.pack('<f',s)==struct.pack('<f',ns.value) and n_sum.value==sum(qi)
    out.extend(expected);scales.append(s)
for name,raw in [('weights.i8',decoded),('activations.i8',out),('scales.f32le',struct.pack('<2f',scale,*scales))]:
    with (D/name).open('xb') as f:f.write(raw)
print(json.dumps({'status':'REAL_WEIGHTS_PIN_AND_ACTIVATION_QUANTIZER_EXACT_PASS','shape':[B,M,K],'weight_sha256':sha(decoded),'activation_sha256':sha(out),'scale':scale,'activation_scales':scales,'weight_counts':{str(v if v<128 else v-256):decoded.count(v) for v in (255,0,1)}}))

