//! Registry revision for the new backend InitData (kubetee-website captures/registry-g2)
//! against the verifier library on `main`.
//!
//! Copy into kubetee-attestation-verifier/tests/ and run:
//!   G2_REGISTRY=... V3_REGISTRY=... G2_PUBKEY=<b64url x> V3_PUBKEY=<b64url x> \
//!   G2_CASES=<cases.json> cargo test --test registry_g2 -- --nocapture
//!
//! cases.json: [{"name", "envelope", "verification", "mrconfigid", "expect"}]
//! with absolute paths. `mrconfigid` (optional) replaces the observed MRCONFIGID:
//! the registers of a backend after its restart, which no quote shows yet.
//! `expect` is the record id that must match, or "no-match".

use kubetee_attestation_verifier as kv;
use serde_json::{Value, json};

fn load(path: &str) -> Value {
    serde_json::from_str(&std::fs::read_to_string(path).expect(path)).expect(path)
}

#[test]
fn registry_g2_candidate() {
    let Ok(g2_path) = std::env::var("G2_REGISTRY") else {
        eprintln!("G2_REGISTRY not set: skipped");
        return;
    };
    let g2 = load(&g2_path);
    let v3 = load(&std::env::var("V3_REGISTRY").unwrap());
    let g2_key = std::env::var("G2_PUBKEY").unwrap();
    let v3_key = std::env::var("V3_PUBKEY").unwrap();
    let cases = load(&std::env::var("G2_CASES").unwrap());
    let now = kv::registry::now_iso_utc();
    let mut report = Vec::new();
    let mut failures = 0;

    report.push(format!("v3 signature (production key): {:?}", kv::verify_registry_signature(&v3, &v3_key)));
    report.push(format!("g2 signature (test key): {:?}", kv::verify_registry_signature(&g2, &g2_key)));
    let wrong = kv::verify_registry_signature(&g2, &v3_key).is_ok();
    report.push(format!("g2 signature with the production key accepted (expected false): {wrong}"));
    failures += usize::from(wrong);
    for floor in [None, Some(2u64), Some(3), Some(4), Some(5)] {
        report.push(format!("history [v3, g2] floor {floor:?}: {:?}", kv::verify_history(&[&v3, &g2], floor).map(|r| r.0)));
    }
    let records = kv::registry_records(&g2).expect("g2 records parse");
    for case in cases.as_array().unwrap() {
        let name = case["name"].as_str().unwrap();
        let envelope = load(case["envelope"].as_str().unwrap());
        let r = &load(case["verification"].as_str().unwrap())["registers"];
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
    if let Ok(out) = std::env::var("G2_REPORT") {
        std::fs::write(out, text + "\n").unwrap();
    }
    assert_eq!(failures, 0, "unexpected results above");
}
