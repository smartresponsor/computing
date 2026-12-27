//! Generated-input E28 matrix: independent Python bytes vs the real Rust CPU oracle.
//! The root crate has no CUDA dependency. This test is copied into an isolated archive.
use computing_oracle::backend::{
    execute, prepare_pentary, prepare_ternary, BackendId, ExecuteRequest, PackedGpu,
    PreparedWeights,
};
use computing_oracle::{Error, Pentary, Ternary};

fn take<'a>(input: &mut &'a [u8], n: usize) -> &'a [u8] {
    let (value, rest) = input.split_at(n);
    *input = rest;
    value
}

fn u32_field(input: &mut &[u8]) -> usize {
    usize::try_from(u32::from_le_bytes(take(input, 4).try_into().unwrap())).unwrap()
}

#[test]
fn exact_matrix_against_rust_oracle() {
    let mut input = include_bytes!("e28-matrix-oracle.bin").as_slice();
    assert_eq!(take(&mut input, 8), b"E28MAT01");
    let count = u32_field(&mut input);
    assert_eq!(count, 145);
    for _ in 0..count {
        let id_len = u32_field(&mut input);
        let id = std::str::from_utf8(take(&mut input, id_len)).unwrap();
        let kind = take(&mut input, 1)[0];
        let b = u32_field(&mut input);
        let m = u32_field(&mut input);
        let k = u32_field(&mut input);
        let x: Vec<i8> = take(&mut input, b.checked_mul(k).unwrap())
            .iter()
            .map(|v| i8::from_ne_bytes([*v]))
            .collect();
        let w: Vec<i8> = take(&mut input, m.checked_mul(k).unwrap())
            .iter()
            .map(|v| i8::from_ne_bytes([*v]))
            .collect();
        let packed_len = u32_field(&mut input);
        let packed = take(&mut input, packed_len);
        let output_bytes = take(&mut input, b.checked_mul(m).unwrap().checked_mul(8).unwrap());
        let expected: Vec<i64> = output_bytes
            .chunks_exact(8)
            .map(|v| i64::from_le_bytes(v.try_into().unwrap()))
            .collect();

        let prepared = match kind {
            3 => {
                let w: Vec<_> = w.into_iter().map(|v| Ternary::try_from(v).unwrap()).collect();
                prepare_ternary(&w, m, k).unwrap()
            }
            5 => {
                let w: Vec<_> = w.into_iter().map(|v| Pentary::try_from(v).unwrap()).collect();
                prepare_pentary(&w, m, k).unwrap()
            }
            _ => panic!("invalid fixture alphabet: {id}"),
        };
        assert_eq!(prepared.payload(), packed, "{id}: packed bytes");
        let cpu = execute(
            ExecuteRequest {
                backend: BackendId::CpuOracle,
                cpu_fallback: false,
                activations: &x,
                batch: b,
                prepared: &prepared,
            },
            None,
        ).unwrap();
        assert_eq!(cpu.backend_id, BackendId::CpuOracle, "{id}");
        assert!(!cpu.gpu_output_attached, "{id}: not a GPU receipt");
        assert_eq!(cpu.y, expected, "{id}");
        if b == 0 || m == 0 {
            struct MustNotCall;
            impl PackedGpu for MustNotCall {
                fn execute(&self, _: &PreparedWeights, _: &[i8], _: usize) -> Result<Vec<i64>, Error> {
                    panic!("zero shape entered provider")
                }
            }
            let empty = execute(
                ExecuteRequest {
                    backend: BackendId::PtxPackedSm75V1,
                    cpu_fallback: false,
                    activations: &x,
                    batch: b,
                    prepared: &prepared,
                },
                Some(&MustNotCall),
            ).unwrap();
            assert!(!empty.gpu_output_attached, "{id}");
            assert!(empty.y.is_empty(), "{id}");
        }
    }
    assert!(input.is_empty(), "unexpected trailing fixture bytes");
}
