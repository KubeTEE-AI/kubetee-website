//! Registry revision 7 (kubetee-website captures/registry-v7)
//! against the verifier library on `main`.
//!
//! Copy into kubetee-attestation-verifier/tests/ and run:
//!   V7_REGISTRY=... V6_REGISTRY=... V7_PUBKEY=<b64url x> V6_PUBKEY=<b64url x> \
//!   V7_CASES=<cases.json> V7_BASE=<captures/registry-v7, absolute> cargo test --test registry_v7 -- --nocapture
//!
//! cases.json: [{"name", "envelope", "verification", "mrconfigid", "expect"}]
//! with paths relative to V7_BASE (kept captures are `../registry-v5/...` and `../registry-v6/...`).
//! `mrconfigid` (optional) replaces the observed MRCONFIGID:
//! the registers of another backend's quote with another InitData digest.
//! `expect` is the record id that must match, or "no-match".

use kubetee_attestation_verifier as kv;
use serde_json::{Value, json};

fn load(path: &str) -> Value {
    serde_json::from_str(&std::fs::read_to_string(path).expect(path)).expect(path)
}

fn load_case(path: &str) -> Value {
    let base = std::env::var("V7_BASE").expect("V7_BASE");
    load(&format!("{base}/{path}"))
}

#[test]
fn registry_v7_candidate() {
    let Ok(v7_path) = std::env::var("V7_REGISTRY") else {
        eprintln!("V7_REGISTRY not set: skipped");
        return;
    };
    let v7 = load(&v7_path);
    let v6 = load(&std::env::var("V6_REGISTRY").unwrap());
    let v7_key = std::env::var("V7_PUBKEY").unwrap();
    let v6_key = std::env::var("V6_PUBKEY").unwrap();
    let cases = load(&std::env::var("V7_CASES").unwrap());
    let now = kv::registry::now_iso_utc();
    let mut report = Vec::new();
    let mut failures = 0;

    report.push(format!("v6 signature (production key): {:?}", kv::verify_registry_signature(&v6, &v6_key)));
    report.push(format!("v7 signature (test key): {:?}", kv::verify_registry_signature(&v7, &v7_key)));
    let wrong = kv::verify_registry_signature(&v7, &v6_key).is_ok();
    report.push(format!("v7 signature with the production key accepted (expected false): {wrong}"));
    failures += usize::from(wrong);
    for floor in [None, Some(2u64), Some(6), Some(7), Some(8)] {
        report.push(format!("history [v6, v7] floor {floor:?}: {:?}", kv::verify_history(&[&v6, &v7], floor).map(|r| r.0)));
    }
    let records = kv::registry_records(&v7).expect("v7 records parse");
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
    if let Ok(out) = std::env::var("V7_REPORT") {
        std::fs::write(out, text + "\n").unwrap();
    }
    assert_eq!(failures, 0, "unexpected results above");
}
