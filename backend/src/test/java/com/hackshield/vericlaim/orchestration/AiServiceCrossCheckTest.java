package com.hackshield.vericlaim.orchestration;

import static org.assertj.core.api.Assertions.assertThat;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.hackshield.vericlaim.ai.AiServiceClient;
import com.hackshield.vericlaim.ai.AiServiceClientAccess;
import com.hackshield.vericlaim.domain.Attachment;
import com.hackshield.vericlaim.domain.ClaimSubmission;
import com.hackshield.vericlaim.domain.Incident;
import java.time.LocalDate;
import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.Test;

class AiServiceCrossCheckTest {

    @Test
    void clauseVocabulariesAreTranslatedNotComparedLiterally() {
        assertThat(AiServiceCrossCheck.serviceVerdict("C-01", "satisfied")).isTrue();
        assertThat(AiServiceCrossCheck.serviceVerdict("C-01", "not_satisfied")).isFalse();
        assertThat(AiServiceCrossCheck.serviceVerdict("C-01", "unknown")).isNull();
        assertThat(AiServiceCrossCheck.serviceVerdict("C-02", "applicable")).isTrue();
        assertThat(AiServiceCrossCheck.serviceVerdict("C-02", "not_applicable")).isFalse();
        assertThat(AiServiceCrossCheck.serviceVerdict("C-03", "satisfied")).isTrue();
        // C-04 and C-05 are handed to Java by design.
        assertThat(AiServiceCrossCheck.serviceVerdict("C-04", "unknown")).isNull();
        assertThat(AiServiceCrossCheck.serviceVerdict("C-05", "satisfied")).isNull();
    }

    @Test
    void formSentToTheServiceCarriesNoServerPath() {
        ClaimSubmission claim = new ClaimSubmission("CLM-X-1", "auto", "POL-SYN-AUTO-001", null,
                new Incident(LocalDate.of(2026, 11, 17), "collision", "Lateral impact.", null, null),
                1850, List.of(new Attachment("image", "../sample-claim/damage-left-side.svg")),
                "policyholder", null);
        Map<String, Object> form = AiServiceCrossCheck.formOf(claim);
        assertThat(form).containsEntry("claim_id", "CLM-X-1")
                .containsEntry("policy_id", "POL-SYN-AUTO-001")
                .containsEntry("estimated_amount_eur", 1850)
                .doesNotContainKey("attachments");
        assertThat(form.toString()).doesNotContain("../");
    }

    @Test
    void transientAnswersAreNotCached() throws Exception {
        ObjectMapper json = new ObjectMapper();
        assertThat(AiServiceClientAccess.cacheable(json.readTree("{\"errors\":[]}"))).isTrue();
        assertThat(AiServiceClientAccess.cacheable(json.readTree(
                "{\"errors\":[{\"code\":\"provider_unavailable\",\"retryable\":false}]}"))).isFalse();
        assertThat(AiServiceClientAccess.cacheable(json.readTree(
                "{\"errors\":[{\"code\":\"model_output_truncated\",\"retryable\":false}]}"))).isFalse();
        assertThat(AiServiceClientAccess.cacheable(json.readTree(
                "{\"errors\":[{\"code\":\"extraction_failed\",\"retryable\":true}]}"))).isFalse();
        assertThat(AiServiceClientAccess.cacheable(json.readTree(
                "{\"errors\":[{\"code\":\"needs_human_review\",\"retryable\":false}]}"))).isTrue();
        assertThat(AiServiceClient.identifier("devis garage (1).txt")).isEqualTo("devis_garage__1_.txt");
    }
}
