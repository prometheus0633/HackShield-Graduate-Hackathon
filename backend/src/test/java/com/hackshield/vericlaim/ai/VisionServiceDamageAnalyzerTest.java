package com.hackshield.vericlaim.ai;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.hackshield.vericlaim.config.VeriClaimProperties;
import java.nio.file.Files;
import java.nio.file.Path;
import org.junit.jupiter.api.Test;

/**
 * Maps the AI service's AgentResult (ai-service/app/schemas) onto the pipeline's damage analysis.
 * The bodies below follow the service's own response format, so the mapping is tested without a model.
 */
class VisionServiceDamageAnalyzerTest {

    private final VisionServiceDamageAnalyzer analyzer = new VisionServiceDamageAnalyzer(
            new ObjectMapper(), new AiServiceClient(new VeriClaimProperties(), new ObjectMapper()));

    private static String withObservation(String attributes) {
        return """
                {"claim_id":"vericlaim-image","agent":"image","status":"success",
                 "evidences":[
                   {"evidence_id":"e1","attributes":{"evidence_type":"image_metadata","width":800}},
                   {"evidence_id":"e2","attributes":%s}],
                 "warnings":[],"errors":[],
                 "metrics":{"model":"qwen3-vl:2b-instruct-q4_K_M","provider":"ollama"}}
                """.formatted(attributes);
    }

    @Test
    void serviceWithoutModelIsAFailureSoTheRouterFallsBack() {
        // What the service really answers today, with no model installed.
        String body = """
                {"claim_id":"vericlaim-image","agent":"image","status":"partial",
                 "evidences":[{"evidence_id":"e1","attributes":{"evidence_type":"image_metadata"}}],
                 "warnings":[],
                 "errors":[{"code":"provider_unavailable","message":"No vision provider configured",
                            "attachment_id":"a.svg","retryable":true}],
                 "metrics":{"model":null,"provider":null}}
                """;
        assertThatThrownBy(() -> analyzer.interpret(body))
                .isInstanceOf(DamageAnalysisException.class)
                .hasMessageContaining("provider_unavailable");
    }

    @Test
    void theServicesOwnPublishedExampleIsAFailureNotNoDamage() throws Exception {
        // contracts/examples/image-response.json, written by the AI service itself.
        String body = Files.readString(Path.of("../contracts/examples/image-response.json"));
        assertThatThrownBy(() -> analyzer.interpret(body))
                .isInstanceOf(DamageAnalysisException.class)
                .hasMessageContaining("provider_unavailable");
    }

    @Test
    void worstPartSeverityWinsAndAreaIsUnknown() throws Exception {
        DamageAnalysis analysis = analyzer.interpret(withObservation("""
                {"evidence_type":"vehicle_damage","damage_detected":true,"damage_side":"rear",
                 "damaged_parts":[{"part":"rear_bumper","damage_type":"dent","severity":"moderate"},
                                  {"part":"tail_light","damage_type":"scratch","severity":"minor"}],
                 "image_quality":"good","model_reported_confidence":0.8}
                """));
        assertThat(analysis.severity()).isEqualTo(DamageSeverity.MODERATE);
        assertThat(analysis.zone()).isEqualTo("rear bumper, tail light (rear)");
        assertThat(analysis.damageAreaRatio()).isNaN();
        assertThat(analysis.confidence()).isEqualTo(0.8);
        assertThat(analysis.model()).isEqualTo("vision-service:qwen3-vl:2b-instruct-q4_K_M");
    }

    @Test
    void noDamageDetectedMapsToNone() throws Exception {
        DamageAnalysis analysis = analyzer.interpret(withObservation("""
                {"evidence_type":"vehicle_damage","damage_detected":false,"damage_side":"unknown",
                 "damaged_parts":[],"image_quality":"acceptable","model_reported_confidence":0.7}
                """));
        assertThat(analysis.severity()).isEqualTo(DamageSeverity.NONE);
    }

    @Test
    void modelThatCannotTellIsNotReadAsNoDamage() {
        assertThatThrownBy(() -> analyzer.interpret(withObservation("""
                {"evidence_type":"vehicle_damage","damage_detected":null,"damage_side":"unknown",
                 "damaged_parts":[],"image_quality":"acceptable"}
                """))).isInstanceOf(DamageAnalysisException.class);
        assertThatThrownBy(() -> analyzer.interpret(withObservation("""
                {"evidence_type":"vehicle_damage","damage_detected":false,"damage_side":"unknown",
                 "damaged_parts":[],"image_quality":"poor"}
                """))).isInstanceOf(DamageAnalysisException.class);
    }

    @Test
    void damageWithOnlyUnknownSeveritiesIsNotGuessed() {
        assertThatThrownBy(() -> analyzer.interpret(withObservation("""
                {"evidence_type":"vehicle_damage","damage_detected":true,"damage_side":"front",
                 "damaged_parts":[{"part":"hood","damage_type":"dent","severity":"unknown"}],
                 "image_quality":"good"}
                """))).isInstanceOf(DamageAnalysisException.class);
    }

    @Test
    void confidenceIsClampedAndGarbageIsRejected() throws Exception {
        DamageAnalysis analysis = analyzer.interpret(withObservation("""
                {"evidence_type":"vehicle_damage","damage_detected":true,"damage_side":"left",
                 "damaged_parts":[{"part":"door","damage_type":"dent","severity":"severe"}],
                 "image_quality":"good","model_reported_confidence":7}
                """));
        assertThat(analysis.confidence()).isEqualTo(1.0);
        assertThat(analysis.severity()).isEqualTo(DamageSeverity.SEVERE);
        assertThatThrownBy(() -> analyzer.interpret("<html>not json"))
                .isInstanceOf(DamageAnalysisException.class);
    }

    @Test
    void attachmentIdMeetsTheServiceRules() {
        assertThat(VisionServiceDamageAnalyzer.attachmentId("photo pare-choc (1).jpg"))
                .isEqualTo("photo_pare-choc__1_.jpg");
        assertThat(VisionServiceDamageAnalyzer.attachmentId("x".repeat(200) + ".png")).hasSize(128).endsWith(".png");
    }

    @Test
    void offByDefault() {
        assertThat(analyzer.isAvailable()).isFalse();
        assertThat(analyzer.supports(Path.of("a.jpg"))).isFalse();
    }
}
