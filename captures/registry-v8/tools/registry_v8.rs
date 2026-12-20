//! Registry revision 8 (kubetee-website captures/registry-v8)
//! against the verifier library on `main`.
//!
//! Copy into kubetee-attestation-verifier/tests/ and run:
//!   V8_REGISTRY=... V7_REGISTRY=... V8_PUBKEY=<b64url x> V7_PUBKEY=<b64url x> \
//!   V8_CASES=<cases.json> V8_BASE=<captures/registry-v8, absolute> cargo test --test registry_v8 -- --nocapture
//!
//! cases.json: [{"name", "envelope", "verification", "mrconfigid", "expect"}]
//! with paths relative to V8_BASE (kept captures are `../registry-v5/...`, `../registry-v6/...`,
//! `../registry-v7/...` and `results/kimi-40-check/...`).
//! `mrconfigid` (optional) replaces the observed MRCONFIGID:
//! the registers of another backend's quote with another InitData digest.
//! `expect` is the record id that must match, or "no-match".

use kubetee_attestation_verifier as kv;
use serde_json::{Value, json};

fn load(path: &str) -> Value {
    serde_json::from_str(&std::fs::read_to_string(path).expect(path)).expect(path)
}

fn load_case(path: &str) -> Value {
    let base = std::env::var("V8_BASE").expect("V8_BASE");
    load(&format!("{base}/{path}"))
}

#[test]
fn registry_v8_candidate() {
    let Ok(v8_path) = std::env::var("V8_REGISTRY") else {
        eprintln!("V8_REGISTRY not set: skipped");
        return;
    };
    let v8 = load(&v8_path);
    let v7 = load(&std::env::var("V7_REGISTRY").unwrap());
    let v8_key = std::env::var("V8_PUBKEY").unwrap();
    let v7_key = std::env::var("V7_PUBKEY").unwrap();
    let cases = load(&std::env::var("V8_CASES").unwrap());
    let now = kv::registry::now_iso_utc();
    let mut report = Vec::new();
    let mut failures = 0;

    report.push(format!("v7 signature (production key): {:?}", kv::verify_registry_signature(&v7, &v7_key)));
    report.push(format!("v8 signature (test key): {:?}", kv::verify_registry_signature(&v8, &v8_key)));
    let wrong = kv::verify_registry_signature(&v8, &v7_key).is_ok();
    report.push(format!("v8 signature with the production key accepted (expected false): {wrong}"));
    failures += usize::from(wrong);
    for floor in [None, Some(2u64), Some(7), Some(8), Some(9)] {
        report.push(format!("history [v7, v8] floor {floor:?}: {:?}", kv::verify_history(&[&v7, &v8], floor).map(|r| r.0)));
    }
    let records = kv::registry_records(&v8).expect("v8 records parse");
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
    if let Ok(out) = std::env::var("V8_REPORT") {
        std::fs::write(out, text + "\n").unwrap();
    }
    assert_eq!(failures, 0, "unexpected results above");
}
