# Python evidence attributes (additive contract)

All output evidence has `evidence_id`, `source_type`, `source_ref`, `claim`, `confidence`, and
`attributes`. The official `evidence-store.schema.json` is unchanged. Every Python-created attributes
object contains `evidence_type` and `provenance`; typed Pydantic models govern the following fields.
Unknown facts are null or explicitly `unknown`. Amounts are JSON numbers, dates ISO YYYY-MM-DD.

| evidence_type | Fields | Interpretation |
| --- | --- | --- |
| `incident` | `incident_date`, `incident_type`, `description`, `original_declaration`, `inferred=false` | Accurate extraction of the declaration, not independent verification |
| `declared_amount` | `declared_amount_eur` | Nonnegative declared EUR amount |
| `policy_reference` | `policy_id`, `authoritative=false` | Java must perform policy lookup |
| `vehicle_identity` | nullable `vehicle_model`, `vin`, `registration`, `quote` | Explicitly present form/document identifiers |
| `repair_amount` | nullable `repair_amount_eur`, `amount`, `currency`, `original_format`, `quote` | Verbatim supported total; non-EUR has no EUR conversion |
| `repair_details` | `damaged_parts`, `repair_operations`, `quote`, `original_format` | Document-mentioned parts/operations, not visual verification |
| `document_metadata` | `document_type`, `original_format`, `sha256`, nullable `estimate_reference`, `document_date`, `garage`, `quote` | Separate located metadata observations; type is client supplied |
| `image_metadata` | `sha256`, `perceptual_hash`, `hash_algorithm=phash-64`, `image_width`, `image_height`, `processed_width`, `processed_height`, `original_format`, `image_quality`, `blur_laplacian_variance` | Measured file/raster characteristics; not an authenticity/fraud result |
| `vehicle_damage` | nullable boolean `damage_detected`, `damage_side`, `damaged_parts`, `image_quality`, nullable boolean `is_synthetic_illustration`, `uncertainties`, `model_reported_confidence` | Independent visual model observation, only emitted after validated model output |
| `clause_assessment` | `clause_id`, `category`, `assessment`, `supporting_evidence_ids`, `conditions`, `quote`, `contract_id`, `contract_version`, `retrieval_method`, nullable `deductible_eur`, `requires_java_evaluation` | Conditions only; no final decision or payout |

Vision `damaged_parts` is a list of `{part, damage_type, severity}`. Document `damaged_parts` is a list
of part identifiers. Vocabulary is shared: `front_bumper`, `rear_bumper`, `front_left_fender`,
`front_right_fender`, `rear_left_fender`, `rear_right_fender`, `front_left_door`, `front_right_door`,
`rear_left_door`, `rear_right_door`, `left_headlight`, `right_headlight`, `hood`, `windshield`,
`rear_windshield`, `roof`, `trunk`, `wheel`, `mirror`, `unknown`.

Damage types: `dent`, `scratch`, `crack`, `broken`, `deformation`, `shattered`, `unknown`.
Severity: `minor`, `moderate`, `severe`, `unknown`. No fabricated boxes or damage-area ratios.
Sides: `left`, `right`, `front`, `rear`, `multiple`, `unknown` (vehicle orientation, not screen side).
Quality: `good`, `acceptable`, `poor`, `unknown`.

A condition has `name`, `status`, `evidence_ids`, `detail`. Both condition status and assessment use
`satisfied`, `not_satisfied`, `applicable`, `not_applicable`, `unknown`. Missing evidence is unknown,
not a negative coverage finding. A contract response can be partial simply because a later Java step
is required. Initial fraud zero is never treated as clearance.

Provenance includes extraction method, inference timestamp, confidence method and, where relevant,
source attachment ID, page/line, file hash, model/provider and contract version. Confidence is extraction
reliability; OCR/fallback/model scores are uncalibrated and are not statistical probabilities of truth.

Document agents use `source_type=pdf` even for TXT/scanned raster documents because the official enum
has no TXT/document category. Actual type remains in `original_format` (`txt`, `pdf`, `png`, `jpeg`).
Image source types include `jpeg`, `png`, `webp`, `svg` in metadata. Evidence references use logical
attachment IDs and 1-based extracted page/line locations; Java resolves them to its own files.

Java-origin `policy_facts` require `authoritative=true`, `policy_id`, `contract_id`, `product`,
`effective_from`, `effective_to`, `coverage` list and `deductible_eur`. Matching form policy reference
and contract/product binding are required before using these facts. Java-origin
`consistency_assessment` may provide `authoritative=true`, boolean `damage_consistent`, and
`supporting_evidence_ids`; every supplied citation must resolve in the request EvidenceStore.
The authoritative flag is a trust boundary for the internal Java client, not public user input.

See [Java handoff](../ai-service/JAVA_HANDOFF.md) for HTTP semantics and sequence diagram.
