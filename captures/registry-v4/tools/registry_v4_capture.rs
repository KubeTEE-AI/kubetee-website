//! Registry v4 candidate against real captures (kubetee-website captures/registry-v4).
//!
//! Copy into kubetee-attestation-verifier/tests/ and run:
//!   V4_REGISTRY=... V3_REGISTRY=... V4_PUBKEY=<b64url x> V3_PUBKEY=<b64url x> \
//!   V4_CAPTURES=<captures.json> cargo test --test registry_v4_capture -- --nocapture
//!
//! captures.json: [{"name", "envelope", "verification"}] with absolute paths.
//! `verification` is verify_tdx_capture.py output: the Intel PCK/DCAP result
//! that the library's `VerifiedTdxCollateral` boundary expects from a caller.
//! The library steps run in the order `verify()` runs them for a TDX relay.

use kubetee_attestation_verifier as kv;
use serde_json::{Value, json};

fn load(path: &str) -> Value {
    serde_json::from_str(&std::fs::read_to_string(path).expect(path)).expect(path)
}

fn tdx_node(envelope: &Value, verification: &Value) -> Value {
    let r = &verification["registers"];
    json!({
        "quote": envelope["quote"],
        "claims": {"quote": {"body": {
            "mr_td": r["mrtd"], "rt_mr0": r["rtmr0"], "rt_mr1": r["rtmr1"],
            "rt_mr2": r["rtmr2"], "rt_mr3": r["rtmr3"], "mr_config_id": r["mrconfigid"],
        }}},
    })
}

fn collateral(verification: &Value) -> Result<kv::VerifiedTdxCollateral, kv::RegistryError> {
    let pck = &verification["pck"];
    let ca = match pck["ca"].as_str() {
        Some("platform-ca") => kv::TdxPckCa::PlatformCa,
        _ => kv::TdxPckCa::ProcessorCa,
    };
    kv::VerifiedTdxCollateral::from_verified_intel_pck(
        ca,
        pck["platform_instance_id"].as_str(),
        verification["quote_sha256"].as_str().unwrap_or(""),
        kv::TdxCollateralVerifier::IntelDcap,
    )
}

fn identity_line(record: &kv::Record, node: &Value, verification: &Value) -> String {
    match collateral(verification) {
        Err(e) => format!("FAIL collateral: {e}"),
        Ok(c) => match kv::match_tdx_machine_identity(record, node, Some(&c)) {
            Ok(kv::TdxIdentityMatch::Pinned { platform_instance_id }) => {
                format!("PASS tdx-machine-identity {platform_instance_id}")
            }
            Ok(other) => format!("NOT-PASS tdx-machine-identity {other:?}"),
            Err(e) => format!("FAIL tdx-machine-identity {e}"),
        },
    }
}

#[test]
fn registry_v4_candidate_against_real_captures() {
    let Ok(v4_path) = std::env::var("V4_REGISTRY") else {
        eprintln!("V4_REGISTRY not set: skipped");
        return;
    };
    let v4 = load(&v4_path);
    let v3 = load(&std::env::var("V3_REGISTRY").unwrap());
    let v4_key = std::env::var("V4_PUBKEY").unwrap();
    let v3_key = std::env::var("V3_PUBKEY").unwrap();
    let captures = load(&std::env::var("V4_CAPTURES").unwrap());
    let now = kv::registry::now_iso_utc();
    let mut report = Vec::new();

    report.push(format!("v3 signature (production key): {:?}", kv::verify_registry_signature(&v3, &v3_key)));
    report.push(format!("v4 signature (test key): {:?}", kv::verify_registry_signature(&v4, &v4_key)));
    report.push(format!("v4 signature (production key, expected Err): {:?}", kv::verify_registry_signature(&v4, &v3_key).is_ok()));
    for floor in [None, Some(2u64), Some(3), Some(4), Some(5)] {
        report.push(format!("history [v3, v4] floor {floor:?}: {:?}", kv::verify_history(&[&v3, &v4], floor).map(|r| r.0)));
        report.push(format!("history [v4] floor {floor:?}: {:?}", kv::verify_history(&[&v4], floor).map(|r| r.0)));
        report.push(format!("history [v3] floor {floor:?}: {:?}", kv::verify_history(&[&v3], floor).map(|r| r.0)));
    }
    let v4_records = kv::registry_records(&v4).expect("v4 records parse");
    let v3_records = kv::registry_records(&v3).expect("v3 records parse");
    let items = captures.as_array().unwrap();
    for item in items {
        let name = item["name"].as_str().unwrap();
        let envelope = load(item["envelope"].as_str().unwrap());
        let verification = load(item["verification"].as_str().unwrap());
        let node = tdx_node(&envelope, &verification);
        let regs = kv::tdx_regs(&node);
        match kv::match_any_active_record_with_identity(&regs, &v4_records, &now) {
            Ok(record) => {
                report.push(format!("[{name}] v4 registry-match PASS {}", record.id));
                report.push(format!("[{name}] v4 {}", identity_line(record, &node, &verification)));
                // Negative: this record with every OTHER capture's verified collateral.
                for other in items.iter().filter(|o| o["name"] != item["name"]) {
                    let other_v = load(other["verification"].as_str().unwrap());
                    report.push(format!(
                        "[{name}] v4 record + {} collateral (expected FAIL): {}",
                        other["name"].as_str().unwrap(),
                        identity_line(record, &node, &other_v)
                    ));
                }
            }
            Err(e) => report.push(format!("[{name}] v4 registry-match FAIL {e}")),
        }
        match kv::match_any_active_record_with_identity(&regs, &v3_records, &now) {
            Ok(record) => report.push(format!(
                "[{name}] v3 registry-match PASS {} -> {}",
                record.id,
                identity_line(record, &node, &verification)
            )),
            Err(e) => report.push(format!("[{name}] v3 registry-match FAIL {e}")),
        }
    }
    if let Ok(extra) = std::env::var("V4_OTHER_QUOTE_CAPTURES") {
        // A second, later quote from the same node: same registers and PIID,
        // different quote bytes. Shows the capture.quote_sha256 pin.
        for item in load(&extra).as_array().unwrap() {
            let name = item["name"].as_str().unwrap();
            let envelope = load(item["envelope"].as_str().unwrap());
            let verification = load(item["verification"].as_str().unwrap());
            let node = tdx_node(&envelope, &verification);
            match kv::match_any_active_record_with_identity(&kv::tdx_regs(&node), &v4_records, &now) {
                Ok(record) => report.push(format!(
                    "[{name}] second quote, same node: registry-match PASS {} -> {}",
                    record.id,
                    identity_line(record, &node, &verification)
                )),
                Err(e) => report.push(format!("[{name}] second quote: registry-match FAIL {e}")),
            }
        }
    }
    let text = report.join("\n");
    println!("{text}");
    if let Ok(out) = std::env::var("V4_REPORT") {
        std::fs::write(out, text + "\n").unwrap();
    }
}
