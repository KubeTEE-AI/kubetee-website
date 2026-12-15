//! Registry revision 5 (kubetee-website captures/registry-v5)
//! against the verifier library on `main`.
//!
//! Copy into kubetee-attestation-verifier/tests/ and run:
//!   V5_REGISTRY=... V4_REGISTRY=... V5_PUBKEY=<b64url x> V4_PUBKEY=<b64url x> \
//!   V5_CASES=<cases.json> V5_BASE=<captures/registry-v5, absolute> cargo test --test registry_v5 -- --nocapture
//!
//! cases.json: [{"name", "envelope", "verification", "mrconfigid", "expect"}]
//! with paths relative to V5_BASE. `mrconfigid` (optional) replaces the observed MRCONFIGID:
//! the registers of another backend's quote with another InitData digest.
//! `expect` is the record id that must match, or "no-match".

use kubetee_attestation_verifier as kv;
use serde_json::{Value, json};

fn load(path: &str) -> Value {
    serde_json::from_str(&std::fs::read_to_string(path).expect(path)).expect(path)
}

fn load_case(path: &str) -> Value {
    let base = std::env::var("V5_BASE").expect("V5_BASE");
    load(&format!("{base}/{path}"))
}

#[test]
fn registry_v5_candidate() {
    let Ok(v5_path) = std::env::var("V5_REGISTRY") else {
        eprintln!("V5_REGISTRY not set: skipped");
        return;
    };
    let v5 = load(&v5_path);
    let v4 = load(&std::env::var("V4_REGISTRY").unwrap());
    let v5_key = std::env::var("V5_PUBKEY").unwrap();
    let v4_key = std::env::var("V4_PUBKEY").unwrap();
    let cases = load(&std::env::var("V5_CASES").unwrap());
    let now = kv::registry::now_iso_utc();
    let mut report = Vec::new();
    let mut failures = 0;

    report.push(format!("v4 signature (production key): {:?}", kv::verify_registry_signature(&v4, &v4_key)));
    report.push(format!("v5 signature (test key): {:?}", kv::verify_registry_signature(&v5, &v5_key)));
    let wrong = kv::verify_registry_signature(&v5, &v4_key).is_ok();
    report.push(format!("v5 signature with the production key accepted (expected false): {wrong}"));
    failures += usize::from(wrong);
    for floor in [None, Some(2u64), Some(4), Some(5), Some(6)] {
        report.push(format!("history [v4, v5] floor {floor:?}: {:?}", kv::verify_history(&[&v4, &v5], floor).map(|r| r.0)));
    }
    let records = kv::registry_records(&v5).expect("v5 records parse");
    for case in cases.as_array().unwrap() {
        let name = case["name"].as_str().unwrap();
        let envelope = load_case(case["envelope"].as_str().unwrap());
        let r = &load_case(case["verification"].as_str().unwrap())["registers"];
        let cfg = case["mrconfigid"].as_str().unwrap_or_else(|| r["mrconfigid"].as_str().unwrap());
        let node = json!({
            "quote": envelope["quote"],
            "claims": {"quote": {"body": {
                "mr_td": r["mrtd"], "rt_mr0": r["rtmr0"], "rt_mr1": r["rtmr1"],
                "rt_mr2": r["rtmr2"], "rt_mr3": r["rtmr3"], "mr_config_id": cfg,
            }}},
        });
        let expect = case["expect"].as_str().unwrap();
        let line = match kv::match_any_active_record_with_identity(&kv::tdx_regs(&node), &records, &now) {
            Ok(record) => {
                let identity = kv::match_tdx_machine_identity(record, &node, None);
                let ok = record.id == expect && matches!(identity, Ok(kv::TdxIdentityMatch::Unpinned));
                failures += usize::from(!ok);
                format!("{} [{name}] registry-match {} identity {identity:?}", if ok { "OK  " } else { "BAD " }, record.id)
            }
            Err(e) => {
                let ok = expect == "no-match";
                failures += usize::from(!ok);
                format!("{} [{name}] {e}", if ok { "OK  " } else { "BAD " })
            }
        };
        report.push(line);
    }
    let text = report.join("\n");
    println!("{text}");
    if let Ok(out) = std::env::var("V5_REPORT") {
        std::fs::write(out, text + "\n").unwrap();
    }
    assert_eq!(failures, 0, "unexpected results above");
}
