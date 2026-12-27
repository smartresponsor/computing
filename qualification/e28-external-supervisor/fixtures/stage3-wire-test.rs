// Appended to isolated tests/worker_ipc.rs; uses existing synthetic probe.
#[test]
fn stage3_maximum_full_wire_and_negative_cases() {
    let id="s3-pentary-6912x2560-b4";
    let (digest,values)=computing_gpu_supervisor::worker_ipc::stage3_case(id).unwrap();
    assert_eq!(values.len(),27648);
    for mode in ["pass","byte","truncated","oversize","wrong_count","tail","nonzero"] {
        let mut command=Command::new("/usr/bin/python3");
        command.args(["-I","-B",concat!(env!("CARGO_MANIFEST_DIR"),"/tests/fixtures/stage3-wire-mock.py"),mode]);
        let clock=Clock(Instant::now());let mut p=Policy::e28_host();
        p.total_ms=3000;p.case_ms=2000;p.sample_ms=5000;
        p.binding.session_id="e28-gold-stage3-model-held-v1".to_owned();
        p.binding.fixture_id=id.to_owned();p.binding.output_sha256=digest;p.binding.launches=1;
        let mut worker=IpcWorker::new_stage3_fixture(command,clock.0+Duration::from_secs(3));
        let report=supervise(&p,&mut SyntheticProbe,&mut worker,&clock,true);
        if mode=="pass" {
            assert_eq!(report.status,Status::CandidateNumericalPassNotQualified);
            assert_eq!(worker.verified_values(),Some(values));
        }else{
            assert_ne!(report.status,Status::CandidateNumericalPassNotQualified,"{mode}");
            assert!(worker.verified_values().is_none(),"{mode}");
        }
        assert!(!report.production_ready&&!report.automatic_retry_allowed);
    }
}
