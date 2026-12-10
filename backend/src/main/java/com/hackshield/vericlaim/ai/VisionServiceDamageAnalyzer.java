package com.hackshield.vericlaim.ai;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import org.springframework.stereotype.Component;

/**
 * Adapter for the team's Python AI service ({@code ai-service/}), image endpoint.
 *
 * <p>Contract ({@code ai-service/JAVA_HANDOFF.md}): {@code POST {base}/extract/image}, multipart with
 * {@code claim_id}, {@code attachment_id} and the binary {@code file}; the answer is an AgentResult
 * whose evidence with {@code attributes.evidence_type = "vehicle_damage"} carries the model's
 * observation: {@code damage_detected}, {@code damage_side}, {@code damaged_parts[{part, damage_type,
 * severity}]}, {@code image_quality} and {@code model_reported_confidence}.
 *
 * <p>Mapping rules, all conservative:
 * <ul>
 *   <li>no {@code vehicle_damage} evidence (no model configured, provider error) -> exception, so
 *       the router falls back to the geometry analyzer or the image degrades to human review;</li>
 *   <li>{@code damage_detected = null} or {@code image_quality = poor} -> exception: the model itself
 *       says it cannot assess the image, and that must not read as "no damage";</li>
 *   <li>{@code damage_detected = false} -> severity {@code none};</li>
 *   <li>{@code damage_detected = true} -> the most severe known part severity; if every part
 *       severity is unknown -> exception, rather than guessing a band;</li>
 *   <li>the service measures no damaged area, so the ratio is recorded as unknown (NaN), never 0.</li>
 * </ul>
 * The model's confidence is its own, uncalibrated figure; it is recorded as such.
 *
 * <p>Transport and caching live in {@link AiServiceClient}: the same image is sent once.
 */
@Component
public class VisionServiceDamageAnalyzer implements AiDamageAnalyzer {

    /**
     * The service is stateless and echoes this back. Images are sent under one fixed claim id so that
     * the same picture is analysed once, whichever claim it belongs to.
     */
    static final String CLAIM_ID = "vericlaim-image";

    private final ObjectMapper objectMapper;
    private final AiServiceClient client;

    public VisionServiceDamageAnalyzer(ObjectMapper objectMapper, AiServiceClient client) {
        this.objectMapper = objectMapper;
        this.client = client;
    }

    @Override
    public String name() {
        String url = client.baseUrl();
        return "vision-service(" + (url == null ? "unconfigured" : url) + ")";
    }

    @Override
    public boolean isAvailable() {
        return client.isAvailable();
    }

    @Override
    public boolean supports(Path image) {
        if (!isAvailable() || image == null) {
            return false;
        }
        String name = image.getFileName().toString().toLowerCase(Locale.ROOT);
        return name.endsWith(".jpg") || name.endsWith(".jpeg") || name.endsWith(".png")
                || name.endsWith(".webp") || name.endsWith(".svg");
    }

    @Override
    public DamageAnalysis analyze(Path image) throws DamageAnalysisException {
        if (!isAvailable()) {
            throw new DamageAnalysisException("Service d'IA non configure.", false);
        }
        JsonNode answer;
        try {
            answer = client.extractImage(CLAIM_ID, attachmentId(image.getFileName().toString()), image);
        } catch (AiServiceClient.AiServiceException e) {
            throw new DamageAnalysisException(e.getMessage(), e);
        }
        return interpret(answer.toString());
    }

    /** Turns an AgentResult body into a damage analysis, or explains why it cannot. */
    DamageAnalysis interpret(String body) throws DamageAnalysisException {
        JsonNode root;
        try {
            root = objectMapper.readTree(body);
        } catch (Exception e) {
            throw new DamageAnalysisException("Reponse du service d'IA illisible.", e);
        }
        JsonNode observation = null;
        for (JsonNode evidence : root.path("evidences")) {
            if ("vehicle_damage".equals(evidence.path("attributes").path("evidence_type").asText())) {
                observation = evidence.path("attributes");
                break;
            }
        }
        if (observation == null) {
            List<String> codes = new ArrayList<>();
            root.path("errors").forEach(error -> codes.add(error.path("code").asText()));
            throw new DamageAnalysisException("Le service d'IA n'a produit aucune observation visuelle"
                    + (codes.isEmpty() ? "." : " (" + String.join(", ", codes) + ")."), false);
        }
        String quality = observation.path("image_quality").asText("unknown");
        JsonNode detected = observation.path("damage_detected");
        if (detected.isNull() || detected.isMissingNode() || "poor".equals(quality)) {
            throw new DamageAnalysisException(
                    "Le modele declare ne pas pouvoir evaluer l'image (qualite : " + quality + ").", false);
        }
        String model = root.path("metrics").path("model").asText(null);
        model = model == null || model.isBlank() ? "vision-service" : "vision-service:" + model;
        double confidence = Math.max(0.0, Math.min(1.0,
                observation.path("model_reported_confidence").asDouble(0.5)));
        String side = observation.path("damage_side").asText("unknown");

        if (!detected.asBoolean()) {
            return new DamageAnalysis(sideLabel(side, "aucun dommage visible"), DamageSeverity.NONE,
                    Double.NaN, confidence, model);
        }
        DamageSeverity worst = DamageSeverity.UNKNOWN;
        List<String> parts = new ArrayList<>();
        for (JsonNode part : observation.path("damaged_parts")) {
            DamageSeverity severity = DamageSeverity.from(part.path("severity").asText(null));
            if (severity.magnitude() > worst.magnitude()) {
                worst = severity;
            }
            String name = part.path("part").asText("").replace('_', ' ').trim();
            if (!name.isEmpty() && !"unknown".equals(name)) {
                parts.add(name);
            }
        }
        if (!worst.isKnown()) {
            throw new DamageAnalysisException(
                    "Dommage signale par le modele sans severite exploitable.", false);
        }
        String zone = parts.isEmpty() ? "zone indeterminee" : String.join(", ", parts);
        return new DamageAnalysis(sideLabel(side, zone), worst, Double.NaN, confidence, model);
    }

    private static String sideLabel(String side, String zone) {
        return "unknown".equals(side) || side.isBlank() ? zone : zone + " (" + side + ")";
    }

    /** The service accepts 1-128 ASCII letters, digits, dot, underscore or hyphen. */
    static String attachmentId(String fileName) {
        return AiServiceClient.identifier(fileName);
    }
}
