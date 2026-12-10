package com.hackshield.vericlaim.orchestration;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ArrayNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import com.hackshield.vericlaim.ai.AiServiceClient;
import com.hackshield.vericlaim.ai.AiServiceClient.AiServiceException;
import com.hackshield.vericlaim.domain.Attachment;
import com.hackshield.vericlaim.domain.ClaimSubmission;
import com.hackshield.vericlaim.domain.ClauseFinding;
import com.hackshield.vericlaim.domain.Policy;
import com.hackshield.vericlaim.domain.SourceType;
import com.hackshield.vericlaim.domain.TraceStep;
import com.hackshield.vericlaim.intake.ClaimIntakeValidator;
import com.hackshield.vericlaim.intake.IntakeReport;
import com.hackshield.vericlaim.facts.ClaimFacts;
import java.math.BigDecimal;
import java.nio.charset.StandardCharsets;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.Set;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Component;

/**
 * Second opinion from the team's Python AI service on every claim, when it is configured.
 *
 * <p>The flow is the one {@code ai-service/JAVA_HANDOFF.md} describes: the claim goes to
 * {@code /extract/form}, each document to {@code /extract/document}, each image to
 * {@code /extract/image}; their evidence plus an authoritative {@code policy_facts} record built from
 * VeriClaim's own policy repository then goes to {@code /analyze/contract}. The answers are compared
 * with what the Java pipeline extracted and concluded, and the agreements and disagreements are
 * written into the claim's trace.
 *
 * <p>It never changes a decision. The handoff is explicit that the service does not decide cover or
 * fraud, and a second extractor's disagreement is a reason for a person to look, which the trace
 * shows, not a vote. Images are the exception only in that the service is already the primary image
 * analyzer ({@code VisionServiceDamageAnalyzer}); the same answer is reused here from the client's
 * cache, so the model is not asked twice.
 */
@Component
public class AiServiceCrossCheck {

    private static final Logger log = LoggerFactory.getLogger(AiServiceCrossCheck.class);
    /** The only contract the service indexes; it is the starter kit's synthetic wording. */
    static final String CONTRACT_ID = "auto-policy-synthetic";
    /** Products the service binds to that contract (ai-service/app/rag/reasoner.py). */
    private static final Set<String> CONTRACT_PRODUCTS = Set.of("auto-premium", "auto-standard", "auto-basic");
    /** Same id as VisionServiceDamageAnalyzer, so its cached answer is reused. */
    private static final String IMAGE_CLAIM_ID = "vericlaim-image";

    private final AiServiceClient client;
    private final ObjectMapper objectMapper;

    public AiServiceCrossCheck(AiServiceClient client, ObjectMapper objectMapper) {
        this.client = client;
        this.objectMapper = objectMapper;
    }

    public boolean enabled() {
        return client.isAvailable();
    }

    /** Runs the comparison; null when the service is not configured, so the trace is unchanged. */
    public TraceStep run(ClaimSubmission claim, Path claimRoot, IntakeReport intake, Policy policy,
                         ClaimFacts facts, List<ClauseFinding> findings) {
        if (!enabled()) {
            return null;
        }
        long started = System.nanoTime();
        Report report = new Report();
        String claimId = claim.claimId();
        if (!AiServiceClient.isValidIdentifier(claimId)) {
            return step(started, TraceStep.SKIPPED,
                    "Service d'IA non consulte : identifiant de dossier hors de son format.", report);
        }

        ArrayNode evidences = objectMapper.createArrayNode();
        Set<String> seen = new LinkedHashSet<>();

        // 1. Declaration form.
        try {
            JsonNode form = client.extractForm(claimId, formOf(claim));
            collect(form, evidences, seen, report, "formulaire");
            compareForm(form, facts, report);
        } catch (AiServiceException e) {
            report.unavailable.add("formulaire : " + e.getMessage());
        }

        // 2. Documents and 3. images, as the intake resolved them.
        int index = 0;
        for (Attachment attachment : intake.resolvedAttachments()) {
            index++;
            Path file = ClaimIntakeValidator.resolve(claimRoot, attachment.path());
            if (file == null) {
                continue;
            }
            String attachmentId = AiServiceClient.identifier(attachment.fileName());
            try {
                if (attachment.inferredModality() == SourceType.PDF) {
                    JsonNode document = client.extractDocument(claimId, attachmentId, "repair_estimate", file);
                    collect(document, evidences, seen, report, "document " + attachment.fileName());
                    compareDocument(document, facts, report);
                } else if (attachment.inferredModality() == SourceType.IMAGE) {
                    JsonNode image = client.extractImage(IMAGE_CLAIM_ID, attachmentId, file);
                    collect(image, evidences, seen, report, "image " + attachment.fileName());
                    noteImage(image, report);
                }
            } catch (AiServiceException e) {
                report.unavailable.add(attachment.fileName() + " : " + e.getMessage());
            }
        }

        // 4. Contract conditions, on the evidence the service itself produced plus the policy record.
        if (policy != null && CONTRACT_PRODUCTS.contains(policy.product())) {
            evidences.add(policyFacts(policy));
            ObjectNode store = objectMapper.createObjectNode();
            store.put("claim_id", claimId);
            store.put("domain", claim.effectiveDomain() == null ? "auto" : claim.effectiveDomain());
            store.set("evidences", evidences);
            ObjectNode fraud = store.putObject("fraud");
            fraud.put("score", 0);
            fraud.putArray("signals");
            ObjectNode consistency = store.putObject("consistency");
            consistency.put("status", "ambiguous");
            consistency.putArray("issues").add("Audit pending");
            try {
                compareClauses(client.analyzeContract(claimId, CONTRACT_ID, store), findings, facts, report);
            } catch (AiServiceException e) {
                report.unavailable.add("contrat : " + e.getMessage());
            }
        } else {
            report.notes.add("clauses non comparees (aucun contrat rattache au produit)");
        }

        String status = !report.disagreements.isEmpty() || !report.unavailable.isEmpty()
                ? TraceStep.DEGRADED : TraceStep.OK;
        return step(started, status, report.summary(), report);
    }

    // ---- requests -----------------------------------------------------------------------------

    /** The declaration as the service reads it. No server paths are sent: attachments are left out. */
    static Map<String, Object> formOf(ClaimSubmission claim) {
        Map<String, Object> form = new LinkedHashMap<>();
        form.put("claim_id", claim.claimId());
        String policyId = claim.effectivePolicyId();
        if (policyId != null && !policyId.isBlank()) {
            form.put("policy_id", policyId);
        }
        Map<String, Object> incident = new LinkedHashMap<>();
        if (claim.incident() != null) {
            if (claim.incident().date() != null) {
                incident.put("date", claim.incident().date().toString());
            }
            if (claim.incident().type() != null && !claim.incident().type().isBlank()) {
                incident.put("type", claim.incident().type());
            }
            if (claim.incident().description() != null) {
                incident.put("description", claim.incident().description());
            }
        }
        form.put("incident", incident);
        if (claim.declaredAmountEur() != null) {
            form.put("estimated_amount_eur", claim.declaredAmountEur());
        }
        if (claim.reportedBy() != null) {
            form.put("reported_by", claim.reportedBy());
        }
        return form;
    }

    private ObjectNode policyFacts(Policy policy) {
        ObjectNode evidence = objectMapper.createObjectNode();
        String digest = sha256("policy|" + policy.policyId()).substring(0, 32);
        evidence.put("evidence_id", "ev-" + digest);
        evidence.put("source_type", "contract");
        evidence.put("source_ref", "policies.json#" + policy.policyId());
        evidence.put("claim", "Authoritative policy record from the VeriClaim policy repository.");
        evidence.put("confidence", 1.0);
        ObjectNode attributes = evidence.putObject("attributes");
        attributes.put("evidence_type", "policy_facts");
        attributes.put("authoritative", true);
        attributes.put("policy_id", policy.policyId());
        attributes.put("contract_id", CONTRACT_ID);
        attributes.put("product", policy.product());
        if (policy.effectiveFrom() != null) {
            attributes.put("effective_from", policy.effectiveFrom().toString());
        }
        if (policy.effectiveTo() != null) {
            attributes.put("effective_to", policy.effectiveTo().toString());
        }
        ArrayNode coverage = attributes.putArray("coverage");
        policy.coverage().forEach(coverage::add);
        attributes.put("deductible_eur", policy.deductibleEur());
        return evidence;
    }

    private static void collect(JsonNode answer, ArrayNode evidences, Set<String> seen, Report report,
                                String what) {
        report.calls++;
        for (JsonNode evidence : answer.path("evidences")) {
            // The handoff asks for upserts: the same id twice is the same evidence.
            if (seen.add(evidence.path("evidence_id").asText())) {
                evidences.add(evidence);
            }
        }
        List<String> codes = new ArrayList<>();
        answer.path("errors").forEach(error -> codes.add(error.path("code").asText()));
        if (!codes.isEmpty()) {
            report.notes.add(what + " : " + answer.path("status").asText() + " (" + String.join(", ", codes) + ")");
        }
    }

    // ---- comparisons --------------------------------------------------------------------------

    private static void compareForm(JsonNode form, ClaimFacts facts, Report report) {
        JsonNode incident = attributesOfType(form, "incident");
        if (incident != null) {
            report.compare("formulaire/date", text(incident, "incident_date"), valueOf(facts.incidentDate()));
            if (!incident.path("inferred").asBoolean(false)
                    && !"unknown".equals(text(incident, "incident_type"))) {
                report.compare("formulaire/type", text(incident, "incident_type"), valueOf(facts.incidentType()));
            }
        }
        JsonNode amount = attributesOfType(form, "declared_amount");
        if (amount != null) {
            report.compareAmount("formulaire/montant", amount.path("declared_amount_eur"),
                    facts.declaredAmountEur().value());
        }
    }

    private static void compareDocument(JsonNode document, ClaimFacts facts, Report report) {
        JsonNode amount = attributesOfType(document, "repair_amount");
        if (amount != null) {
            report.compareAmount("document/montant", amount.path("repair_amount_eur"),
                    facts.documentedAmountEur().value());
        } else if (facts.documentedAmountEur().value() != null) {
            report.disagreements.add("document/montant : non trouve par le service, "
                    + facts.documentedAmountEur().value() + " EUR pour VeriClaim");
        }
        for (JsonNode evidence : document.path("evidences")) {
            JsonNode attributes = evidence.path("attributes");
            if ("document_metadata".equals(attributes.path("evidence_type").asText())
                    && attributes.hasNonNull("document_date")) {
                report.compare("document/date", text(attributes, "document_date"), valueOf(facts.documentDate()));
            }
        }
    }

    private static void noteImage(JsonNode image, Report report) {
        JsonNode damage = attributesOfType(image, "vehicle_damage");
        if (damage == null) {
            report.imageAbstentions++;
        } else {
            report.imageObservations++;
        }
    }

    /**
     * Compares the service's clause assessments with VeriClaim's, clause by clause, in each clause's
     * own terms (the two vocabularies differ, so nothing is compared literally):
     * <ul>
     *   <li>C-01: the cover conditions, i.e. guarantee present, policy in force on the incident date and
     *       a collision. VeriClaim's "applicable" cannot be used here: C-01 is also the clause a refusal
     *       for an out-of-period incident rests on.</li>
     *   <li>C-02: whether the mechanical-failure exclusion applies.</li>
     *   <li>C-03: whether the evidence requirement is met (VeriClaim applies C-03 when it is not).</li>
     * </ul>
     * Assessments the service leaves "unknown" are conditions it hands to Java by design (C-01's
     * damage consistency, C-04, C-05); they are listed as left to VeriClaim, not as disagreements.
     */
    private static void compareClauses(JsonNode answer, List<ClauseFinding> findings, ClaimFacts facts,
                                       Report report) {
        Map<String, Boolean> java = new LinkedHashMap<>();
        findings.forEach(f -> java.put(f.clauseId(), f.applicable()));
        for (JsonNode evidence : answer.path("evidences")) {
            JsonNode attributes = evidence.path("attributes");
            if (!"clause_assessment".equals(attributes.path("evidence_type").asText())) {
                continue;
            }
            String clause = attributes.path("clause_id").asText();
            Boolean service = serviceVerdict(clause, attributes.path("assessment").asText("unknown"));
            Boolean vericlaim = switch (clause) {
                case "C-01" -> coverConditionsMet(facts);
                case "C-02" -> java.get("C-02");
                case "C-03" -> java.containsKey("C-03") ? !java.get("C-03") : null;
                default -> null;
            };
            if (service == null || vericlaim == null) {
                report.pendingClauses.add(clause);
                continue;
            }
            report.compare("clause " + clause, verdictLabel(clause, service), verdictLabel(clause, vericlaim));
        }
    }

    /**
     * The service's definite verdict in the clause's own terms: C-01 conditions met, C-02 exclusion
     * applies, C-03 evidence sufficient. Null when the service leaves it open.
     */
    static Boolean serviceVerdict(String clause, String assessment) {
        return switch (clause) {
            case "C-01", "C-03" -> switch (assessment) {
                case "satisfied" -> true;
                case "not_satisfied" -> false;
                default -> null;
            };
            case "C-02" -> switch (assessment) {
                case "satisfied", "applicable" -> true;
                case "not_satisfied", "not_applicable" -> false;
                default -> null;
            };
            default -> null;
        };
    }

    /** VeriClaim's C-01 conditions, from the same facts its contract reasoning uses; null if unknown. */
    static Boolean coverConditionsMet(ClaimFacts facts) {
        Boolean guarantee = facts.guaranteePresent().value();
        Boolean active = facts.policyActive().value();
        String type = facts.incidentType().value();
        if (Boolean.FALSE.equals(guarantee) || Boolean.FALSE.equals(active)
                || (type != null && !"collision".equals(type))) {
            return false;
        }
        if (guarantee == null || active == null || type == null) {
            return null;
        }
        return true;
    }

    private static String verdictLabel(String clause, boolean verdict) {
        return switch (clause) {
            case "C-01" -> verdict ? "conditions de garantie remplies" : "conditions de garantie non remplies";
            case "C-02" -> verdict ? "exclusion applicable" : "exclusion non applicable";
            case "C-03" -> verdict ? "preuves suffisantes" : "preuves insuffisantes";
            default -> String.valueOf(verdict);
        };
    }

    // ---- helpers ------------------------------------------------------------------------------

    private static JsonNode attributesOfType(JsonNode answer, String type) {
        for (JsonNode evidence : answer.path("evidences")) {
            if (type.equals(evidence.path("attributes").path("evidence_type").asText())) {
                return evidence.path("attributes");
            }
        }
        return null;
    }

    private static String text(JsonNode node, String field) {
        JsonNode value = node.path(field);
        return value.isNull() || value.isMissingNode() ? null : value.asText();
    }

    private static String valueOf(ClaimFacts.Fact<?> fact) {
        return fact == null || fact.value() == null ? null : fact.value().toString();
    }

    private TraceStep step(long started, String status, String detail, Report report) {
        long durationMs = (System.nanoTime() - started) / 1_000_000;
        if (!report.disagreements.isEmpty()) {
            log.info("AI service disagrees on {}: {}", detail, report.disagreements);
        }
        return new TraceStep("ai-service-crosscheck", status, durationMs, 1, detail, List.of());
    }

    private static String sha256(String text) {
        try {
            byte[] digest = java.security.MessageDigest.getInstance("SHA-256")
                    .digest(text.getBytes(StandardCharsets.UTF_8));
            return java.util.HexFormat.of().formatHex(digest);
        } catch (java.security.NoSuchAlgorithmException e) {
            throw new IllegalStateException(e);
        }
    }

    /** What the comparison found, rendered as one line of the trace. */
    static final class Report {
        int calls;
        int agreements;
        int imageObservations;
        int imageAbstentions;
        final List<String> disagreements = new ArrayList<>();
        final List<String> unavailable = new ArrayList<>();
        final List<String> notes = new ArrayList<>();
        final Set<String> pendingClauses = new LinkedHashSet<>();

        void compare(String what, String service, String vericlaim) {
            if (service == null && vericlaim == null) {
                return;
            }
            if (Objects.equals(service, vericlaim)) {
                agreements++;
            } else {
                disagreements.add(what + " : service " + service + ", VeriClaim " + vericlaim);
            }
        }

        void compareAmount(String what, JsonNode service, Integer vericlaim) {
            if (!service.isNumber()) {
                compare(what, null, vericlaim == null ? null : vericlaim.toString());
                return;
            }
            if (vericlaim != null && service.decimalValue().compareTo(BigDecimal.valueOf(vericlaim)) == 0) {
                agreements++;
            } else {
                disagreements.add(what + " : service " + service.decimalValue().stripTrailingZeros().toPlainString()
                        + " EUR, VeriClaim " + (vericlaim == null ? "aucun" : vericlaim + " EUR"));
            }
        }

        String summary() {
            StringBuilder out = new StringBuilder("Second avis du service d'IA (n'influe pas sur la decision) : ");
            out.append(agreements).append(" point(s) concordant(s), ")
                    .append(disagreements.size()).append(" desaccord(s)");
            if (imageObservations + imageAbstentions > 0) {
                out.append(" ; images : ").append(imageObservations).append(" observation(s), ")
                        .append(imageAbstentions).append(" sans avis");
            }
            if (!pendingClauses.isEmpty()) {
                out.append(" ; clauses laissees a VeriClaim : ").append(String.join(", ", pendingClauses));
            }
            if (!disagreements.isEmpty()) {
                out.append(" | Desaccords : ").append(String.join(" ; ", disagreements));
            }
            if (!unavailable.isEmpty()) {
                out.append(" | Indisponible : ").append(String.join(" ; ", unavailable));
            }
            if (!notes.isEmpty()) {
                out.append(" | Notes : ").append(String.join(" ; ", notes));
            }
            return out.toString();
        }
    }
}
